"""Clip plans, preview artifacts and human approval of exact revisions."""
from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timezone
from html import escape
from importlib.util import find_spec
import json
import math
from pathlib import Path
import re
from urllib.parse import quote

from .artifacts import digest_file, write_json, write_text
from .clipcontrol import ClipControl
from .captions import CaptionResult, build_captions
from .editorial import quote_title, validate_title
from .framing import FramingPlan
from .media import LayoutSegment, crop_position, probe, render_preview, validate_roi
from .models import TranscriptSegment, checked_span
from .sound import SoundCue, cues_in_range

SCHEMA = "0.5"
PROFILES = {"preview": (540, 960), "final": (1080, 1920)}
_SRT_TIME = re.compile(r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})")


def _protect_hud(segment, hud, size, containers):
    if segment.layout == "letterbox" or segment.gameplay_roi is None:
        return segment
    hx, hy, hw, hh = hud
    x, y, w, h = segment.gameplay_roi
    positions = [(px, py) for _, px, py in segment.gameplay_path] or [(x, y)]
    left, top = min(px for px, _ in positions), min(py for _, py in positions)
    right, bottom = max(px for px, _ in positions) + w, max(py for _, py in positions) + h
    width = min(size[0], max(right, hx + hw) - min(left, hx))
    height = min(size[1], max(bottom, hy + hh) - min(top, hy))
    if all(px <= hx and py <= hy and hx + hw <= px + w and hy + hh <= py + h for px, py in positions):
        width, height = w, h

    def adjusted(px, py):
        return (max(0, hx + hw - width, min(px, hx, size[0] - width)),
                max(0, hy + hh - height, min(py, hy, size[1] - height)))

    path = tuple((at, *adjusted(px, py)) for at, px, py in segment.gameplay_path)
    x, y = adjusted(x, y)
    adjusted_positions = [point[1:] for point in path] or [(x, y)]
    overlays = [row["source_box"] for row in containers
                if row["start_ms"] < segment.end_ms and segment.start_ms < row["end_ms"]]
    for ox, oy, ow, oh in overlays:
        if (min(px for px, _ in adjusted_positions) < ox + ow
                and max(px for px, _ in adjusted_positions) + width > ox
                and min(py for _, py in adjusted_positions) < oy + oh
                and max(py for _, py in adjusted_positions) + height > oy):
            return LayoutSegment(segment.start_ms, segment.end_ms, "letterbox")
    return replace(segment, gameplay_roi=(x, y, width, height), gameplay_path=path, preserve_gameplay=True)


def layout_segments(data: object, start_ms: int, end_ms: int) -> tuple[LayoutSegment, ...]:
    if not isinstance(data, list) or len(data) > 24 or not data:
        raise ValueError("A layout plan needs one to 24 ordered segments")
    result = []
    previous_end = None
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("Layout segments must be objects")
        seg = LayoutSegment(**row)
        if (type(seg.start_ms) is not int or type(seg.end_ms) is not int or not 0 <= seg.start_ms < seg.end_ms
                or type(seg.fit_facecam) is not bool or type(seg.preserve_gameplay) is not bool):
            raise ValueError("Invalid layout interval or flags")
        if previous_end is not None and previous_end != seg.start_ms:
            raise ValueError("Layout intervals must be adjacent and in source order")
        previous_end = seg.end_ms
        left, right = max(start_ms, seg.start_ms), min(end_ms, seg.end_ms)
        if left < right:
            path = seg.gameplay_path
            if path and (left, right) != (seg.start_ms, seg.end_ms):
                if any(not isinstance(k, (list, tuple)) or len(k) != 3 or any(type(v) is not int for v in k)
                       for k in path) or any(a[0] >= b[0] for a, b in zip(path, path[1:])):
                    raise ValueError("Invalid gameplay keyframes in layout")
                path = ((left, *crop_position(path, left)),
                        *(key for key in path if left < key[0] < right),
                        (right, *crop_position(path, right)))
            result.append(replace(seg, start_ms=left, end_ms=right, gameplay_path=path))
    if not result or result[0].start_ms != start_ms or result[-1].end_ms != end_ms:
        raise ValueError("The supplied layout plan must cover the entire clip")
    return tuple(result)


