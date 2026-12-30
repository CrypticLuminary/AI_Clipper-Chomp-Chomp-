"""Persistent local requests and a bounded subprocess supervisor."""
from __future__ import annotations

from collections import deque
from contextlib import suppress
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from threading import RLock, Thread
from time import monotonic, sleep
from uuid import uuid4

from ..artifacts import artifact_lock, digest_file, staged_file, write_json
from ..clipcontrol import ClipControl, PRESETS
from ..reframe import StreamerAnchor
from ..streambridge.source import BridgeError, resolve

ID = re.compile(r"[0-9a-f]{32}\Z")
TERMINAL = {"completed", "partial", "failed", "cancelled"}
SCENE_REVIEW_STAGES = {"checking_story_context", "switching_to_9b", "verifying_model", "loading_model",
                       "running_story_editor"}
SCENE_PROGRESS_FIELDS = ("scene_number", "scenes_total", "scenes_reviewed", "section", "sections")
MAX_UPLOAD = 32 * 1024**3
RESERVE = 256 * 1024**2


def corrected_srt(root, clip, edits):
    """Apply text-only edits to verified, one-based SRT cues."""
    from ..captions import _cue_texts, _portrait_phrase, _sanitize
    if not isinstance(edits, dict) or not edits or not clip.get("captions_srt"):
        raise ValueError("Choose a caption to correct.")
    path = safe_path(root, clip["captions_srt"])
    if path.stat().st_size > 2_000_000:
        raise ValueError("Caption file is too large.")
    data = path.read_bytes()
    if sha256(data).hexdigest() != clip.get("artifact_sha256", {}).get("captions_srt"):
        raise ValueError("Captions changed. Reopen this clip before editing.")
    groups = re.split(r"\n\s*\n", data.decode("utf-8-sig").replace("\r\n", "\n").strip())
    for key, value in edits.items():
        if not isinstance(key, str) or not re.fullmatch(r"[1-9]\d{0,5}", key) or int(key) > len(groups):
            raise ValueError("Unknown caption number.")
        if not isinstance(value, str) or not 0 < len(value) <= 112 or _sanitize(value) != value:
            raise ValueError(f"Caption {key} needs plain text without markup or extra spaces.")
        lines = _cue_texts(value)
        if len(lines) != 1 or " ".join(lines[0].splitlines()) != value:
            raise ValueError(f"Shorten caption {key} to fit two lines.")
        number, clock, *_ = groups[int(key)-1].splitlines()
        groups[int(key)-1] = "\n".join((number, clock, _portrait_phrase(lines[0])))
    return "\n\n".join(groups) + "\n"


def utc():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe_path(root, path):
    root = root.resolve()
    path = Path(path).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("The file is outside the job workspace")
    return path


def verified_preview(root, clip):
    """Require the current render receipt for approval and individual downloads."""
    if not clip.get("preview"):
        raise ValueError("Render a video before approving or downloading it.")
    path = safe_path(root, clip["preview"])
    if digest_file(path) != clip.get("artifact_sha256", {}).get("preview"):
        raise ValueError("The video changed or has no render receipt. Render and review it again.")
    return path


