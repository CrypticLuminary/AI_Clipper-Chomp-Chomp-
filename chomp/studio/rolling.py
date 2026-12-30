"""One downloaded section ahead, one active inference, source-clock selection."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import ceil
from time import monotonic
from shutil import disk_usage
from tempfile import TemporaryDirectory
from pathlib import Path

from ..media import exec_checked

from ..artifacts import write_json, artifact_lock
from ..batch import Cut, schedule
from ..pipeline import process
from ..streambridge import youtube
from ..streambridge.acquire import Limits, verify_local
from ..streambridge.source import resolve, BridgeError


def windows(start, end, length, context):
    if not (0 <= start < end and 0 <= context <= length//2 and length>0):
        raise ValueError("Invalid section plan")
    while start < end:
        stop = min(end,start+length)
        yield start,stop
        if stop==end:
            break
        start = stop-context


def pieces(sections, i):
    """Identical overlap keys are shared by adjacent windows, including a short final window."""
    a,b = sections[i]
    edges = {a,b}
    if i:
        edges.add(sections[i-1][1])
    if i+1<len(sections):
        edges.add(sections[i+1][0])
    cuts = sorted(edges)
    return list(zip(cuts,cuts[1:]))


def join(parts, dest, reserve):
    """Copy video and resynchronize audio. Independently encoded AAC has overlapping priming packets."""
    if len(parts)==1:
        parts[0][0].replace(dest)
        return
    if disk_usage(dest.parent).free < reserve+sum(path.stat().st_size for path,_ in parts):
        raise ValueError("Insufficient space to assemble this section. Use smaller sections or a lower resolution.")
    listing = parts[0][0].parent/"parts.ffconcat"
    listing.write_text("ffconcat version 1.0\n"+"".join(
        f"file {path.name}\nduration {ms/1000:.3f}\n" for path,ms in parts),encoding="ascii")
    exec_checked(["ffmpeg","-nostdin","-v","error","-xerror","-f","concat","-safe","1",
                  "-protocol_whitelist","file","-i",str(listing),"-map","0:v:0","-map","0:a",
                  "-c:v","copy","-af","aresample=async=1:first_pts=0","-c:a","aac","-b:a","192k",
                  "-n",str(dest)],timeout=600)


def source_row(row, offset, release):
    candidate = dict(row["candidate"])
    for k in ("start_ms","end_ms"):
        candidate[k] += offset
    boundary = dict(row.get("boundary",{}))
    for k in ("start_ms","end_ms"):
        if k in boundary:
            boundary[k] += offset
    boundary["citations"] = [[key,a+offset,b+offset] for key,a,b in boundary.get("citations",[])]
    return {**row,"candidate":candidate,"window_start_ms":offset,"source_released":release,"boundary":boundary}


def _is_framing_diagnostic(row):
    return row.get("visual_disposition") == "NEEDS_FRAMING"


def select(rows, req):
    options = {}
    for row in rows:
        # A framing diagnostic is evidence, not a draft that can fill a slot.
        if _is_framing_diagnostic(row):
            continue
        c = row["candidate"]
        # Keep the candidate anchor in section coordinates for the re-edit API.
        at = c["anchor_ms"]+row["window_start_ms"]
        span = c["start_ms"],c["end_ms"]
        if span not in options or options[span][0].value < c["score"]:
            options[span] = (Cut(*span,at,c["score"],"window",""),row)
    chosen = schedule([v[0] for v in options.values()],req.clips,req.allow_overlap)
    return [options[c.start,c.end][1] for c in sorted(chosen,key=lambda c:c.start)]


def run(store,jid,cfg,req,evolution,provider,tick):
    folder = store.folder(jid)
    source = resolve(cfg["source"])
    limits = Limits(min_free_bytes=768*1024**2)
    quality = cfg.get("youtube_quality","1080")
    tick("resolving_source")
    duration = youtube.duration(source,limits,quality)
    left,right = req.source_range(duration)
    sections = list(windows(left,right,round(cfg["section_minutes"]*60000),round(cfg["context_minutes"]*60000)))
    keep = cfg.get("keep_sections",False)
    rows, reports, warnings = [],[],[]
    count = 0
    used_calls = 0
    switches = []
    scenes_seen = scenes_total = 0
    model = cfg.get('local_model')
    remaining = req.reasoning_seconds
    path = folder/"rolling-review.json"

    def checkpoint(partial):
        selected = select(rows,req)
        diagnostics = [row for row in rows if _is_framing_diagnostic(row)]
        result = dict(job_id=jid,duration_ms=duration,clips=selected,sections=reports,
                      framing_diagnostics=diagnostics,candidate_count=count,
                      requirements=req.public(),warnings=warnings,
                      analysis_status="partial" if partial else "complete",analysis_warnings=warnings,
                      count_result={**req.export_summary(len(selected)),"framing_diagnostics":len(diagnostics),
                                    "model_calls":used_calls,"switches":switches,"editor_model":model,
                                    "scenes_seen":scenes_seen,"scenes_total":scenes_total})
        write_json(path,result)
        store.update(jid,produced=len(selected))
        return result

    def fetch(i):
        def cancel():
            if (folder/"stop").exists():
                raise InterruptedError()
        dest = folder/f"section-{i:04d}.mkv"
        a,b = sections[i]
        parts = []
        signature = None
        with artifact_lock(store.root/".download.lock",timeout=43200):
            for start,end in pieces(sections,i):
                cancel()
                part = Path(scratch)/f"part-{start}-{end}.mkv"
                if not part.exists():
                    youtube.download(source,part,limits,None,lambda *_:None,cancel,quality,section=(start,end))
                info = verify_local(part,remote=True)
                if abs(info["duration_ms"]-(end-start))>250:
                    raise ValueError("Unexpected source range length. No clips were made from this section.")
                streams = [tuple(s.get(k) for k in ("codec_type","codec_name","width","height",
                           "sample_rate","channels","time_base")) for s in info["streams"]]
                if signature is not None and streams!=signature:
                    raise ValueError("Stream format changed at a section boundary. Try a fixed lower resolution.")
                signature = streams
                parts.append((part,end-start))
        join(parts,dest,limits.min_free_bytes)
        for part,_ in parts:
            if i+1==len(sections) or part!=parts[-1][0] or sections[i+1][0]==b:
                part.unlink(missing_ok=True)
        meta = verify_local(dest,remote=True)
        if abs(meta["duration_ms"]-(b-a))>250:
            raise ValueError("Section duration mismatch. Stopped to protect the source timeline.")
        height = next(s.get("height") for s in meta["streams"] if s["codec_type"]=="video")
        return dest,min(b-a,meta["duration_ms"]),height

    incomplete = False
    try:
        with TemporaryDirectory(dir=folder,prefix="carry-") as scratch, ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(fetch,0)
            for i,(a,b) in enumerate(sections):
                tick("acquiring_media",section=i+1,sections=len(sections))
                media,duration_ms,height = future.result()
                if i+1<len(sections):
                    future = pool.submit(fetch,i+1)
                if duration_ms < req.bounds[0]:
                    warnings.append("Final section is shorter than the minimum clip length.")
                    incomplete = True
                    break
                if provider and (remaining<10 or req.calls-used_calls<2):
                    warnings.append("Model budget reached before every section could be reviewed.")
                    incomplete = True
                    break
                slots = len(sections)-i
                # Carry a shortfall forward. Retain a small reserve for cross-window overlap.
                wanted = min(req.clips, max(1,ceil((req.clips-len(select(rows,req)))/slots))+1)
                control = replace(req,source_start_ms=0,source_end_ms=duration_ms,clips=wanted,
                                  reasoning_calls=max(2,ceil((req.calls-used_calls)/slots)),
                                  reasoning_seconds=max(10,int(remaining)))
                evo = replace(evolution,reasoning_calls=control.calls,reasoning_seconds=control.reasoning_seconds)
                def progress(stage,**info):
                    tick(stage,section=i+1,sections=len(sections),**info)
                tick("waiting_for_editor",section=i+1,sections=len(sections))
                from ..local_runtime import editor
                from .worker import models
                with artifact_lock(store.root/".engine.lock",timeout=43200), editor({**cfg,"local_model":model},folder,tick) as active:
                    if cfg.get("local_model"):
                        _,provider = models(active,control)
                    started = monotonic()
                    result = process(media,folder/"runs",rights_ref=cfg["rights_ref"],render=True,
                        transcribe=cfg.get("transcribe",True),asr_model=cfg.get("asr_model") or "small",
                        asr_device=cfg.get("asr_device","cpu"),requirements=control,evolution=evo,
                        evolution_provider=provider,progress=progress)
                    if provider:
                        remaining -= monotonic()-started
                counts = result.get("count_result",{})
                used_calls += counts.get("model_calls",0)
                scenes_seen += counts.get("scenes_seen",0)
                scenes_total += counts.get("scenes_total",0)
                if model=="auto" and counts.get("editor_model")=="9b":
                    model = "9b"
                    switches.extend(counts.get("switches",[]))
                count += result["candidate_count"]
                incomplete |= result.get("analysis_status")=="partial"
                reports.append(dict(start_ms=a,end_ms=a+duration_ms,height=height,run_id=result["job_id"]))
                for row in result["clips"]:
                    if row.get("preview"):
                        rows.append(source_row(row,a,not keep))
                checkpoint(True)
                if not keep:
                    media.unlink(missing_ok=True)
    except InterruptedError:
        raise
    except (BridgeError,OSError,RuntimeError,ValueError) as exc:
        if not reports:
            raise
        incomplete = True
        warnings.append("Section processing interrupted. " + str(exc)[:300])
    finally:
        if not keep:
            for i in range(len(sections)):
                (folder/f"section-{i:04d}.mkv").unlink(missing_ok=True)
    return checkpoint(incomplete),path

