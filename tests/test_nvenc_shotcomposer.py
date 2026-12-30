"""NVENC is an encoder choice, never an alternate editorial plan."""
from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import pytest

from chomp import media
from chomp.artifacts import digest_file
from chomp.clipcontrol import ClipControl
from chomp.clipwork import create_clip
from chomp.framing import FramingPlan
from chomp.shotcomposer.contract import fraction, frame_index
from chomp.shotcomposer.workflow import base_plan, slot, source_metadata
from test_shotcomposer import _audio, _lumas, evidence_for, make_source, shot
from test_stage1_integration import needs_ffmpeg

W, H = 320, 384


def fixture(root, rate="30", *, vfr=False, delay=0, width=W, height=H):
    root.mkdir()
    source = make_source(root, rate, vfr=vfr, delay=delay)
    evidence = evidence_for(source_metadata(source, 1))
    plan = base_plan(evidence, 213, 1731, width=width, height=height, fps=rate)
    plan["shots"] = [shot("first", 213, 701, [slot("left", [0,0,width,height])]),
                     shot("second", 701, 1103, [slot("right", [0,0,width,height])]),
                     shot("return", 1103, 1731, [slot("left", [0,0,width,height])], duration=191)]
    return source, plan, evidence


def render(source, plan, evidence, out, gpu):
    return media.render_preview(source, out, plan["start_ms"], plan["end_ms"],
                                plan["canvas"]["width"], plan["canvas"]["height"],
                                audio_stream=1, shot_plan=plan, shot_evidence=evidence,
                                measure_audio=True, prefer_nvenc=gpu)


def _encoder(args):
    return args[args.index("-c:v")+1] if "-c:v" in args else None


def _non_encoder_args(args):
    return [*args[:args.index("-c:v")], *args[args.index("-pix_fmt"):]]


@needs_ffmpeg
@pytest.mark.parametrize("fault,reason", [("encode", "nvenc_encode_failed"),
                                         ("unreadable", "nvenc_verification_failed"),
                                         ("decoded_qa", "nvenc_verification_failed")])
def test_same_shot_plan_survives_hardware_failure(tmp_path, monkeypatch, fault, reason):
    source, plan, evidence = fixture(tmp_path / "fixtures")
    cpu, out = tmp_path / "cpu.mp4", tmp_path / "fallback.mp4"
    baseline = render(source, plan, evidence, cpu, False)
    assert baseline["encoder"] == "libx264"
    actual_exec = media.exec_checked
    actual_inspect = media.inspect_export
    commands, inspected = [], []

    def attempt(args, **kwargs):
        encoder = _encoder(args)
        if encoder is not None:
            commands.append(args.copy())
        if encoder == "h264_nvenc":
            if fault == "encode":
                raise RuntimeError("synthetic GPU codec failure")
            if fault == "unreadable":
                Path(args[-1]).write_bytes(b"corrupt GPU attempt")
                return None
            # CPU fixture emulates encoded output; never starts actual NVENC in
            # the ordinary portable test suite. The first strict decode/metric
            # validation is then rejected to exercise fallback after encoding.
            left,right = args.index("-c:v"),args.index("-pix_fmt")
            return actual_exec([*args[:left],"-c:v","libx264","-preset","veryfast","-crf","23",*args[right:]],**kwargs)
        return actual_exec(args, **kwargs)

    def inspect(path, **kwargs):
        inspected.append(path)
        if fault == "decoded_qa" and len(inspected)==1:
            raise RuntimeError("synthetic strict decode failure")
        return actual_inspect(path, **kwargs)

    monkeypatch.setattr(media, "exec_checked", attempt)
    monkeypatch.setattr(media, "inspect_export", inspect)
    report = render(source, plan, evidence, out, True)
    assert [_encoder(c) for c in commands] == ["h264_nvenc","libx264"]
    assert _non_encoder_args(commands[0]) == _non_encoder_args(commands[1])
    assert report["encoder"] == "libx264" and report["encoder_fallback_reason"] == reason
    assert report["video_filtergraph"] == baseline["video_filtergraph"]
    assert report["requested_vs_realized_timing"] == baseline["requested_vs_realized_timing"]
    assert report["inspection"] == baseline["inspection"]
    assert len(inspected) == (2 if fault == "decoded_qa" else 1)
    assert digest_file(out) == digest_file(cpu)


@needs_ffmpeg
def test_failed_fallback_cannot_replace_existing_artifact(tmp_path, monkeypatch):
    source, plan, evidence = fixture(tmp_path / "fixtures")
    out = tmp_path / "existing.mp4"
    out.write_bytes(b"previous artifact preserved")
    actual = media.exec_checked
    encoders = []
    def reject(args, **kwargs):
        if _encoder(args):
            encoders.append(_encoder(args))
            Path(args[-1]).write_bytes(b"not verified")
            raise RuntimeError("synthetic encoding failure")
        return actual(args, **kwargs)
    monkeypatch.setattr(media, "exec_checked", reject)
    with pytest.raises(RuntimeError, match="synthetic encoding"):
        render(source, plan, evidence, out, True)
    assert encoders == ["h264_nvenc","libx264"]
    assert out.read_bytes() == b"previous artifact preserved"