def read_layout_plan(path: Path | None) -> list[dict] | None:
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or "segments" not in data:
        raise ValueError("Layout plan requires a segments array")
    return data["segments"]


def _caption_override(path: Path, duration_ms: int, *, shorts_style: bool = False) -> CaptionResult:
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        return CaptionResult("", 0, "unavailable", ())
    entries = re.split(r"\n[ \t]*\n", text)
    previous_end = 0
    for entry in entries:
        lines = entry.splitlines()
        if len(lines) < 3 or not lines[0].isdigit():
            raise ValueError("Corrected captions must be a valid clip-local SRT")
        if shorts_style and len(lines) > 4:
            raise ValueError("Shorts captions support at most two lines per cue")
        stamps = lines[1].split(" --> ")
        ms = []
        for stamp in stamps:
            match = _SRT_TIME.fullmatch(stamp)
            if not match:
                break
            h, m, s, fraction = map(int, match.groups())
            ms.append(((h * 60 + m) * 60 + s) * 1000 + fraction)
        if len(ms) != 2 or not previous_end <= ms[0] < ms[1] <= duration_ms:
            raise ValueError("Corrected caption cues must be sequential and inside the clip")
        previous_end = ms[1]
    return CaptionResult(text + "\n", len(entries), "editor_supplied", ())


