"""Compile supported Shorts viewports without treating crop geometry as subject evidence."""
from __future__ import annotations

from fractions import Fraction

from ..artifacts import artifact_key
from .contract import validate
from .workflow import base_plan, slot, source_metadata


def framing_shots(source, source_id, rights_ref, segments, width, height, audio_stream):
    if len(segments) > 12 or any(s.layout not in {"facecam-gameplay", "gameplay-only"}
                                 or s.camera_slot in {"left", "right"} for s in segments):
        return None, None, {"reason": "The layout uses a source fit or inset outside the split adapter"}
    try:
        metadata = source_metadata(source, audio_stream)
    except (ValueError, ZeroDivisionError, KeyError):
        return None, None, {"reason": "Source timing or geometry is unsupported by ShotComposer"}
    if metadata["sha256"] != source_id.removeprefix("sha256:"):
        raise ValueError("Source bytes changed after the framing plan was created")

    evidence = {"schema_version": "chomp-shot-evidence/1", "source": metadata, "rights_ref": rights_ref,
                "regions": [], "facts": [], "scene_cuts_ms": [], "tracking": []}
    rate = metadata["frame_rate"]
    plan = base_plan(evidence, segments[0].start_ms, segments[-1].end_ms, width=width, height=height,
                     fps=min(Fraction(rate["num"], rate["den"]), 60))

    for number, segment in enumerate(segments, 1):
        a, b = segment.start_ms, segment.end_ms
        refs = []

        def region(name, role, box, reference):
            ident = f"{name}_{number}"
            refs.append(ident)
            evidence["regions"].append({
                "id": ident, "subject_id": name, "role": role, "box": list(box),
                "start_ms": a, "end_ms": b, "support": "observed", "visibility": "visible",
                "basis": "framing_geometry", "reviewer": None, "reference": reference, "minimum_output_px": 2,
            })
            return ident

        cam_h = round(height * segment.camera_fraction / 2) * 2 if segment.facecam_roi else 0
        game_y = cam_h if segment.camera_slot == "top" else 0
        game_h = height - cam_h
        game = segment.gameplay_roi or (0, 0, metadata["width"], metadata["height"])
        path = [list(point) for point in segment.gameplay_path]
        if path:
            if path[0][0] != a:
                path.insert(0, [a, *game[:2]])
            if path[-1][0] != b:
                path.append([b, *path[-1][1:]])
        positions = [point[1:] for point in path] or [game[:2]]
        left, top = max(x for x, _ in positions), max(y for _, y in positions)
        right, bottom = min(x for x, _ in positions) + game[2], min(y for _, y in positions) + game[3]
        if right - left < 4 or bottom - top < 4 or len(path) > 200:
            return None, None, {"reason": "The planned pan has no stable shared viewport or exceeds the keyframe limit"}
        viewport = region("game", "gameplay_viewport", game, "Source crop dimensions and starting position")
        required = region("game_shared", "gameplay_viewport", (left, top, right - left, bottom - top),
                          "Geometric intersection of all requested crop positions")
        game_slot = slot(viewport, [0, game_y, width, game_h], name="game", required=[required])
        game_slot["crop_path"] = path
        slots = [game_slot]
        if segment.facecam_roi:
            camera = region("camera", "streamer_container", segment.facecam_roi,
                            "Display viewport inside the selected source camera")
            slots.append(slot(camera, [0, 0 if game_y else game_h, width, cam_h], name="camera"))
        plan["shots"].append({
            "id": f"framing_{number}", "start_ms": a, "end_ms": b,
            "layout": "streamer_gameplay_split" if cam_h else "gameplay_full",
            "reason": "Source-clock framing viewport; subject coverage requires playback review",
            "evidence_refs": refs, "slots": slots, "transition": {"kind": "cut", "duration_ms": 0}, "graphics": [],
        })
    plan["evidence_sha256"] = artifact_key(evidence)
    result = validate(plan, evidence)
    return (plan, evidence, result.as_dict()) if result.renderable else (None, None, result.as_dict())