class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def folder(self, job):
        if not isinstance(job, str) or not ID.fullmatch(job):
            raise ValueError("Invalid job identifier")
        return safe_path(self.root, self.root / "jobs" / job)

    def status(self, job):
        path = self.folder(job)
        with artifact_lock(path / ".state.lock", timeout=3) if path.is_dir() else suppress():
            if not (path / "state.json").is_file():
                raise FileNotFoundError("Job not found")
            return read(path / "state.json")

    def update(self, job, **fields):
        path = self.folder(job)
        with artifact_lock(path / ".state.lock", timeout=4):
            now = utc()
            state = read(path / "state.json") if (path / "state.json").exists() else {"id": job, "created_at": now}
            events = state.get("events", [])
            stage = fields.get("stage")
            previous_progress = state.get("progress", {})
            if stage in SCENE_REVIEW_STAGES and previous_progress.get("scene_number") and "progress" in fields:
                scene = {name: previous_progress[name] for name in SCENE_PROGRESS_FIELDS if name in previous_progress}
                fields["progress"] = {**scene, **fields["progress"]}
            if stage and (stage != state.get("stage") or not state.get("stage_started_at")):
                state["stage_started_at"] = now
            if stage and not any(event["stage"] == stage for event in events):
                events = [*events[-79:], {"stage": stage, "at": now}]
            state.update(fields, updated_at=now, events=events)
            write_json(path / "state.json", state)
            return state

    def list(self):
        base = self.root / "jobs"
        if not base.exists():
            return []
        items = []
        for path in base.iterdir():
            if ID.fullmatch(path.name):
                with suppress(OSError, ValueError, RuntimeError):
                    # State files are atomically replaced. Avoid locking every historical job on every playback.
                    items.append(read(path / "state.json"))
        return sorted(items, key=lambda j: j["created_at"], reverse=True)

    def history(self):
        result = []
        for job in self.list():
            row = {k:job.get(k) for k in ("id","label","status","kind","created_at","stage","produced")}
            if row["label"] == "Local recording" and row["kind"]=="recording":
                with suppress(OSError,ValueError,TypeError):
                    config = read(self.folder(job["id"])/"request.json")
                    if config.get("local_file"):
                        row["label"] = Path(config["local_file"]).name or row["label"]
            result.append(row)
        return result

    def upload(self, stream, length, name):
        if type(length) is not int or not 1 <= length <= MAX_UPLOAD:
            raise ValueError("Select a nonempty video no larger than 32 GiB")
        ext = Path(name).suffix.lower()
        if ext not in {".mp4", ".mov", ".mkv", ".webm", ".ts", ".avi", ".m4v", ".json"}:
            raise ValueError("Choose an MP4, MOV, MKV, WebM, TS, AVI, M4V or transcript JSON")
        if ext == ".json" and length > 16 * 1024**2:
            raise ValueError("Transcript JSON must be smaller than 16 MiB")
        if shutil.disk_usage(self.root).free < length + RESERVE:
            raise ValueError("Insufficient free disk space for this upload")
        ident = uuid4().hex
        folder = safe_path(self.root, self.root / "uploads" / ident)
        folder.mkdir(parents=True)
        path = folder / ("upload" + ext)
        try:
            with staged_file(path) as tmp:
                remaining = length
                digest = sha256()
                with tmp.open("wb") as out:
                    while remaining:
                        data = stream.read(min(remaining, 256 * 1024))
                        if not data:
                            raise ValueError("Upload stopped before all bytes arrived")
                        out.write(data)
                        digest.update(data)
                        remaining -= len(data)
                        if shutil.disk_usage(self.root).free < RESERVE:
                            raise ValueError("The workspace reached its free-space reserve")
                ident = sha256((digest.hexdigest() + ext).encode()).hexdigest()[:32]
                shared = safe_path(self.root, self.root / "uploads" / ident)
                with artifact_lock(self.root / ".uploads" / f"{ident}.lock", timeout=10):
                    shared.mkdir(exist_ok=True)
                    target = shared / path.name
                    if not target.exists():
                        tmp.replace(target)
            folder.rmdir()
        except BaseException:
            with suppress(OSError):
                folder.rmdir()
            raise
        return {"id": ident, "name": Path(name.replace("\\", "/")).name[:180], "bytes": length}

    def asset(self, ident, *, transcript=False):
        if not isinstance(ident, str) or not ID.fullmatch(ident):
            raise ValueError("Invalid upload identifier")
        folder = safe_path(self.root, self.root / "uploads" / ident)
        files = list(folder.glob("upload.*"))
        if len(files) != 1 or (files[0].suffix == ".json") != transcript:
            raise FileNotFoundError("Upload is missing or the wrong type")
        return safe_path(folder, files[0])

    def presets(self):
        path = self.root / "presets.json"
        with artifact_lock(self.root / ".presets.lock", timeout=4):
            return {**PRESETS, **(read(path) if path.exists() else {})}

    def save_preset(self, name, values):
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name) or name in PRESETS:
            raise ValueError("Use a new preset name with letters, numbers, spaces, hyphens or underscores")
        settings = ClipControl.parse(values)
        path = self.root / "presets.json"
        with artifact_lock(self.root / ".presets.lock", timeout=4):
            current = read(path) if path.exists() else {}
            if len(current) >= 30 and name not in current:
                raise ValueError("The local preset limit is 30")
            current[name] = {k: getattr(settings, k) for k in settings.__dataclass_fields__}
            write_json(path, current)
        return self.presets()

    def public(self, state):
        # Paths and the original provider responses are available only to the local worker.
        return {k: v for k, v in state.items() if k not in {"manifest", "revision_report"}}

    def manifest(self, jid):
        state = self.status(jid)
        path = state.get("manifest")
        if not path:
            raise FileNotFoundError("This job has no completed review")
        return read(safe_path(self.root, path))

    def clips(self, jid, *, private=False):
        state = self.status(jid)
        if not state.get("manifest"):
            return {"clips": [], "count_result": state.get("count_result")}
        manifest = self.manifest(jid)
        from .video_review import annotate,receipt,caption_review
        folder = self.folder(jid)
        config = read(folder/"request.json") if (folder/"request.json").exists() else {}
        revisions = {}
        for job in self.list():
            if job.get("parent") == jid and job["status"] == "completed" and job.get("revision_report"):
                revisions.setdefault(job["clip_index"], job)
        output = []
        for idx, raw in enumerate(manifest["clips"], 1):
            item = raw.get("candidate", raw)
            latest = revisions.get(idx)
            row = read(safe_path(self.root, latest["revision_report"])) if latest else raw
            offset = raw.get("window_start_ms", 0)
            start, end = ((row["start_ms"] + offset, row["end_ms"] + offset) if latest else
                          (item["start_ms"], item["end_ms"]))
            original_window = (start,end) == (item["start_ms"],item["end_ms"])
            feedback = self.folder(jid) / f"feedback-{idx}.json"
            preview_hash = row.get("artifact_sha256", {}).get("preview")
            check_file = receipt(folder,preview_hash,row)
            sample = read(check_file) if preview_hash and check_file.is_file() else None
            current_feedback = next((f for f in reversed(read(feedback)) if f.get("preview_sha256") == preview_hash),
                                    None) if feedback.is_file() else None
            # Older Studio versions could approve framing diagnostics.
            if (row.get("visual_disposition") == "NEEDS_FRAMING"
                    and (current_feedback or {}).get("decision") == "approve"):
                current_feedback = None
            output.append({"index": idx, "captions": row.get("caption_timing") != "disabled" and bool(row.get("caption_cues")), "source_released":raw.get("source_released",False), "candidate_id": raw.get("candidate_id"),
                "start_ms": start, "end_ms": end, "media_duration_ms": row.get("media_duration_ms"),
                "overlay_check": sample if sample and sample.get("sha256")==preview_hash else None,
                "audio_mean_dbfs":row.get("audio_mean_dbfs"),"audio_warning":row.get("audio_warning"),
                "cast_card":row.get("cast_card"),"window_start_ms":offset,
                "has_caption_edits":row.get("has_caption_edits",row.get("caption_timing")=="editor_supplied"),
                "dialogue_only":bool((manifest.get("requirements") or {}).get("dialogue_only")),
                "onscreen_title":row.get("onscreen_title"), "closing_cta":row.get("closing_cta",""),
                "title_resolution":row.get("title_resolution"),
                "title": row.get("title"), "description": (row if latest else item).get("transcript_excerpt"),
                "beats": raw.get("boundary", {}).get("citations", []) if original_window and item.get("ranking_method") == "batch_story" else [],
                "reason": (latest or {}).get("review_reason") or (item.get("rationale") if original_window else None), "ranking_method": item.get("ranking_method"),
                "warnings": row.get("warnings", []), "layout": row.get("layout"), "width": row.get("width"),
                "height": row.get("height"), "has_video": bool(row.get("preview")),
                "visual_disposition": row.get("visual_disposition"),
                "revision": latest["id"] if latest else None,
                "feedback": current_feedback, "encoder": row.get("encoder")})
            if output[-1]["captions"]:
                output[-1]["_caption_review"] = caption_review(self.root,row)
            if private and row.get("preview"):
                output[-1]["_preview"] = row["preview"]
                output[-1]["_source_id"] = manifest.get("source_id")
                output[-1]["_edit_spec"] = row.get("edit_spec")
                output[-1]["_offset"] = offset
                output[-1]["_hashes"] = row.get("artifact_sha256",{})
                output[-1]["caption_cues"] = row.get("caption_cues")
                output[-1]["caption_timing"] = row.get("caption_timing")
                if row.get("caption_cues") and row.get("captions_srt"):
                    srt = safe_path(self.root,row["captions_srt"])
                    if srt.suffix.lower()==".srt" and srt.is_file():
                        output[-1]["_srt"] = srt
        annotate(output,config.get("campaign"),manifest.get("requirements") or {})
        return {"clips": output, "count_result": manifest.get("count_result"), "source_duration_ms": manifest.get("duration_ms"),
                "analysis_warnings": manifest.get("analysis_warnings", []), "requirements": manifest.get("requirements")}

    def clip(self, job, index, *, latest=True, revision=...):
        manifest = self.manifest(job)
        if type(index) is not int or not 1 <= index <= len(manifest["clips"]):
            raise FileNotFoundError("Clip not found in this job")
        if latest:
            for row in self.list():
                if (row.get("parent"), row.get("clip_index"), row["status"]) == (job, index, "completed"):
                    if revision is not ... and row["id"] != revision:
                        raise ValueError("A newer revision is ready. Reopen the job and check it before deciding.")
                    return read(safe_path(self.root, row["revision_report"]))
        if revision is not ... and revision is not None:
            raise ValueError("This revision is unavailable. Reopen the job to review the current video.")
        return manifest["clips"][index - 1]

    def feedback(self, job, index, decision, note="", revision=...):
        clip = self.clip(job, index, revision=revision)
        if decision not in {"approve", "reject", "uncertain"} or not isinstance(note, str) or len(note) > 1000:
            raise ValueError("Choose approve, reject or uncertain and an optional note up to 1000 characters")
        if decision == "approve":
            if clip.get("visual_disposition") == "NEEDS_FRAMING":
                raise ValueError("Reframe the diagnostic clip before approval")
            verified_preview(self.root, clip)
        folder = self.folder(job)
        path = folder / f"feedback-{index}.json"
        with artifact_lock(folder / ".feedback.lock", timeout=3):
            rows = read(path) if path.exists() else []
            if len(rows) >= 1000:
                raise ValueError("This clip has reached its feedback history limit")
            row = {"decision": decision, "note": note, "at": utc(),
                   "preview_sha256": clip.get("artifact_sha256", {}).get("preview")}
            write_json(path, [*rows, row])
        return row


