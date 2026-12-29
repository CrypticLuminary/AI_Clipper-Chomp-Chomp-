"""Source-clock and batch export checks using local synthetic recordings."""
import json

import pytest

from chomp.artifacts import digest_file
from chomp.media import probe, render_preview, scan_audio
from chomp.streambridge.acquire import verify_local
from tools.check_batch import check
from test_stage1_integration import ffmpeg, needs_ffmpeg


@needs_ffmpeg
@pytest.mark.parametrize("extension, audio_codec", [("mkv", "pcm_s16le"), ("mp4", "aac"), ("ts", "aac")])
def test_nonzero_container_origin_does_not_extend_source_duration(tmp_path, extension, audio_codec):
    source = tmp_path / f"offset.{extension}"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=64x48:rate=12:duration=3",
           "-f", "lavfi", "-i", "sine=sample_rate=48000:duration=3",
           "-c:v", "libx264", "-c:a", audio_codec, "-output_ts_offset", "7", str(source))

    info = probe(source)
    assert float(info["streams"][0]["start_time"]) >= 7
    assert info["duration_ms"] == pytest.approx(3000, abs=25)
    assert verify_local(source, remote=True)["duration_ms"] == info["duration_ms"]
    assert all(level > -35 for level in scan_audio(source, hop_ms=1000))


@needs_ffmpeg
def test_batch_check_rejects_same_duration_with_a_duplicated_middle(tmp_path):
    source = tmp_path / "source.mp4"
    # Both six-second passages share the chirp from second 2 to 3. The surrounding
    # audio differs, so the former single-window check would accept either cut.
    sound = ("aevalsrc=0.30*sin(2*PI*(440*mod(t\\,6)+17*mod(t\\,6)^2))"
             "*between(mod(t\\,6)\\,1.85\\,3.15)+0.30*sin(2*PI*(110*t+19*t^2))"
             "*(1-between(mod(t\\,6)\\,1.85\\,3.15)):s=48000:d=12")
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=12",
           "-f", "lavfi", "-i", sound, "-c:v", "libx264", "-c:a", "aac", str(source))
    good, wrong = tmp_path / "correct.mp4", tmp_path / "wrong.mp4"
    render_preview(source, good, start_ms=0, end_ms=6000, width=160, height=90, layout="fit")
    render_preview(source, wrong, start_ms=6000, end_ms=12000, width=160, height=90, layout="fit")

    edit = tmp_path / "cut.edit.json"
    edit.write_text(json.dumps({"source_id": "fixture", "source_start_ms": 0,
                                "source_end_ms": 6000, "audio_stream": 0}), encoding="utf8")
    clip = {"preview": str(good), "edit_spec": str(edit),
            "candidate": {"start_ms": 0, "end_ms": 6000}}
    recording = {"source_id": "fixture", "source": str(source), "clips": [clip],
                 "requirements": {"clips": 1, "allow_overlap": False, "effective_min_ms": 6000,
                                  "effective_max_ms": 6000, "audio_stream": 0}}
    manifest = tmp_path / "review.json"
    manifest.write_text(json.dumps(recording), encoding="utf8")
    [checked] = check(manifest)
    assert checked["status"] == "matched"
    assert all(row["status"] == "matched" for row in checked["windows"])

    clip["preview"] = str(wrong)
    manifest.write_text(json.dumps(recording), encoding="utf8")
    [checked] = check(manifest)
    assert checked["status"] == "mismatch"
    assert checked["windows"][0]["status"] == checked["windows"][-1]["status"] == "mismatch"

    clip["artifact_sha256"] = {"preview": digest_file(good), "edit_spec": digest_file(edit)}
    manifest.write_text(json.dumps(recording), encoding="utf8")
    with pytest.raises(ValueError, match="Changed preview"):
        check(manifest)
