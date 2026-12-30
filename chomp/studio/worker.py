"""Private, one-job subprocess entry point for Studio and the job CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
from time import monotonic
import sys

from ..artifacts import artifact_lock, write_json
from ..clipcontrol import ClipControl
from ..director.provider import CodexCLI
from ..evolution import EvolutionConfig
from ..manual import rerender
from ..local_runtime import editor
from ..pipeline import process
from ..streambridge.acquire import acquire, verify_local
from ..streambridge.live import LiveOptions, monitor_live, run_live
from ..streambridge.source import BridgeError
from .jobs import Store, corrected_srt, read, safe_path


def prepare_media(store,jid,cfg,secrets,tick):
    tick("resolving_source")
    path = (store.asset(cfg["upload"]) if cfg.get("upload") else
            Path(cfg["local_file"]).expanduser().resolve() if cfg.get("local_file") else None)
    transcript = (store.asset(cfg["transcript_upload"], transcript=True) if cfg.get("transcript_upload") else
                  Path(cfg["local_transcript"]).expanduser().resolve() if cfg.get("local_transcript") else None)
    if cfg.get("original_identity"):
        from .local_recording import identity
        if identity(path) != cfg["original_identity"]:
            raise ValueError("The original recording changed before processing. Select it again.")
    if cfg.get("upload") or cfg.get("original_identity"):
        verify_local(path, remote=True)
    source = cfg.get("source") or secrets.get("source")
    remote = secrets.get("media_url")
    if path and remote:
        raise ValueError("Choose either the original file or the creator media URL")
    link = None
    if source or remote:
        if not source and remote:
            source = remote
        tick("acquiring_media")
        acquired = acquire(source, store.root / "acquisition", rights_ref=cfg["rights_ref"], confirmed=True,
                           media_file=path, media_url=remote if not path else None,
                           youtube_download=cfg.get("youtube_download", False),
                           youtube_quality=cfg.get("youtube_quality", "1080"),
                           twitch_download=cfg.get("twitch_download", False),
                           progress=lambda s: tick("acquiring_media", bytes_received=s.get("bytes_received"),
                                                    bytes_total=s.get("bytes_total"),
                                                    _force_progress=s.get("status") in {"completed","failed","cancelled"}))
        path, link = acquired.path, acquired.provenance()
    if not path:
        raise BridgeError("media_unavailable", "Attach an authorized recording or creator media URL.")
    return path, transcript, link


def recording(store, jid, cfg, secrets, requirements, tick):
    evolution, provider = models(cfg, requirements)
    if requirements.mode == "STORY":
        if provider is None:
            raise ValueError("Story mode requires a Director")
        if cfg.get("local_director") and not cfg.get("local_model"):
            _ = provider.fingerprint
        if store.status(jid).get("retry_of") or (cfg.get("_adaptive") and os.getenv("CHOMP_LLAMA_GPU_RUNTIME") == "1"):
            from dataclasses import replace
            evolution = replace(evolution, retry=jid)
        elif requirements.dialogue_only and cfg.get("_port") and cfg.get("local_model") in ("4b","9b"):
            from ..local_runtime import server_path
            provider.cache_dialogue(store.root/"runs"/".analysis"/"dialogue",cfg["local_model"],Path(cfg.get("_runtime_executable") or server_path()))
    if cfg.get("section_minutes"):
        from .rolling import run
        return run(store,jid,cfg,requirements,evolution,provider,tick)
    path, transcript, link = cfg["_media"]
    tick("processing_source")
    result = process(path, store.root / "runs", rights_ref=cfg["rights_ref"], transcript_path=transcript,
                     transcribe=cfg.get("transcribe", True), asr_model=cfg.get("asr_model") or "small",
                     asr_device=cfg.get("asr_device", "cpu"), render=True, requirements=requirements,
                     evolution=evolution, evolution_provider=provider, progress=tick, source_link=link)
    return result, store.root / "runs" / result["job_id"] / "review_queue.json"


def models(cfg, requirements):
    def optional(name):
        value = os.getenv(name)
        return Path(value) if value else None
    provider = CodexCLI(cfg["provider_model"], effort="low") if cfg.get("provider_model") else None
    if cfg.get("local_director"):
        from ..story_provider import LocalDirector
        # The trial ranker can suggest misleading edges. Enable only for deliberate comparisons.
        root = optional("CHOMP_STUDIO_MINILM") if os.getenv("CHOMP_TRIAL_DIALOGUE") == "1" else None
        provider = cfg.get("_adaptive") or LocalDirector(cfg.get("_port", 18941), embeddings=root,
            runtime_backend=cfg.get("_runtime_backend"), runtime_executable=cfg.get("_runtime_executable"))
    evolution = EvolutionConfig(profile=requirements.hardware, embeddings=optional("CHOMP_STUDIO_MINILM"),
        audio_model=optional("CHOMP_STUDIO_YAMNET"), visual_model=optional("CHOMP_STUDIO_CLIP"),
        min_ms=requirements.bounds[0], max_ms=requirements.bounds[1],
        reasoning_calls=requirements.calls, reasoning_seconds=requirements.reasoning_seconds)
    return evolution, provider


def live(store, jid, cfg, secrets, requirements, tick):
    tick("resolving_source")
    spool = Path(cfg["local_spool"]).expanduser().resolve() if cfg.get("local_spool") else None
    feed = secrets.get("feed_url")
    value = cfg.get("source") or secrets.get("source") or feed or (str(spool) if spool else None)
    if not value:
        raise BridgeError("media_unavailable", "Attach an authorized HLS feed or a CLI producer spool to capture media.")
    evo, provider = models(cfg, requirements)
    live_id = jid
    result = run_live(value, store.root / "live", rights_ref=cfg["rights_ref"], confirmed=True,
        spool=spool, feed_url=feed, job_id=live_id,
        options=LiveOptions(max_seconds=cfg.get("live_seconds", 300), asr_model=(cfg.get("asr_model") or "small")
                            if cfg.get("transcribe", True) else None, asr_device=cfg.get("asr_device", "cpu"),
                            idle_seconds=30, max_clips=requirements.clips, min_ms=requirements.bounds[0],
                            max_ms=requirements.bounds[1], audio_stream=requirements.audio_stream,
                            layout=requirements.layout, hardware_profile=requirements.hardware, render=True,
                            requirements=requirements, evolution=evo, provider=provider),
        progress=lambda s: tick("capturing", ingested_chunks=s.get("ingested_chunks", 0),
                               clock_ms=s.get("clock_ms", 0), pending=len(s.get("pending", [])),
                               produced=sum(bool(i.get("preview")) and i.get("visual_disposition") != "NEEDS_FRAMING"
                                            for i in s.get("ready", ())),
                               framing_diagnostics=len(s.get("framing_diagnostics", ())), feed_status=s["status"]))
    clips, diagnostics = [], []
    ready, needs_framing = result.get("ready", ()), result.get("framing_diagnostics", ())
    for forced_diagnostic, items in ((False, ready), (True, needs_framing)):
        for item in items:
            if not item.get("preview"):
                continue
            preview = safe_path(store.root, item["preview"])
            report = read(preview.with_name("manual_review.json"))
            clip = {**report, "start_ms": item["start_ms"], "end_ms": item["end_ms"],
                    "window_start_ms": item["window_start_ms"], "candidate_id": item["candidate_id"],
                    "candidate": {"start_ms": item["start_ms"], "end_ms": item["end_ms"],
                                  "ranking_method": item.get("ranking_method"), "rationale": item.get("rationale"),
                                  "transcript_excerpt": item.get("description")}}
            if forced_diagnostic or "NEEDS_FRAMING" in (item.get("visual_disposition"), report.get("visual_disposition")):
                diagnostics.append({**clip, "epoch": item.get("epoch"), "clock_source": item.get("clock_source"),
                                    "candidate_ledger": item.get("candidate_ledger"),
                                    "source_window_retained": bool(report.get("source"))
                                    and safe_path(store.root, report["source"]).is_file(),
                                    "visual_disposition": "NEEDS_FRAMING"})
            else:
                clips.append(clip)
    counts = {**requirements.export_summary(len(clips)), "framing_diagnostics": len(diagnostics)}
    manifest = {"job_id": jid, "clips": clips, "framing_diagnostics": diagnostics,
                "candidate_count": len(ready) + len(needs_framing) + len(result.get("pending", ())),
                "duration_ms": result.get("clock_ms"), "requirements": requirements.public(),
                "count_result": counts, "analysis_status": "partial"
                if result["status"] != "ended" else "complete", "warnings": [result.get("stop_reason", "Capture finished")]}
    path = store.folder(jid) / "live-review.json"
    write_json(path, manifest)
    return manifest, path


def main(root, jid):
    store = Store(root)
    cfg = read(store.folder(jid) / "request.json")
    secrets = json.load(sys.stdin)

    last_acquisition = None

    def tick(stage, *, _force_progress=False, **details):
        nonlocal last_acquisition
        # Cancellation remains checked even for progress snapshots that will
        # not be persisted. The acquisition receipt and validation are separate.
        if (store.folder(jid) / "stop").exists():
            raise InterruptedError("Cancelled")
        if stage == "acquiring_media" and details.get("bytes_received") is not None:
            now = monotonic()
            received, total = details["bytes_received"], details.get("bytes_total")
            if last_acquisition is not None:
                previous_at, previous_received, previous_total = last_acquisition
                if (not _force_progress and received >= previous_received and total == previous_total
                        and (total is None or received < total) and now-previous_at < .5):
                    # Studio polls every 900ms; a transport callback burst
                    # would otherwise write an invisible atomic state update.
                    return
            last_acquisition = now, received, total
        else:
            last_acquisition = None
        store.update(jid, stage=stage, progress={k: v for k, v in details.items() if v is not None})

    try:
        from contextlib import nullcontext
        rolling = cfg.get("section_minutes")
        if cfg["kind"]=="recording" and not rolling:
            with artifact_lock(store.root/".download.lock",timeout=43200):
                cfg["_media"] = prepare_media(store,jid,cfg,secrets,tick)
        tick("waiting_for_editor")
        with nullcontext() if rolling else artifact_lock(store.root / ".engine.lock", timeout=43200):
            if cfg["kind"] == "revision":
                reason = None
                captions_override = None
                if "revision" in cfg:
                    reviewed = store.clip(cfg["parent"], cfg["clip_index"], revision=cfg["revision"])
                    if cfg.get("caption_edits"):
                        captions_override = store.folder(jid) / "corrected.srt"
                        captions_override.write_text(corrected_srt(store.root, reviewed, cfg["caption_edits"]),
                                                     encoding="utf-8")
                if cfg.get("context_request"):
                    from ..story import revisit
                    original = store.clip(cfg["parent"], cfg["clip_index"], latest=False)
                    parent = read(store.folder(cfg["parent"]) / "request.json")
                    plan = read(safe_path(store.root, cfg["edit_path"]))
                    control = ClipControl.parse(plan["requirements"])
                    if parent.get("local_model")=="auto":
                        parent = {**parent,"local_model":"9b"}
                    with editor(parent, store.folder(jid), tick) as managed:
                        _, provider = models(managed, control)
                        cut = revisit(plan, original["candidate"], control, provider, cfg["context_request"], tick)
                    cfg.update(start_ms=cut.start, end_ms=cut.end)
                    reason = cut.reason
                    shift = original.get("window_start_ms",0)
                    if not control.allow_overlap:
                        for sibling in store.clips(cfg["parent"])["clips"]:
                            if (sibling["index"] != cfg["clip_index"] and cut.start+shift < sibling["end_ms"]
                                    and cut.end+shift > sibling["start_ms"]):
                                raise ValueError(f"Proposed edit overlaps clip {sibling['index']}. Original retained.")
                tick("rendering")
                report = rerender(safe_path(store.root, cfg["edit_path"]), store.root / "revisions",
                    captions_override=captions_override,
                    reset_caption_edits=cfg.get("reset_caption_edits",False),
                    title=cfg.get("onscreen_title") or None, closing_cta=cfg.get("closing_cta"),
                    burn_hook=bool(cfg["onscreen_title"]) if cfg.get("onscreen_title") is not None else None,
                    start_s=cfg["start_ms"] / 1000, end_s=cfg["end_ms"] / 1000,
                    facecam_roi=cfg.get("facecam_roi"), gameplay_roi=cfg.get("gameplay_roi"), layout_plan=None,
                    layout=cfg.get("layout"), protected_hud_roi=cfg.get("protected_hud_roi"),
                    streamer_anchor=cfg.get("streamer_anchor"),captions=cfg.get("captions"),caption_style=cfg.get("caption_style"),
                    caption_position=cfg.get("caption_position"),accent=cfg.get("accent"),accent_ms=cfg.get("accent_ms"))
                store.update(jid, status="completed", stage="completed", review_reason=reason, revision_report=report["review_manifest"])
                return 0
            if cfg["kind"] == "monitor":
                tick("resolving_source")
                result = monitor_live(cfg["source"], store.root / "live", rights_ref=cfg["rights_ref"], confirmed=True,
                    seconds=cfg.get("live_seconds", 300), interval=15, job_id=jid,
                    progress=lambda state: tick("monitoring", live_status=state.get("live_status"),
                                               media_status=state.get("media_status")))
                store.update(jid, status="completed", stage="completed", produced=0,
                             progress={"live_status": result.get("live_status"), "media_status": "unavailable"},
                             monitor_summary="Metadata only. No media was captured.")
                return 0
            control = ClipControl.parse(cfg["requirements"])
            operation = live if cfg["kind"] == "live" else recording
            with nullcontext(cfg) if rolling else editor(cfg, store.folder(jid), tick) as managed:
                result, path = operation(store, jid, managed, secrets, control, tick)
            status = "partial" if result.get("analysis_status") == "partial" or result.get("count_result", {}).get("shortfall") else "completed"
            store.update(jid, status=status, stage=status, manifest=str(path),
                         count_result=result.get("count_result"), candidate_count=result.get("candidate_count", 0),
                         produced=result.get("count_result", {}).get("produced", len(result.get("clips", []))),
                         warnings=result.get("warnings", [])[:60],
                         progress={"produced": len(result.get("clips", [])), "candidates": result.get("candidate_count", 0)},
                         timing=result.get("timing"))
            return 0
    except InterruptedError:
        store.update(jid, status="cancelled", stage="cancelled")
    except (BridgeError, FileNotFoundError, ValueError, KeyError, OSError, TypeError, RuntimeError) as exc:
        if isinstance(exc, BridgeError):
            error = exc.public()
        elif isinstance(exc, (ValueError, RuntimeError)):
            error = {"code": "processing_failed", "message": str(exc)[:500]}
        else:
            error = {"code": "processing_failed", "message": "The local worker could not read the source or finish processing."}
        store.update(jid, status="failed", stage="failed", error=error)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2]))
