"""Verify non-overlap, media streams and audio alignment against the actual source."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np


def sample(path, at, track, seconds):
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", f"{at/1000:.3f}", "-i", str(path),
        "-map", f"0:a:{track}", "-t", str(seconds), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"])
    return np.frombuffer(data, dtype="<f4")


def check(manifest):
    report = json.loads(manifest.read_text(encoding="utf8"))
    req, clips = report["requirements"], report["clips"]
    assert len(clips) == req["clips"], "Count mismatch"
    last = 0
    results = []
    for c in sorted(clips, key=lambda row: row["candidate"]["start_ms"]):
        start, end = (c["candidate"][k] for k in ("start_ms", "end_ms"))
        assert req["allow_overlap"] or start >= last, "Overlapping cuts"
        last = end
        assert req["effective_min_ms"] <= end - start <= req["effective_max_ms"]
        plan = json.loads(Path(c["edit_spec"]).read_text(encoding="utf8"))
        assert (plan["source_start_ms"], plan["source_end_ms"]) == (start, end)
        assert plan["source_id"] == report["source_id"]
        media = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
            "-show_format", "-of", "json", c["preview"]]))
        assert abs(float(media["format"]["duration"])*1000-(end-start)) < 150
        assert {"h264", "aac"} <= {s["codec_name"] for s in media["streams"]}
        # A short normalized cross-correlation test tolerates AAC encoder delay.
        offset = (end-start)//3
        seconds = min(1., (end-start)/3000)
        audio = sample(c["preview"], offset, 0, seconds)
        original = sample(report["source"], start+offset-100, req["audio_stream"], seconds+.2)
        assert len(original) > len(audio) > 0
        energy = np.cumsum(np.r_[0., original.astype(float)**2])
        norm = np.sqrt(np.maximum(0, energy[len(audio):]-energy[:-len(audio)])) * np.linalg.norm(audio)
        similarity = np.correlate(original, audio, "valid") / np.maximum(1e-9, norm)
        results.append({"clip": Path(c["preview"]).name, "correlation": round(float(similarity.max()), 4),
                        "offset_ms": int(similarity.argmax()) / 8 - 100})
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    args = p.parse_args()
    rows = check(args.manifest)
    print(json.dumps(rows, indent=2))
    if any(row["correlation"] < .65 or abs(row["offset_ms"]) > 80 for row in rows):
        raise SystemExit("Inspect low similarity or silent samples manually")