@needs_ffmpeg
def test_changed_source_cannot_retry_and_promote(tmp_path, monkeypatch):
    source, plan, evidence = fixture(tmp_path / "fixtures")
    out = tmp_path / "must-not-publish.mp4"
    actual = media.exec_checked
    encoders = []
    def mutate(args, **kwargs):
        if _encoder(args):
            encoders.append(_encoder(args))
            with source.open("ab") as f:
                f.write(b"synthetic changed source")
            raise RuntimeError("synthetic encoding failure")
        return actual(args, **kwargs)
    monkeypatch.setattr(media,"exec_checked",mutate)
    with pytest.raises(ValueError, match="Source changed"):
        render(source, plan, evidence, out, True)
    assert encoders == ["h264_nvenc"] and not out.exists()


@needs_ffmpeg
def test_product_gpu_request_still_uses_compatible_shotcomposer(tmp_path, monkeypatch):
    small, _, _ = fixture(tmp_path / "fixtures")
    source = tmp_path / "larger-fixture.mp4"
    media.exec_checked(["ffmpeg","-v","error","-i",str(small),"-vf","scale=640:384",
                        "-map","0:v:0","-map","0:a","-c:v","libx264","-crf","0","-c:a","copy",str(source)])
    actual = media.exec_checked
    attempts = []
    def reject_gpu(args, **kwargs):
        if _encoder(args) == "h264_nvenc":
            attempts.append(args)
            raise RuntimeError("synthetic GPU failure")
        return actual(args, **kwargs)
    monkeypatch.setattr(media, "exec_checked", reject_gpu)
    outputs = []
    for hardware in ("eco","gpu"):
        home = tmp_path / hardware; home.mkdir()
        req = ClipControl(hardware=hardware,min_ms=1000,max_ms=2000,audio_stream=1)
        framing = FramingPlan("gameplay-only",None,segments=(media.LayoutSegment(213,1731,"gameplay-only",gameplay_roi=(0,0,320,384)),))
        row = create_clip(home,home,"draft",source=source,source_id="sha256:"+digest_file(source),rights_ref="fixture",
                         start_ms=213,end_ms=1731,duration_ms=media.probe(source)["duration_ms"],transcript=[],
                         transcript_path=None,transcript_sha256=None,framing=framing,audio_stream=1,render=True,
                         shorts_style=True,requirements=req)
        plan=json.loads(Path(row["edit_spec"]).read_text(encoding="utf-8"))
        assert row["visual_renderer"] == "shotcomposer" and row["encoder"] == "libx264"
        outputs.append((row,plan))
    assert len(attempts)==1
    (a,ap),(b,bp)=outputs
    assert ap["shot_plan"] == bp["shot_plan"] and ap["shot_evidence"] == bp["shot_evidence"]
    assert ap["shot_render_report"]["video_filtergraph"] == bp["shot_render_report"]["video_filtergraph"]
    assert bp["shot_render_report"]["encoder_fallback_reason"] == "nvenc_encode_failed"
    assert digest_file(Path(a["preview"])) == digest_file(Path(b["preview"]))


def _pts(path):
    r = media.exec_checked(["ffprobe","-v","error","-select_streams","v:0","-show_entries",
                           "frame=best_effort_timestamp_time","-of","json",str(path)])
    return [row["best_effort_timestamp_time"] for row in json.loads(r.stdout)["frames"]]


@needs_ffmpeg
@pytest.mark.skipif(os.getenv("CHOMP_TEST_NVENC") != "1", reason="Opt-in actual NVIDIA GPU probe")
@pytest.mark.parametrize("rate,vfr,delay", [("30",False,0),("30000/1001",False,0),("30",True,.22)])
def test_real_nvenc_shotcomposer_cpu_parity(tmp_path, rate, vfr, delay):
    source,plan,evidence=fixture(tmp_path / "fixtures",rate,vfr=vfr,delay=delay)
    cpu,gpu=tmp_path / "cpu.mp4",tmp_path / "gpu.mp4"
    t=perf_counter(); baseline=render(source,plan,evidence,cpu,False);cpu_s=perf_counter()-t
    t=perf_counter(); report=render(source,plan,evidence,gpu,True);gpu_s=perf_counter()-t
    assert report["encoder"] == "h264_nvenc", report
    assert baseline["encoder"] == "libx264" and "encoder_fallback_reason" not in report
    vid=next(s for s in media.probe(gpu)["streams"] if s.get("codec_type")=="video")
    assert "nvenc" in vid.get("tags",{}).get("encoder","").lower(),vid
    assert baseline["video_filtergraph"] == report["video_filtergraph"]
    assert baseline["requested_vs_realized_timing"] == report["requested_vs_realized_timing"]
    assert baseline["inspection"] == report["inspection"]
    cp,gp=_lumas(cpu,W,H).astype(float),_lumas(gpu,W,H).astype(float)
    expected=frame_index(plan["end_ms"],plan["start_ms"],fraction(plan["canvas"]["fps"]))
    assert cp.shape==gp.shape and len(cp)==expected
    diff=np.abs(cp-gp)
    med=np.abs(np.median(cp[:,48:336,40:280],axis=(1,2))-np.median(gp[:,48:336,40:280],axis=(1,2)))
    assert med.max()<=5 and diff.mean()<=3  # Compression bytes may differ; frame identity/crop may not.
    assert _audio(cpu)==_audio(gpu) and _pts(cpu)==_pts(gpu)
    print(f"{rate} VFR={vfr}: {expected} decoded frames; CPU {cpu_s:.3f}s, GPU {gpu_s:.3f}s; "
          f"luma MAE {diff.mean():.4f}; max crop median deviation {med.max():.2f}; identical PTS/audio")