def create_clip(
    work: Path, published: Path, stem: str, *, source: Path, source_id: str, rights_ref: str,
    start_ms: int, end_ms: int, duration_ms: int, transcript: list[TranscriptSegment],
    transcript_path: Path | None, transcript_sha256: str | None, framing: FramingPlan,
    gameplay_roi: tuple | None = None, audio_stream: int = 0, render: bool = False,
    profile: str = "preview", caption_position: str = "lower", audio_profile: str = "original",
    captions_override: Path | None = None, layout_override: list[dict] | None = None,
    shorts_style: bool = False,
    title: str | None = None, title_source: str | None = None, burn_hook: bool = False,
    sound_cues: tuple[SoundCue, ...] = (), source_link: dict | None = None,
    requirements: ClipControl | None = None,
) -> dict:
    checked_span(start_ms, end_ms, duration_ms)
    if profile not in PROFILES:
        raise ValueError("Choose the preview or final export profile")
    width, height = requirements.dimensions if requirements else PROFILES[profile]
    if requirements:
        requirements.check_span(start_ms, end_ms, duration_ms)
    warnings = list(framing.warnings)
    if layout_override is not None:
        segments = layout_segments(layout_override, start_ms, end_ms)
        layout = "temporal" if len(segments) > 1 else segments[0].layout
        use_roi = segments[0].facecam_roi if len(segments) == 1 else None
        warnings.append("Review the supplied layout plan and all transitions")
    else:
        layout = framing.layout
        use_roi = framing.facecam_roi
        # Auto fallback uses the actual whole source. A supplied gameplay crop
        # can still be used in an explicitly chosen manual fit.
        actual_game = None if framing.detection and layout == "fit" else gameplay_roi
        segments = framing.segments or (LayoutSegment(start_ms, end_ms, layout, use_roi, actual_game),)
        if framing.segments and gameplay_roi is not None:
            segments = tuple(replace(s, gameplay_roi=gameplay_roi, gameplay_path=(), preserve_gameplay=True)
                             if s.layout != "letterbox" else s for s in segments)
    if requirements and requirements.protected_hud_roi:
        from .reframe import oriented_size

        video = next(s for s in probe(source)["streams"] if s["codec_type"] == "video")
        size = oriented_size(video)
        hud = validate_roi(requirements.protected_hud_roi, *size, "Protected HUD")
        containers = (framing.detection or {}).get("camera_containers", ())
        was_split = any(s.facecam_roi for s in segments)
        segments = tuple(_protect_hud(s, hud, size, containers) for s in segments)
        if was_split and any(s.layout == "letterbox" for s in segments):
            warnings.append("Review the source fit where the protected HUD conflicts with the webcam crop.")
        else:
            warnings.append("Review the protected HUD for readability.")
        layout = "temporal" if len(segments) > 1 else segments[0].layout
        use_roi = segments[0].facecam_roi if len(segments) == 1 else None
    has_gameplay_crop = any(s.gameplay_roi is not None for s in segments)
    if has_gameplay_crop:
        warnings.append("Confirm the selected gameplay region retains essential action and HUD elements")
    framing_warnings = list(dict.fromkeys(warnings))

    closing_cta = requirements.closing_cta.strip() if requirements else ""
    if requirements and requirements.onscreen_title:
        burn_hook = True
    title_resolution = {"requested": bool(burn_hook), "input_title_present": bool(title),
                        "input_title_source": title_source if title else None,
                        "resolver": "direct_or_transcript_quote"}
    if title is None and (shorts_style or burn_hook):
        title = quote_title(transcript, start_ms, end_ms)
        if title:
            title_source = "transcript_quote"
    card = None
    if requirements and requirements.cast_directory and burn_hook:
        from .cast import identify_card, campaign_title_resolution
        card = identify_card(requirements.cast_directory, source, start_ms, end_ms)
        if not card:
            warnings.append("No unique cast card confirmed. Verify the creator-first title and cast tag.")
        title_resolution["creator_card_confirmed"] = bool(card)
        if title_source != "editor":
            chosen = campaign_title_resolution(transcript,start_ms,end_ms,card,title)
            title = chosen.pop("title")
            title_resolution.update(chosen, resolver="campaign_complete_quote")
            title_source = "cast_card_and_dialogue" if card else "transcript_quote"
        else:
            title_resolution["resolver"] = "editor_title"
    if title is not None:
        title = validate_title(title)
    title_resolution.update(resolved=bool(title),
                            resolved_title_source=title_source if title else None,
                            rendered=False)
    if "reason" not in title_resolution:
        title_resolution["reason"] = ("resolved_title" if title else
                                      "no_grounded_title" if burn_hook else "not_requested")
    if burn_hook and not title:
        warnings.append("An opening title is missing. Add a specific title in Edit before posting.")
    if requirements and not requirements.captions:
        captions = CaptionResult("", 0, "disabled", ())
    elif captions_override:
        captions = _caption_override(captions_override, end_ms - start_ms, shorts_style=shorts_style)
    else:
        captions = build_captions(transcript, start_ms, end_ms, duration_ms, portrait=height>width)
    warnings.extend(captions.warnings)
    if requirements and requirements.mode == "STORY" and transcript:
        from .dialogue import edge_warnings
        warnings.extend(edge_warnings(transcript, start_ms, end_ms))
    if not captions.count and (not requirements or requirements.captions):
        warnings.append("No captions for this interval. Confirm whether speech requires subtitles.")
    if cues_in_range(sound_cues, start_ms, end_ms):
        warnings.append("Check the timing and level of the added sound cues during playback.")
    srt_name, mp4_name, edit_name = f"{stem}.srt", f"{stem}.mp4", f"{stem}.edit.json"
    srt = work / srt_name if captions.count else None
    if srt:
        write_text(srt, captions.text)

    plan = {
        "schema_version": SCHEMA, "source": str(source), "source_id": source_id,
        "source_duration_ms": duration_ms, "source_start_ms": start_ms, "source_end_ms": end_ms,
        "rights_ref": rights_ref, "layout": layout, "facecam_roi_px": use_roi,
        "gameplay_roi_px": segments[0].gameplay_roi if len(segments) == 1 else None,
        "segments": [asdict(segment) for segment in segments],
        "framing_warnings": framing_warnings,
        "audio_stream": audio_stream, "audio_profile": audio_profile, "caption_position": caption_position,
        "caption_timing": captions.timing, "transcript_path": str(transcript_path) if transcript_path else None,
        "captions_path": str(published / srt_name) if srt else None,
        "captions_sha256": digest_file(srt) if srt else None,
        "transcript_sha256": transcript_sha256, "width": width, "height": height, "profile": profile,
        "shorts_style": shorts_style,
        "title": title, "title_source": title_source if title else None, "burn_hook": burn_hook,
        "title_resolution": title_resolution, "cast_card": card,
        "human_review_required": True, "fit_facecam": framing.fit_facecam,
    }
    if captions.timing == "disabled" and captions_override:
        # Keep a private copy for future edits, never pass it to the renderer
        # or publish it as an active subtitle track.
        retained = work / "retained-captions.srt"
        retained.write_bytes(captions_override.read_bytes())
        plan["retained_caption_sha256"] = digest_file(retained)
    if source_link is not None:
        plan["source_link"] = source_link
    if requirements:
        plan["requirements"] = asdict(requirements)
    if framing.detection:
        plan["facecam_detection"] = framing.detection
    if framing.subject_tracking is not None:
        plan["subject_tracking"] = framing.subject_tracking
    if sound_cues:
        plan["sound_cues"] = [asdict(cue) for cue in sound_cues]
    disposition = "NEEDS_FRAMING" if shorts_style and any(s.layout == "letterbox" for s in segments) else "NEEDS_REVIEW"
    plan["visual_disposition"] = disposition

    mean = None
    loudness = None
    preview_hash = None
    measured_duration = None
    encoder = "libx264"
    audio_warning = False
    if render:
        mp4 = work / mp4_name
        shot_plan = shot_evidence = None
        if (shorts_style and disposition != "NEEDS_FRAMING" and not burn_hook and not closing_cta and not sound_cues
                and audio_profile == "original"
                and find_spec("jsonschema") is not None):
            from .shotcomposer.framing_adapter import framing_shots

            shot_plan, shot_evidence, compilation = framing_shots(
                source, source_id, rights_ref, segments, width, height, audio_stream)
            if shot_plan is not None:
                plan["shot_plan"], plan["shot_evidence"] = shot_plan, shot_evidence
            else:
                plan["shot_adapter_result"] = compilation
        rendered = render_preview(source, mp4, start_ms, end_ms, width, height,
                       captions_path=srt, audio_stream=audio_stream,
                       **({"shot_plan": shot_plan, "shot_evidence": shot_evidence} if shot_plan else {"segments": segments}),
                       caption_position=caption_position, audio_profile=audio_profile, shorts=shorts_style, measure_audio=True,
                       hook=title if burn_hook else None, sound_cues=sound_cues,
                       **({"closing_cta":closing_cta} if closing_cta else {}),
                       **({"caption_theme": requirements.caption_style} if requirements and requirements.caption_style!="classic" else {}),
                       **({"prefer_nvenc": True} if requirements and requirements.hardware == "gpu" else {}))
        inspection = rendered.pop("inspection")
        if shot_plan is not None:
            plan["shot_render_report"] = rendered
        if requirements and requirements.hardware == "gpu":
            encoder = (rendered or {}).get("encoder", "libx264")
            if encoder != "h264_nvenc":
                warnings.append("NVIDIA encoding did not produce a verified clip. This clip used the CPU encoder.")
        if requirements:
            measured_duration = inspection["duration_ms"]
            lo, hi = requirements.bounds
            # The source interval is exact. Allow only normal frame/AAC mux quantization.
            if abs(measured_duration - (end_ms-start_ms)) > 100 or not lo - 100 <= measured_duration <= hi + 100:
                raise RuntimeError("The encoded clip duration exceeds the requested tolerance")
        measured = inspection["mean_dbfs"]
        mean = measured if math.isfinite(measured) else None
        audio_warning = mean is None or mean < -55
        loudness = inspection["loudness"]
        if audio_warning:
            warnings.append("Export audio is very quiet or silent. Compare with the source.")
        if loudness["true_peak_dbtp"] is not None and loudness["true_peak_dbtp"] > -.2:
            warnings.append("Export audio true peak is near or above clipping")
        preview_hash = digest_file(mp4)
        # Declared completed renderer input, not a visual OCR verification.
        title_resolution["rendered"] = bool(burn_hook and title)
    write_json(work / edit_name, plan)

    return {
        "preview": str(published / mp4_name) if render else None,
        "edit_spec": str(published / edit_name),
        "captions_srt": str(published / srt_name) if srt else None,
        **({"media_duration_ms": measured_duration, "width": width, "height": height, "encoder": encoder} if requirements else {}),
        "transcript_excerpt": " ".join(
            s.text for s in transcript if start_ms <= s.start_ms and s.end_ms <= end_ms
        )[:500],
        "caption_cues": captions.count, "caption_timing": captions.timing, "audio_mean_dbfs": mean,
        "has_caption_edits": captions.timing == "editor_supplied" or "retained_caption_sha256" in plan,
        "audio_warning": audio_warning, "loudness": loudness, "review_status": "pending",
        "visual_disposition": disposition,
        "visual_renderer": "shotcomposer" if render and plan.get("shot_plan") else "layout_segments" if render else None,
        "layout_review_required": bool(framing.warnings or layout_override or has_gameplay_crop),
        "publish_status": "disabled", "rights_ref": rights_ref, "warnings": list(dict.fromkeys(warnings)),
        "artifact_sha256": {"preview": preview_hash, "edit_spec": digest_file(work / edit_name),
                            "captions_srt": plan["captions_sha256"]},
        "layout": layout, "facecam_roi_px": use_roi, "gameplay_roi_px": plan["gameplay_roi_px"],
        "audio_stream": audio_stream, "fit_facecam": framing.fit_facecam,
        "title": title, "title_source": title_source if title else None,
        "title_resolution": title_resolution, "cast_card": card,
        "onscreen_title": title if render and burn_hook else None,
        "closing_cta": closing_cta if render else "",
        **({"facecam_detection": framing.detection} if framing.detection else {}),
        **({"subject_id": framing.subject_tracking["subject_id"]} if framing.subject_tracking else {}),
    }


