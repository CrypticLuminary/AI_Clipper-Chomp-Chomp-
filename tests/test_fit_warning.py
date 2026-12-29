from chomp.framing import FramingPlan, plan_framing
from chomp.pipeline import _fit_fallback


def test_fit_preserves_competing_face_guidance_without_changing_crop(tmp_path):
    source = tmp_path / "source.mp4"
    guidance = "Several faces persist in the source. Mark the streamer's face to choose a camera crop."
    original = FramingPlan("letterbox", None, {"competing_face_tracks": True}, warnings=(guidance,))
    fit = plan_framing(source, 0, 2000, "fit", None)
    actual = _fit_fallback(source, 0, 2000, original)
    assert actual.warnings == (guidance, *fit.warnings)
    assert actual.segments == fit.segments
    assert actual.layout == "fit"
    assert actual.detection == fit.detection
    assert _fit_fallback(source, 0, 2000, FramingPlan("letterbox", None)) == fit