class Manager:
    def __init__(self, root):
        self.store = Store(root)
        self.lock = RLock()
        self.priorities = {}
        self.waiting = deque()
        self.thread = None
        self.active = {}
        self.running = set()
        self.closed = False
        self.secrets = {}

    def start_many(self, spec):
        """Preflight the entire YouTube queue before scheduling any workers."""
        links = spec.get("sources")
        if (not isinstance(links, list) or not 1 <= len(links) <= 500
                or spec.get("source") or spec.get("transcript_upload")
                or spec.get("youtube_download") is not True):
            raise ValueError("Supply 1 to 500 YouTube links without a shared recording or transcript")
        common = {k:v for k,v in spec.items() if k != "sources"}
        pending = {}
        for link in links:
            if not isinstance(link, str) or not link.strip() or len(link)>2048:
                raise ValueError("Invalid batch source")
            config, secrets = self._prepare({**common, "source":link.strip()})
            pending.setdefault(config["source"], (config,secrets))
        with self.lock:
            if len(self.waiting) + len(pending) > 500:
                raise ValueError("The local job queue holds up to 500 waiting jobs")
            return [self._enqueue(*pair) for pair in pending.values()]

    def start(self, spec, *, trusted_local=False, selection=None):
        return self._enqueue(*self._prepare(spec, trusted_local=trusted_local, selection=selection))

    def _prepare(self, spec, *, trusted_local=False, selection=None):
        if not isinstance(spec, dict):
            raise ValueError("Job request must be an object")
        fields = {"recording_name", "section_minutes", "context_minutes", "keep_sections", "campaign", "priority", "source", "media_url", "feed_url", "upload", "transcript_upload", "rights_ref", "confirmed",
                  "requirements", "local_model", "local_director", "provider_model", "provider_confirmed", "transcribe", "asr_model", "asr_device",
                  "youtube_download", "youtube_quality", "twitch_download", "timeout", "kind", "live_seconds", "local_file", "local_transcript", "local_spool"}
        if set(spec) - fields:
            raise ValueError("Unknown job parameters")
        if "recording_name" in spec and (not spec.get("upload") or not isinstance(spec["recording_name"],str)
                or not re.fullmatch(r"[^/\\\x00-\x1f]{1,255}",spec["recording_name"])):
            raise ValueError("Invalid recording name")
        policy = ClipControl.parse(spec.get("requirements", {}))
        from ..streambridge.youtube import QUALITIES
        if spec.get("youtube_quality", "1080") not in QUALITIES:
            raise ValueError("Choose a supported YouTube source quality")
        if spec.get("confirmed") is not True or not isinstance(spec.get("rights_ref"), str) \
                or not spec["rights_ref"].strip() or len(spec["rights_ref"]) > 1000:
            raise ValueError("Provide a rights reference and confirm permission")
        if not trusted_local and any(k in spec for k in ("local_file", "local_transcript", "local_spool")):
            raise ValueError("Browser requests must use uploaded files")
        if selection:
            if spec.get("kind","recording")!="recording" or any(spec.get(k) for k in
                    ("upload","media_url","feed_url","youtube_download","twitch_download","section_minutes")):
                raise ValueError("Use one recording at a time with Open original.")
            path, signature = selection
            spec = {**spec,"local_file":str(path),"original_identity":signature,"recording_name":path.name}
        for field in ("upload", "transcript_upload"):
            if spec.get(field):
                self.store.asset(spec[field], transcript=field == "transcript_upload")
        local = spec.get("local_director", False)
        if spec.get("local_model") is not None and (not local or spec["local_model"] not in ("auto","4b","9b")):
            raise ValueError("Select the 4B or 9B local editor")
        if type(local) is not bool or local and (policy.mode != "STORY" or spec.get("provider_model")):
            raise ValueError("Local story review requires Story mode and no Codex model")
        if policy.mode == "STORY" and not local and not spec.get("provider_model"):
            raise ValueError("Choose a local Director or enter a Codex model for Story mode")
        if spec.get("provider_model") and (spec.get("provider_confirmed") is not True or
                not isinstance(spec["provider_model"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", spec["provider_model"])):
            raise ValueError("Confirm sending bounded source evidence to the named Director model")
        if not trusted_local and spec.get("asr_model") not in {None, "tiny", "base", "small", "medium"}:
            raise ValueError("Choose an installed Whisper model name")
        if spec.get("asr_device", "cpu") not in {"cpu", "cuda"}:
            raise ValueError("Choose CPU or CUDA for Whisper")
        timeout = spec.get("timeout", 43200 if policy.batch else 3600)
        if type(timeout) is not int or not 10 <= timeout <= 43200:
            raise ValueError("Job timeout must be between 10 and 43200 seconds")
        kind = spec.get("kind", "recording")
        if kind not in {"recording", "live", "monitor"}:
            raise ValueError("Select a recording or an authorized live feed")
        if kind in {"live", "monitor"} and (type(spec.get("live_seconds", 300)) is not int or
                                not 1 <= spec.get("live_seconds", 300) <= 3600):
            raise ValueError("Live session time must be between 1 and 3600 seconds")
        source = spec.get("source")
        secrets = {k: spec[k] for k in ("media_url", "feed_url") if spec.get(k)}
        if any(not isinstance(v, str) or not v.startswith("https://") or len(v) > 8192 for v in secrets.values()):
            raise ValueError("Supply HTTPS creator media")
        canonical = None
        descriptor = None
        if source:
            if not isinstance(source, str) or not source.startswith(("http://", "https://")):
                raise ValueError("Use a Twitch/YouTube URL or attach a local recording")
            descriptor = resolve(source, kind="creator_live_feed" if kind == "live" else "source")
            canonical = descriptor.canonical_url
            if descriptor.platform == "creator":
                secrets["source"] = source
        if kind == "monitor" and (not descriptor or descriptor.platform not in {"youtube", "twitch"} or secrets
                                  or spec.get("upload") or spec.get("local_file") or spec.get("local_spool")):
            raise ValueError("Monitoring requires a public YouTube video or Twitch channel URL without attached media")
        if kind != "recording" and policy.batch:
            raise ValueError("Batch edits require a completed recording")
        if spec.get("youtube_download") and (
                spec["youtube_download"] is not True or kind != "recording" or not descriptor
                or descriptor.platform != "youtube" or spec.get("upload") or spec.get("local_file")
                or secrets or spec.get("twitch_download")):
            raise ValueError("Choose one completed YouTube video without other media")
        if (kind == "recording" and not spec.get("youtube_download") and descriptor and descriptor.platform in {"youtube", "twitch"} and
                not (spec.get("upload") or spec.get("local_file") or secrets.get("media_url") or spec.get("twitch_download"))):
            raise BridgeError("media_unavailable",
                "Attach the creator's original recording or an authorized HTTPS file. The platform share URL supplies metadata and playback.")
        if kind == "live" and not (secrets.get("feed_url") or secrets.get("source") or spec.get("local_spool")):
            raise BridgeError("media_unavailable",
                "This platform URL supports monitoring and playback. Attach a creator-authorized HLS media playlist to capture clips.")
        if not (source or spec.get("upload") or spec.get("local_file") or spec.get("local_spool") or secrets):
            raise ValueError("Supply a source or a recording")
        if spec.get("twitch_download") and (spec.get("upload") or spec.get("local_file") or secrets):
            raise ValueError("Choose one media acquisition method")
        section = spec.get("section_minutes",0)
        context = spec.get("context_minutes",0)
        if type(section) is not int or section not in (0,10,15,20,30,60) or type(context) is not int or not 0 <= context <= 10 or type(spec.get("keep_sections",False)) is not bool:
            raise ValueError("Invalid section or context length")
        if section and (not spec.get("youtube_download") or not policy.batch or context*2>section
                        or spec.get("transcript_upload") or spec.get("local_transcript") or not policy.clips):
            raise ValueError("Rolling mode needs YouTube, a positive Story or Exact target, automatic or no speech, and context up to half a section")
        if spec.get("campaign") is not None:
            from .campaign import check
            check(spec["campaign"],policy,canonical)
            from dataclasses import replace
            from ..cast import ENTRY
            roster = spec["campaign"]["campaign"].get("creators",[])
            policy = replace(policy,cast_directory=tuple(x for x in roster if ENTRY.fullmatch(x)))
        if spec.get("priority","normal") not in ("normal","high","background"):
            raise ValueError("Invalid priority")
        config = {**{k: v for k, v in spec.items() if k not in {"source", "media_url", "feed_url"}},
                  "source": canonical, "requirements": {k: getattr(policy, k) for k in policy.__dataclass_fields__},
                  "timeout": timeout, "kind": kind, "needs_secret_url": bool(secrets)}
        return config, secrets

    def revise(self, parent, clip_index, *, start_ms, end_ms, facecam_roi=None, gameplay_roi=None,
               protected_hud_roi=None, layout=None, streamer_anchor=None, context_request="", confirm_review=False,
               captions=None, caption_style=None, caption_position=None, accent=None, accent_ms=None,
               onscreen_title=None,closing_cta=None,caption_edits=None,revision=...,reset_caption_edits=False):
        if type(start_ms) is not int or type(end_ms) is not int:
            raise ValueError("Boundary adjustments use integer milliseconds")
        clip = self.store.clip(parent, clip_index, revision=revision)
        edit_path = safe_path(self.store.root, clip["edit_spec"])
        plan = read(edit_path)
        if clip.get("source_released"):
            raise ValueError("Rolling media was released. Run with Keep sections for later revisions.")
        shift = 0
        if self.store.status(parent)["kind"] == "live" or clip.get("window_start_ms") or self.store.clip(parent, clip_index, latest=False).get("window_start_ms"):
            original = self.store.clip(parent, clip_index, latest=False)
            shift = original.get("window_start_ms", 0)
            start_ms, end_ms = start_ms - shift, end_ms - shift
        requirements = ClipControl.parse(plan["requirements"]) if plan.get("requirements") else None
        edited = plan.get("caption_timing") == "editor_supplied" or plan.get("retained_caption_sha256")
        if type(reset_caption_edits) is not bool or (reset_caption_edits and
                (not edited or not plan.get("transcript_path") or revision is ... or caption_edits is not None)):
            raise ValueError("Reset corrected captions separately using the original transcript.")
        if edited and not reset_caption_edits and (context_request or
                (start_ms, end_ms) != (plan["source_start_ms"], plan["source_end_ms"])):
            raise ValueError("Keep the same cut to preserve corrections, or select Reset corrected captions before trimming.")
        if caption_edits is not None:
            if revision is ... or captions is False or context_request or (
                    start_ms, end_ms) != (plan["source_start_ms"], plan["source_end_ms"]):
                raise ValueError("Correct captions on the reviewed clip with captions enabled and unchanged times.")
            corrected_srt(self.store.root, clip, caption_edits)
        from ..finishing import STYLES, TONES
        if captions is not None and (type(captions) is not bool or not requirements):
            raise ValueError("Use the caption switch on a Studio recording")
        if captions is True and not plan.get("transcript_path") and not plan.get("captions_path") and not edited:
            raise ValueError("This clip has no transcript. Enable speech analysis or attach a transcript when creating the job.")
        if (caption_style is not None and caption_style not in STYLES or
                caption_position not in (None,"upper","middle","lower") or accent not in (None,"off",*TONES)):
            raise ValueError("Unknown edit style")
        if accent in TONES and (type(accent_ms) is not int or not 0<=accent_ms<end_ms-start_ms-100):
            raise ValueError("Choose a sound time within the clip, at least 100 ms before its end")
        if onscreen_title is not None:
            from ..editorial import validate_title
            if not isinstance(onscreen_title,str):
                raise ValueError("Supply a text title")
            onscreen_title = validate_title(onscreen_title) if onscreen_title else ""
        if closing_cta is not None:
            if not requirements:
                raise ValueError("Use a Studio recording to add a CTA")
            ClipControl(closing_cta=closing_cta)
        parent_cfg = read(self.store.folder(parent)/"request.json")
        if parent_cfg.get("campaign"):
            for rule in parent_cfg["campaign"]["rules"]:
                if rule["severity"]!="hard" or rule["state"]=="not_applicable":
                    continue
                if rule["operator"]=="eq" and rule["value"] is True and not rule.get("when") and not rule.get("scope"):
                    if rule["target"]=="text.onscreen_title" and onscreen_title=="":
                        raise ValueError("This campaign requires an opening title")
                    if rule["target"]=="text.onscreen_cta" and closing_cta is not None and not closing_cta.strip():
                        raise ValueError("This campaign requires an on-screen CTA")
                if (rule["target"]=="captions.required" and rule["operator"]=="eq" and captions is not None
                        and captions != rule["value"] and not rule.get("when") and not rule.get("scope")):
                    raise ValueError("This campaign requires a different subtitle setting")
                if rule["target"]=="audio.effects" and rule["operator"]=="forbidden" and accent in TONES:
                    raise ValueError("Campaign forbids added effects")
                if rule["target"]=="video.layout" and rule["operator"]=="eq" and layout and layout!=rule["value"]:
                    raise ValueError("Campaign requires the original layout")
        if not isinstance(context_request, str) or len(context_request) > 1000:
            raise ValueError("Describe the requested context in at most 1000 characters")
        if context_request.strip():
            if not requirements or requirements.mode != "STORY" or confirm_review is not True:
                raise ValueError("Confirm another model review on a Story clip")
            original = self.store.clip(parent, clip_index, latest=False)["candidate"]
            if original["ranking_method"] != "batch_story":
                raise ValueError("This clip has no original story evidence")
            if (start_ms, end_ms) != (plan["source_start_ms"], plan["source_end_ms"]):
                raise ValueError("Use either a context request or manual boundary changes")
        if requirements:
            requirements.check_span(start_ms, end_ms, plan["source_duration_ms"])
            if requirements.batch and not requirements.allow_overlap:
                for sibling in self.store.clips(parent)["clips"]:
                    if sibling["index"] != clip_index and start_ms+shift < sibling["end_ms"] and end_ms+shift > sibling["start_ms"]:
                        raise ValueError(f"That trim overlaps clip {sibling['index']}. Shorten one of the clips first.")
        elif not 0 <= start_ms < end_ms <= plan["source_duration_ms"]:
            raise ValueError("Boundaries are outside the source")
        if any((facecam_roi, gameplay_roi, protected_hud_roi, layout)):
            ClipControl(layout=layout or "shorts", facecam_roi=facecam_roi, gameplay_roi=gameplay_roi,
                        protected_hud_roi=protected_hud_roi)
        if streamer_anchor is not None:
            anchor = StreamerAnchor.parse(streamer_anchor)
            if (anchor.source_id not in {None, plan["source_id"]} or not start_ms <= anchor.at_ms < end_ms
                    or layout not in {None, "shorts"} or facecam_roi or gameplay_roi):
                raise ValueError("Mark one streamer face inside the revised automatic Shorts interval")
        return self._enqueue({"kind": "revision", "parent": parent, "clip_index": clip_index,
                              **({"revision":revision} if revision is not ... else {}),
                              "caption_edits":caption_edits,
                              "reset_caption_edits":reset_caption_edits,
                              "context_request": context_request.strip(),
                              "onscreen_title":onscreen_title, "closing_cta":closing_cta,
                              "captions":captions,"caption_style":caption_style,"caption_position":caption_position,
                              "accent":accent,"accent_ms":accent_ms,
                              "edit_path": str(edit_path), "start_ms": start_ms, "end_ms": end_ms,
                              "facecam_roi": facecam_roi, "gameplay_roi": gameplay_roi, "protected_hud_roi": protected_hud_roi, "layout": layout,
                              "streamer_anchor": streamer_anchor, "timeout": 900}, {})

    def _enqueue(self, config, secrets, retry_of=None):
        with self.lock:
            if len(self.waiting) >= 500:
                raise ValueError("The local job queue is full")
            job = uuid4().hex
            path = self.store.folder(job)
            path.mkdir(parents=True)
            write_json(path / "request.json", config)
            label = config.get("source") or config.get("recording_name") or ("Authorized live feed" if config["kind"] == "live" else "Local recording")
            if config["kind"] == "revision":
                label = f"Revision of clip {config['clip_index']}"
            state = self.store.update(job, status="queued", stage="queued", label=label, kind=config["kind"],
                    retry_of=retry_of, parent=config.get("parent"), clip_index=config.get("clip_index"))
            self.secrets[job] = secrets
            order = {"high":0,"normal":1,"background":2}
            priority = order[config.get("priority","normal")]
            index = next((i for i,other in enumerate(self.waiting)
                          if self.priorities[other] > priority),
                         len(self.waiting))
            self.priorities[job] = priority
            self.waiting.insert(index,job)
            if not self.thread or not self.thread.is_alive():
                self.thread = Thread(target=self._drain, daemon=True)
                self.thread.start()
            return self.store.public(state)

    def retry(self, job):
        if self.store.status(job)["status"] not in TERMINAL:
            raise ValueError("Wait for the existing job to finish or cancel it before retrying")
        config = read(self.store.folder(job) / "request.json")
        secrets = self.secrets.get(job, {})
        if config.get("needs_secret_url") and not secrets:
            raise ValueError("Re-enter the creator media URL after a Studio restart")
        return self._enqueue(config, secrets, retry_of=job)

    def cancel(self, job):
        state = self.store.status(job)
        if state["status"] in TERMINAL:
            return self.store.public(state)
        (self.store.folder(job) / "stop").touch()
        if state["status"] == "queued":
            with self.lock:
                if job in self.waiting:
                    self.waiting.remove(job)
                    self.priorities.pop(job, None)
                    self.secrets.pop(job,None)
            return self.store.public(self.store.update(job, status="cancelled", stage="cancelled"))
        return self.store.public(state) | {"cancel_requested": True}

    def _drain(self):
        # At most two source workers. Download and inference each have a separate OS lock.
        while True:
            with self.lock:
                if self.closed or not (self.waiting or self.running):
                    self.thread = None
                    return
                if self.waiting and len(self.running)<2:
                    job = self.waiting[0]
                    cfg = read(self.store.folder(job)/"request.json")
                    if not self.running or cfg.get("youtube_download"):
                        self.waiting.popleft()
                        self.priorities.pop(job, None)
                        self.running.add(job)
                        Thread(target=self._run_job,args=(job,),daemon=True).start()
            sleep(.15)

    def _run_job(self,job):
        try:
            if (self.store.folder(job)/"stop").exists():
                self.store.update(job,status="cancelled",stage="cancelled")
            else:
                self._supervise(job)
        except (OSError, RuntimeError, ValueError):
            self.store.update(job,status="failed",stage="failed",error="Could not start the local processing worker.")
        finally:
            with self.lock:
                self.running.discard(job)

    def shutdown(self):
        with self.lock:
            self.closed = True
            children = list(self.active.values())
        for child in children:
            self.stop_tree(child)

    def _supervise(self, job):
        folder = self.store.folder(job)
        config = read(folder / "request.json")
        command = [sys.executable, "-m", "chomp.studio.worker", str(self.store.root), job]
        platform_options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                            if os.name == "nt" else {"start_new_session": True})
        self.store.update(job, status="running", stage="starting")
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              **platform_options) as child:
            with self.lock:
                if self.closed:
                    self.stop_tree(child)
                    return
                self.active[job] = child
            try:
                try:
                    child.stdin.write(json.dumps(self.secrets.get(job, {})).encode("utf-8"))
                    child.stdin.close()
                except OSError:
                    pass
                deadline = monotonic() + config["timeout"]
                while child.poll() is None:
                    cancelled = (folder / "stop").exists()
                    if cancelled or monotonic() >= deadline:
                        self.stop_tree(child)
                        self.store.update(job, status="cancelled" if cancelled else "failed",
                                          stage="cancelled" if cancelled else "failed",
                                          **({} if cancelled else {"error": "Job exceeded the processing time limit."}))
                        return
                    sleep(.15)
                if self.store.status(job)["status"] not in TERMINAL:
                    self.store.update(job, status="failed", stage="failed", error="The local worker exited before saving a result.")
            finally:
                with self.lock:
                    self.active.pop(job,None)

    @staticmethod
    def stop_tree(child):
        if child.poll() is not None:
            return
        if os.name == "nt":
            with suppress(OSError, subprocess.TimeoutExpired):
                subprocess.run(["taskkill.exe", "/PID", str(child.pid), "/T", "/F"], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)

    def wait(self, job):
        while True:
            state = self.store.status(job)
            if state["status"] in TERMINAL:
                return self.store.public(state)
            sleep(.25)
