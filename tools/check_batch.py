"""Verify batch artifact integrity, full decode and sampled source audio alignment."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chomp.artifacts import digest_file
from chomp.media import decode_audio_window, exec_checked, probe

SAMPLES_PER_MS = 8
MARGIN_MS = 100
SILENCE = .001


def _audio(path, start, end, track):
    raw = decode_audio_window(path, max(0, start), end, audio_stream=track)
    samples = np.frombuffer(raw, dtype="<i2")[::2].astype(np.float32) / 32768
    return np.pad(samples, (max(0, -start) * SAMPLES_PER_MS, 0)) if start < 0 else samples


def _match(original, rendered):
    margin = MARGIN_MS * SAMPLES_PER_MS
    duration = rendered.size
    source_silent = np.linalg.norm(original[margin:margin + duration]) <= SILENCE * np.sqrt(duration)
    output_silent = np.linalg.norm(rendered) <= SILENCE * np.sqrt(duration)
    if source_silent and output_silent:
        return {"status": "silent", "correlation": None, "offset_ms": None}

    energy = np.cumsum(np.r_[0., original.astype(np.float64)**2])
    norm = np.sqrt(np.maximum(0, energy[duration:] - energy[:-duration])) * np.linalg.norm(rendered)
    scores = np.correlate(original, rendered, "valid") / np.maximum(1e-9, norm)
    # Prefer the nearest nominal timestamp when periodic audio gives tied matches.
    candidates = np.flatnonzero(scores >= scores.max() - .005)
    lag = int(candidates[np.abs(candidates - margin).argmin()])
    score = float(scores[lag])
    offset = (lag - margin) / SAMPLES_PER_MS
    matched = not output_silent and score >= .65 and abs(offset) <= 80
    return {"status": "matched" if matched else "mismatch", "correlation": round(score, 4),
            "offset_ms": offset}


def _alignment(source, preview, start, end, track, cues):
    duration = end - start
    source_audio = _audio(source, start - MARGIN_MS, end + MARGIN_MS, track)
    exported_audio = _audio(preview, 0, duration, 0)
    # Cover the opening, middle and ending while bounding the correlation work.
    size = min(1000, duration)
    offsets = {round(i * (duration - size) / 4) for i in range(5)}
    windows = []
    for offset in sorted(offsets):
        row = {"start_ms": offset, "end_ms": offset + size}
        if any(start + offset < cue["at_ms"] + cue["duration_ms"]
               and cue["at_ms"] < start + offset + size for cue in cues):
            windows.append({**row, "status": "cue_overlay", "correlation": None, "offset_ms": None})
            continue
        left = offset * SAMPLES_PER_MS
        right = (offset + size) * SAMPLES_PER_MS
        reference = source_audio[left:right + 2 * MARGIN_MS * SAMPLES_PER_MS]
        windows.append({**row, **_match(reference, exported_audio[left:right])})
    observed = [row for row in windows if row["correlation"] is not None]
    failed = [row for row in observed if row["status"] == "mismatch"]
    worst = min(failed or observed, key=lambda row: row["correlation"], default=None)
    return {"status": "mismatch" if failed else "matched" if observed else "inconclusive",
            "correlation": worst["correlation"] if worst else None,
            "offset_ms": worst["offset_ms"] if worst else None, "windows": windows}


def check(manifest):
    report = json.loads(manifest.read_text(encoding="utf8"))
    req, clips = report["requirements"], report["clips"]
    if req.get("mode", "EXACT") == "EXACT" and len(clips) != req["clips"]:
        raise ValueError("Count mismatch")
    last = 0
    results = []
    source = Path(report["source"])
    for c in sorted(clips, key=lambda row: row["candidate"]["start_ms"]):
        start, end = (c["candidate"][k] for k in ("start_ms", "end_ms"))
        if not req["allow_overlap"] and start < last:
            raise ValueError("Overlapping cuts")
        last = max(last, end)
        if not req["effective_min_ms"] <= end - start <= req["effective_max_ms"]:
            raise ValueError("Cut outside duration limits")
        if not c.get("preview"):
            raise ValueError("Missing rendered preview")
        edit_spec, preview = Path(c["edit_spec"]), Path(c["preview"])
        hashes = c.get("artifact_sha256", {})
        for key, path in (("edit_spec", edit_spec), ("preview", preview)):
            if hashes.get(key) and digest_file(path) != hashes[key]:
                raise ValueError(f"Changed {key}: {path.name}")
        plan = json.loads(edit_spec.read_text(encoding="utf8"))
        if ((plan["source_start_ms"], plan["source_end_ms"], plan["source_id"]) !=
                (start, end, report["source_id"]) or plan.get("audio_stream", req["audio_stream"]) != req["audio_stream"]):
            raise ValueError(f"Edit plan source interval or track mismatch: {preview.name}")
        media = probe(preview)
        if (abs(media["duration_ms"] - (end - start)) >= 150
                or not {"h264", "aac"} <= {s.get("codec_name") for s in media["streams"]}):
            raise ValueError(f"Unexpected rendered duration or streams: {preview.name}")
        exec_checked(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror",
                      "-i", str(preview), "-f", "null", "-"], timeout=max(60, (end - start) / 200))
        audio = _alignment(source, preview, start, end, req["audio_stream"], plan.get("sound_cues", []))
        results.append({"clip": preview.name, **audio})
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    args = p.parse_args()
    rows = check(args.manifest)
    print(json.dumps(rows, indent=2))
    if any(row["status"] != "matched" for row in rows):
        raise SystemExit("Inspect mismatched or inconclusive audio windows manually")