def _review_details(clip, candidate, transcript):
    """Render unverified model explanations separately from source-clock evidence."""
    start_ms, end_ms = candidate["start_ms"], candidate["end_ms"]
    parts = []
    reason = candidate.get("rationale")
    if isinstance(reason, str) and reason.strip():
        model_methods = {"batch_story", "batch_director", "evolution_director_verified", "grounded_semantic"}
        label = ("Unverified model notes" if candidate.get("ranking_method") in model_methods
                 else "Unverified selection notes")
        parts.append(f"<details><summary>{label}</summary>"
                     "<p>Check the footage before using this description.</p>"
                     f"<p>{escape(reason)}</p></details>")

    boundary = clip.get("boundary")
    if (isinstance(boundary, dict) and boundary.get("method") in {"story", "director"}
            and (boundary.get("start_ms"), boundary.get("end_ms")) == (start_ms, end_ms)):
        refs = boundary.get("citations")
        if isinstance(refs, (tuple, list)) and len(refs) == 4:
            evidence = []
            for role, ref in zip(("Setup", "Turning point", "Payoff", "Last beat"), refs):
                if not isinstance(ref, (tuple, list)) or len(ref) != 3:
                    continue
                identifier, left, right = ref
                if (not isinstance(identifier, str) or not re.fullmatch(r"[TF]\d+", identifier)
                        or type(left) is not int or type(right) is not int
                        or not start_ms <= left < right <= end_ms):
                    continue
                modality = "sampled frame" if identifier.startswith("F") else "speech"
                evidence.append(f"<li>{role}: {escape(identifier)} ({modality}), "
                                f"{left / 1000:.3f}-{right / 1000:.3f} s</li>")
            if evidence:
                parts.append("<details><summary>Model-selected boundary references</summary>"
                             "<p>Source-clock times; the proposed roles are not independently verified.</p>"
                             f"<ul>{''.join(evidence)}</ul></details>")

    if transcript:
        from .signals import contained_speech

        quotes = []
        for segment in contained_speech(list(transcript), start_ms, end_ms):
            if start_ms <= segment.start_ms < segment.end_ms <= end_ms and segment.text.strip():
                quotes.append(f"<li>{segment.start_ms / 1000:.3f}-{segment.end_ms / 1000:.3f} s: "
                              f"{escape(segment.text)}</li>")
        if quotes:
            parts.append("<details><summary>Dialogue evidence (ASR, approximate)</summary>"
                         "<p>Only text with timing contained in this interval. "
                         "Check the original speech and meaning.</p>"
                         f"<ul>{''.join(quotes)}</ul></details>")
    return ''.join(parts)


