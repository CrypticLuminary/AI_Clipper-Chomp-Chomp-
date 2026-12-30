"""Synthetic post-render QA benchmark: previous 3 FFmpeg passes vs current 1 pass.

Run from repository root with installed FFmpeg: python -B -m tools.benchmark_export_inspection
No external media, models or persistent benchmark media.
"""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import json

from chomp.media import exec_checked, exported_audio_level, exported_loudness, inspect_export


def before(path):
    exec_checked(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror",
                  "-i", str(path), "-f", "null", "-"])
    return {"mean_dbfs": exported_audio_level(path), "loudness": exported_loudness(path)}


def after(path):
    return inspect_export(path, timeout=900)


def main():
    with TemporaryDirectory(prefix="chomp-audio-perf-") as work:
        path = Path(work) / "fixture.mp4"
        exec_checked(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=540x960:r=24:d=15",
                      "-f", "lavfi", "-i", "sine=f=330:d=15:r=44100",
                      "-af", "volume='if(lt(t,7),0.1,0.8)':eval=frame", "-shortest",
                      "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-ac", "2", str(path)])
        reference = before(path)
        assert after(path) == reference
        timings = {"before": [], "after": []}
        arms = [("before", before), ("after", after)]
        for iteration in range(4):
            for name, fn in (arms if iteration % 2 == 0 else reversed(arms)):
                start = perf_counter()
                observation = fn(path)
                timings[name].append(perf_counter() - start)
                assert observation == reference
        med = {name: median(values) for name, values in timings.items()}
        return {
            "fixture": "generated 15 s, 540x960 24 fps H.264/AAC stereo 44.1 kHz",
            "audio_metrics": reference,
            "samples_seconds": timings, "median_seconds": med,
            "qa_speedup": med["before"] / med["after"],
            "qa_time_reduction_fraction": 1 - med["after"] / med["before"],
            "ffmpeg": exec_checked(["ffmpeg", "-version"], timeout=10).stdout.splitlines()[0],
            "scope": "strict completed-preview verification + audio statistics only, not encoding or VOD processing",
        }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
