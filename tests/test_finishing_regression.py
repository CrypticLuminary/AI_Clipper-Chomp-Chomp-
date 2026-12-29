import shutil
import subprocess

import pytest

from chomp.artifacts import source_identity
from chomp.framing import FramingPlan, recurring_panel
from chomp.media import render_preview
from chomp.shotcomposer.framing_adapter import framing_shots


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg and FFprobe are needed for renderer agreement",
)
def test_recurring_panel_does_not_expand_into_adjacent_gameplay(tmp_path, monkeypatch):
    source = tmp_path / "edge camera.mp4"
    panel = (236, 40, 84, 72)
    subsection = f"drawbox=x={panel[0]}:y={panel[1]}:w={panel[2]}:h={panel[3]}:c=blue:t=fill"
    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin",
        "-f", "lavfi", "-i", f"color=c=red:s=320x180:r=10:d=1,{subsection}",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-c:v", "libx264", "-c:a", "aac", str(source),
    ], check=True, timeout=20)
    model = tmp_path / "fixture.onnx"
    model.touch()
    monkeypatch.setattr("chomp.framing._sample_facecam",
                        lambda *args: FramingPlan("facecam-gameplay", panel))
    plan = recurring_panel(source, 0, 1000, model)
    assert plan.facecam_roi == plan.segments[0].facecam_roi == panel
    assert plan.segments[0].gameplay_roi == (88, 0, 144, 180)

    width, height = 180, 320
    shots, evidence, result = framing_shots(
        source, source_identity(source), "Fixture", plan.segments, width, height, 0)
    assert shots is not None, result
    for name, composition in (
        ("layout", {"segments": plan.segments}),
        ("shots", {"shot_plan": shots, "shot_evidence": evidence}),
    ):
        output = tmp_path / f"{name}.mp4"
        render_preview(source, output, 0, 1000, width, height, shorts=True, **composition)
        frame = subprocess.check_output([
            "ffmpeg", "-v", "error", "-nostdin", "-ss", "0.5", "-i", str(output),
            "-frames:v", "1", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
        ], timeout=20)

        def pixel(x, y):
            offset = (y * width + x) * 3
            return frame[offset:offset + 3]

        assert len(frame) == width * height * 3
        assert max(pixel(6, 45)) < 45  # Padding beside the source camera rectangle.
        assert pixel(90, 45)[2] > 200  # The camera survives and keeps its aspect.
        assert pixel(90, 160)[0] > 200  # Gameplay remains in the bottom slot.