def review_page(path: Path, clips: list[dict], title: str, *, transcript=()) -> None:
    items = []
    for index, clip in enumerate(clips, 1):
        candidate = clip.get("candidate", clip)
        start = candidate["start_ms"] / 1000
        end = candidate["end_ms"] / 1000
        warnings = ''.join(f"<li>{escape(item)}</li>" for item in clip.get("warnings", []))
        caption = clip.get("captions_srt")
        preview = clip.get("preview")
        media = (f'<video controls preload="metadata" src="{quote(Path(preview).name)}"></video>'
                 if preview else '<p>Preview has not been rendered.</p>')
        reasons = _review_details(clip, candidate, transcript)
        captions = (f'<a href="{quote(Path(caption).name)}">Captions</a> · ' if caption else "")
        heading = escape(clip["title"]) if clip.get("title") else f"Clip {index}"
        items.append(f"<article>{media}<div><h2>{heading}</h2><p>{start:.2f}–{end:.2f} s</p>"
                     f"{reasons}<ul>{warnings}</ul>{captions}"
                     f'<a href="{quote(Path(clip["edit_spec"]).name)}">Edit plan</a></div></article>')
    content = ''.join(items) or "<p>No candidates met the review criteria.</p>"
    html = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
:root{{color-scheme:dark}} body{{font:16px system-ui;margin:2rem auto;padding:0 1rem;max-width:880px;background:#15171b;color:#ebedf1}}
article{{display:flex;flex-wrap:wrap;gap:1.5rem;border-top:1px solid #484c55;padding:1.5rem 0}}
video{{width:min(260px,100%);height:auto;background:#101419;align-self:flex-start}}article div{{flex:1;min-width:240px}}
a{{color:#93d7ed}}li{{margin:.4rem 0}}
</style>
<h1>{escape(title)}</h1>
<p>Watch each cut and check the audio, captions, and framing. Use the edit plan to revise a clip.</p>
{content}</html>
"""
    write_text(path, html)


def approve(review: Path, destination: Path, *, reviewer: str, clip_index: int,
            watched: bool) -> dict:
    if not watched or not reviewer.strip():
        raise ValueError("Supply a reviewer and confirm playback before approval")
    data = json.loads(review.read_text(encoding="utf-8-sig"))
    if data.get("schema_version") != SCHEMA:
        raise ValueError("Approval needs a current review manifest")
    rows = data.get("clips", [data])
    if not 1 <= clip_index <= len(rows) <= 3:
        raise ValueError("Choose an existing review clip between 1 and 3")
    clip = rows[clip_index - 1]
    if clip.get("visual_disposition") == "NEEDS_FRAMING":
        raise ValueError("Reframe the diagnostic clip before approval")
    if clip.get("publish_status") != "disabled" or not clip.get("rights_ref", "").strip():
        raise ValueError("Clip is missing review or rights metadata")
    hashes = clip.get("artifact_sha256", {})
    extra_artifacts = ("shot_evidence", "render_report")
    for key in ("preview", "edit_spec", "captions_srt", *extra_artifacts):
        filename = clip.get(key)
        if not filename and key == "captions_srt":
            if hashes.get(key) is not None:
                raise ValueError("Caption artifact metadata is inconsistent")
            continue
        if key in extra_artifacts and not filename and key not in hashes:
            continue
        if not filename or not hashes.get(key):
            raise ValueError(f"Render the clip before approval: missing {key}")
        path = Path(filename)
        if digest_file(path) != hashes[key]:
            raise ValueError(f"{key} changed. Rerender and review the new revision.")
    result = {
        "schema_version": "chomp-approval/1", "manifest": str(review.resolve()),
        "manifest_sha256": digest_file(review), "job_id": data["job_id"], "clip_index": clip_index,
        "reviewer": reviewer.strip(), "approved_at": datetime.now(timezone.utc).isoformat(),
        "source_id": data["source_id"], "artifact_sha256": hashes, "rights_ref": clip["rights_ref"],
        "preview": clip["preview"], "publish_status": "disabled",
    }
    write_json(destination, result, exclusive=True)
    return result
