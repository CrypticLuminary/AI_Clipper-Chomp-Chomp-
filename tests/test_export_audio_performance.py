"""Actual FFmpeg render/decode invariants for the shared post-render QA pass."""
import math
from pathlib import Path
import shutil

import pytest

from chomp import media
from chomp.manual import render_manual_preview

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                                reason="FFmpeg tools unavailable")


@pytest.mark.parametrize("quiet", [False, True])
def test_manual_export_strict_single_pass_matches_original_metrics(tmp_path, monkeypatch, quiet):
    source = tmp_path / "source.mp4"
    audio = "anullsrc=r=48000:cl=stereo" if quiet else "sine=f=330:r=44100:d=4"
    media.exec_checked(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12:d=4",
                        "-f", "lavfi", "-i", audio, "-t", "4", "-c:v", "libx264", "-c:a", "aac", str(source)])
    commands = []
    real_exec = media.exec_checked

    def trace(args, **kwargs):
        commands.append(args)
        return real_exec(args, **kwargs)

    monkeypatch.setattr(media, "exec_checked", trace)
    result = render_manual_preview(source, tmp_path / "out", rights_ref="generated fixture",
                                   start_s=0.5, end_s=3.5, layout="fit")
    qa = [args for args in commands if args[0] == "ffmpeg" and args[-3:] == ["-f", "null", "-"]]
    assert len(qa) == 1
    (cmd,) = qa
    assert "-xerror" in cmd and "0:v:0" in cmd
    assert "[vol]" in cmd and "[loud]" in cmd
    preview = Path(result["preview"])
    mean = media.exported_audio_level(preview)
    assert result["audio_mean_dbfs"] == (mean if math.isfinite(mean) else None)
    assert result["loudness"] == media.exported_loudness(preview)
    assert result["audio_warning"] is quiet
    assert abs(media.probe(preview)["duration_ms"] - 3000) <= 100
    assert result["review_status"] == "pending"
    # Independent ordinary decode remains supported for direct renderer callers.
    equivalent = tmp_path / "direct.mp4"
    media.render_preview(source, equivalent, 500, 3500, layout="fit")
    assert media.digest_file(equivalent) == media.digest_file(preview)


def test_malformed_metrics_fail_before_preview_promotion(tmp_path, monkeypatch):
    from subprocess import CompletedProcess

    source = tmp_path / "source.mp4"
    media.exec_checked(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12:d=2",
                        "-f", "lavfi", "-i", "sine=d=2", "-t", "2", "-c:v", "libx264", "-c:a", "aac", str(source)])
    real_exec = media.exec_checked

    def malformed(args, **kwargs):
        if args[-3:] == ["-f", "null", "-"]:
            return CompletedProcess(args, 0, stdout="", stderr="mean_volume: -20.0 dB")
        return real_exec(args, **kwargs)

    monkeypatch.setattr(media, "exec_checked", malformed)
    output = tmp_path / "not-promoted.mp4"
    with pytest.raises(RuntimeError, match="measure decoded export loudness"):
        media.render_preview(source, output, 0, 1500, layout="fit", measure_audio=True)
    assert not output.exists()


def test_inspection_rejects_missing_audio_stream(tmp_path):
    source = tmp_path / "video-only.mp4"
    media.exec_checked(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12:d=1",
                        "-c:v", "libx264", str(source)])
    with pytest.raises(RuntimeError, match="Command failed"):
        media.inspect_export(source, timeout=5)


@pytest.mark.parametrize("log", [
    'mean_volume: inf dB',
    'mean_volume: -20.0 dB',
    'mean_volume: -20.0 dB\n{"input_i":"nan","input_tp":"-20.0"}',
    'mean_volume: -20.0 dB\n{"input_i":"-20.0","input_tp":"inf"}',
])
def test_inspection_rejects_malformed_metrics(monkeypatch, log):
    from subprocess import CompletedProcess

    monkeypatch.setattr(media, "exec_checked", lambda args, **kwargs:
                        CompletedProcess(args, 0, stdout="", stderr=log))
    with pytest.raises(RuntimeError):
        media.inspect_export(Path("stub.mp4"), timeout=5)
