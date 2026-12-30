"""Per-render evidence for Studio and campaign bundles. Never authorizes publication."""
from collections import Counter
from hashlib import sha256
import os
import re
import subprocess

from ..artifacts import artifact_key, artifact_lock, digest_file, write_json
from ..cast import read_labels
from ..batch import dialogue_risk


def normalized(value):
    return re.sub(r"[\W_]", "", (value or "").casefold())


def receipt(folder, digest, row):
    return folder / ("ocr-" + artifact_key(["overlays-v2", digest, row.get("onscreen_title"),
                                             row.get("closing_cta")]) + ".json")


def overlay_times(duration, *, closing=False):
    """Sample the steady portion of the ASS interval, avoiding its fades."""
    end = (duration // 10) * 10
    if not closing:
        end = min(1750, end)
    start = max(0, end - 2800) if closing else 0
    start += 80
    end -= 120
    if end - start < 150:
        return []
    return [start + (end - start) * n // 4 for n in (1, 2, 3)]


def overlay_result(text, times, observed):
    """Each match must come from one frame; unobserved frames remain failures."""
    phrase = normalized(text)
    samples = [{"at_ms": at, "matched": bool(phrase and phrase in normalized(observed.get(at, "")))}
               for at in times]
    count = sum(sample["matched"] for sample in samples)
    matched = bool(samples and count == len(samples))
    return {"at_ms": times[0] if times else None, "matched": matched,
            "matched_count": count, "sample_count": len(samples), "samples": samples,
            "outcome": "fully_sampled" if matched else "partial" if count else "missing"}


def inspect_clip(store, job, index):
    from .jobs import read, safe_path
    row = store.clip(job,index)
    if not row.get("preview"):
        raise ValueError("Render a video before checking it.")
    video = safe_path(store.root,row["preview"])
    digest = digest_file(video)
    if digest != row["artifact_sha256"]["preview"]:
        raise ValueError("The export changed after rendering. Render it again.")
    path = receipt(store.folder(job),digest,row)
    with artifact_lock(path.with_suffix(".lock"),timeout=60):
        if path.is_file():
            return read(path)
        duration = row.get("media_duration_ms") or 0
        wanted = {"title": (row.get("onscreen_title"),overlay_times(duration)),
                  "cta": (row.get("closing_cta"),overlay_times(duration,closing=True))}
        times = sorted({at for text,points in wanted.values() if text for at in points})
        if not times or os.name!="nt":
            return {"state":"unavailable"}
        try:
            observed = read_labels(video,times,full_frame=True)
        except (OSError,subprocess.SubprocessError):
            return {"state":"unavailable"}
        result = {"state":"sampled","sha256":digest}
        for label,(text,points) in wanted.items():
            if text:
                result[label] = overlay_result(text, points, observed)
        if digest_file(video) != digest:
            raise ValueError("The video changed during inspection.")
        write_json(path,result)
        return result


def caption_review(root, row):
    """Find the hardest cue to read in the verified clip-local SRT."""
    from ..captions import _width, _TARGET_CPS, _MIN_USABLE_MS
    from .jobs import safe_path
    if not row.get("captions_srt"):
        return None

    def clock(value):
        h,m,s,ms = map(int,re.split(r"[:,]",value))
        return ((h*60+m)*60+s)*1000+ms

    try:
        path = safe_path(root,row["captions_srt"])
        if path.stat().st_size > 2_000_000:
            return None
        data = path.read_bytes()
        if sha256(data).hexdigest() != row.get("artifact_sha256",{}).get("captions_srt"):
            return None
        cues = []
        timeline = []
        for group in re.split(r"\r?\n\s*\r?\n",data.decode("utf-8-sig").strip()):
            _, window, *lines = group.splitlines()
            a,b = map(clock,window.split(" --> "))
            if not 0 <= a < b or not lines:
                return None
            cps = _width(" ".join(lines))*1000/(b-a)
            cues.append((max(cps/_TARGET_CPS,_MIN_USABLE_MS/(b-a)),a,b-a,cps))
            timeline.append({"at_ms":a,"until_ms":b,"text":" ".join(lines),
                             "flagged":cues[-1][0]>1,"cps":round(cps,1)})
        _,at,duration,speed = max(cues)
        return {"lines":timeline,"count":len(cues),"flagged":sum(c[0]>1 for c in cues),
                "at_ms":at,"duration_ms":duration,"characters_per_second":round(speed,1)}
    except (OSError,ValueError):
        return None


def annotate(rows, profile, settings):
    """Compare the latest renders in original batch order, before UI sorting."""
    rules = {}
    for rule in (profile or {}).get("rules",[]):
        if (rule["state"] in ("proposed","confirmed") and rule["operator"]=="eq"
                and not rule.get("scope") and not rule.get("when")):
            rules[rule["target"]] = rule["value"]
    titles = Counter(normalized(r.get("onscreen_title")) for r in rows)
    previous = None
    spans = sorted((r["start_ms"],r["end_ms"],r["index"]) for r in rows)
    overlaps = set()
    furthest = None
    for start,end,i in spans:
        if furthest and start < furthest[0]:
            overlaps.update((i,furthest[1]))
        if not furthest or end > furthest[0]:
            furthest = (end,i)
    for r in rows:
        checks = {}
        notes = []
        width,height = r.get("width"),r.get("height")
        aspect = rules.get("video.aspect_ratio",settings.get("aspect"))
        if not r["has_video"]:
            checks["frame"] = "missing"
        elif aspect in ("9:16","16:9","1:1") and width and height:
            w,h = map(int,aspect.split(":"))
            checks["frame"] = "match" if width*h==height*w else "mismatch"
        else:
            checks["frame"] = "review"
        for key,field,target,setting in (("title","onscreen_title","text.onscreen_title","onscreen_title"),
                                         ("cta","closing_cta","text.onscreen_cta","closing_cta")):
            actual = r.get(field)
            required = rules.get(target, bool(settings.get(setting)) or None)
            sample = (r.get("overlay_check") or {}).get(key)
            if required is False and actual:
                checks[key] = "forbidden"
            elif not actual:
                checks[key] = "missing" if required else "off"
            elif sample:
                checks[key] = "seen" if sample["matched"] else "check text"
            else:
                checks[key] = "rendered"
        if profile and r.get("onscreen_title") and titles[normalized(r["onscreen_title"])]>1:
            notes.append("Repeated title")
        if profile and previous and previous==normalized(r.get("closing_cta")):
            notes.append("Repeated closing line")
        previous = normalized(r.get("closing_cta"))
        if rules.get("text.creator_first"):
            name = (r.get("cast_card") or {}).get("name")
            checks["creator"] = ("matched" if name and re.match(re.escape(name)+r"(?!\w)",
                                 r.get("onscreen_title") or "", re.I) else "verify name")
        caption_rule = rules.get("captions.required")
        if caption_rule is not None and bool(r["captions"]) != caption_rule:
            checks["captions"] = "missing" if caption_rule else "forbidden"
        elif r["captions"]:
            checks["captions"] = "check timing" if any("reading-speed" in x for x in r["warnings"]) else "on"
        else:
            checks["captions"] = "off"
        checks["audio"] = ("quiet" if r.get("audio_warning") else
                           "measured" if r.get("audio_mean_dbfs") is not None else "review")
        text = r.get("description") or ""
        if profile and r.get("dialogue_only"):
            risk = dialogue_risk(text,settings.get("instructions"))
            if risk:
                notes.append(risk)
            if any("Low-confidence" in w for w in r["warnings"]) and any(
                    len(run.split()) >= 30 for run in re.split(r"[.!?,]",text)):
                notes.append("Listen for missed speaker breaks")
        if r["index"] in overlaps and not settings.get("allow_overlap"):
            notes.append("Overlaps another cut")
        if r.get("visual_disposition")=="NEEDS_FRAMING":
            notes.append("Needs reframing")
        if profile:
            from .campaign import campaign_readiness
            readiness = campaign_readiness(profile,r)
            r["campaign_readiness"] = readiness
            for blocker in readiness["blocking_reasons"]:
                notes.append("Campaign blocked: " + blocker["message"])
                if blocker["code"]=="creator_unverified" and "creator" in checks:
                    checks["creator"] = "verify name"
            resolution = r.get("title_resolution") or {}
            if resolution.get("requested") and not resolution.get("resolved"):
                reasons = resolution.get("rejections") or {}
                detail = ", ".join(code.replace("_"," ") for code in reasons)
                notes.append("Title abstained: " + (detail or resolution.get("reason","no safe title").replace("_"," ")))
        r["video_review"] = {"checks":checks,"notes":notes}
        timing = r.pop("_caption_review", None)
        if timing and r["captions"]:
            r["caption_lines"] = timing.pop("lines")
            r["video_review"]["timing"] = timing
            if timing["flagged"] and checks["captions"] == "on":
                checks["captions"] = "check timing"
