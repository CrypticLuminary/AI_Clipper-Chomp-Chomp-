"""Versioned campaign drafts. No profile is proof of a compliant post."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

from ..artifacts import artifact_key,digest_file
from ..streambridge.source import resolve

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FIELDS = {
    "creator_first": ("text.creator_first","eq"),
    "title": ("text.onscreen_title","eq"), "cta": ("text.onscreen_cta","eq"),
    "position": ("captions.position","eq"), "audio": ("audio.profile","eq"),
    "duration": ("video.duration_ms", "between"), "aspect": ("video.aspect_ratio", "eq"),
    "resolution": ("video.resolution", "gte"), "captions": ("captions.required", "eq"),
    "layout": ("video.layout", "eq"), "hashtags": ("post.hashtags", "contains_all"),
    "mentions": ("post.mentions", "contains_all"), "post_caption": ("post.required_caption", "eq"), "ai": ("ai.auto_editing", "forbidden"),
    "effects": ("audio.effects", "forbidden"), "count": ("delivery.clip_count", "eq"),
}


def draft(result, url=None):
    data = json.loads((ASSETS/"campaign_profile.template.json").read_text(encoding="utf-8-sig"))
    now = datetime.now(timezone.utc).isoformat()
    digest = sha256(result["brief"].encode()).hexdigest()
    if url:
        u = urlsplit(url)
        url = urlunsplit((u.scheme,u.netloc,u.path,"",""))
    data.update(profile_id="brief-"+digest[:16], rules=[])
    data["campaign"].update(canonical_url=url, retrieved_at=now,provider=urlsplit(url).hostname if url else None)
    data["campaign"]["creators"] = result.get("creators",[])
    data["unresolved_questions"].extend(result.get("review",[]))
    data["unresolved_questions"].extend("Resolve conflicting " + k for k in result["conflicts"])
    details = {v["field"]:v for v in result["settings"]}
    if "sources" in details:
        entry = details["sources"]
        for source_url in entry["value"]:
            desc = resolve(source_url)
            evidence = [dict(url=url,locator=part.get("locator"),excerpt=part["evidence"],retrieved_at=now,
                             authority="discovery_only" if url else "user_supplied",sha256=part.get("sha256",digest))
                        for part in entry["source_options"] if part["value"] == source_url]
            data["sources"].append(dict(platform=desc.platform,media_id=desc.source_id,url=desc.canonical_url,
                channel_id=None,event_date=None,timezone=None,rights_state="unknown",intervals=[],evidence=evidence))
    if "source" in details:
        desc = resolve(details["source"]["value"])
        intervals = []
        if "range" in details:
            start,end = details["range"]["value"]
            intervals.append(dict(start_ms=start,end_ms=end,boundary_state="unknown"))
        evidence = [dict(url=url,locator=details[k].get("locator"),excerpt=details[k]["evidence"],retrieved_at=now,
                         authority="discovery_only" if url else "user_supplied",sha256=details[k].get("sha256",digest))
                    for k in ("source","range") if k in details]
        data["sources"] = [dict(platform=desc.platform,media_id=desc.source_id,url=desc.canonical_url,
            channel_id=None,event_date=None,timezone=None,rights_state="unknown",intervals=intervals,evidence=evidence)]
    for i, item in enumerate(result["settings"]):
        field, value = item["field"], item["value"]
        if field in {"source","sources","range"}:
            continue
        target, op = FIELDS[field]
        if field == "duration":
            value = [t*1000 for t in value]
        evidence_items = item.get("evidence_items", [item])
        data["rules"].append(dict(id=f"rule-{i+1}",target=target,operator=op,value=value,
            severity="hard",stages=["publish"] if field in {"hashtags","mentions","post_caption"} else ["import","qa"],
            verification="human" if field=="post_caption" else "mixed",scope={},state="proposed",evidence=[dict(url=url,locator=part.get("locator"),
                excerpt=part["evidence"],retrieved_at=now,authority="discovery_only" if url else "user_supplied",
                sha256=part.get("sha256", digest)) for part in evidence_items]))
    return data


def validate(profile):
    try:
        import jsonschema
    except ImportError as exc:
        raise ValueError("Install jsonschema for campaign import") from exc
    schema = json.loads((ASSETS/"campaign_profile.schema.json").read_text(encoding="utf-8-sig"))
    errors = jsonschema.Draft202012Validator(schema).iter_errors(profile)
    first = next(errors,None)
    if first:
        raise ValueError(f"Invalid campaign profile at {first.json_path} ({first.validator})")
    ids = [r["id"] for r in profile["rules"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign rule IDs must be unique")
    return profile


def check(profile, policy, source):
    validate(profile)
    if any(q.startswith("Resolve conflicting ") for q in profile.get("unresolved_questions",[]) if isinstance(q,str)):
        raise ValueError("Resolve conflicting campaign settings and update the brief before continuing")
    if profile["campaign"].get("state") in ("closed","expired","paused","cancelled"):
        raise ValueError("Campaign is not active")
    if profile["sources"]:
        descriptor = resolve(source) if source else None
        matches = []
        for row in profile["sources"]:
            if not descriptor or not (row["media_id"] or row["url"]):
                continue
            if row["platform"] and row["platform"].lower() != descriptor.platform:
                continue
            if row["media_id"] and row["media_id"] != descriptor.source_id:
                continue
            if row["url"] and resolve(row["url"]).canonical_url != descriptor.canonical_url:
                continue
            matches.append(row)
        if len(matches) != 1 or matches[0]["rights_state"] != "confirmed":
            raise ValueError("Source must match one rights-confirmed campaign recording")
        intervals = matches[0]["intervals"]
        if intervals and not any(r["boundary_state"]=="confirmed" and
                (policy.source_start_ms or 0) >= r["start_ms"] and
                (r["end_ms"] is None or policy.source_end_ms is not None and policy.source_end_ms <= r["end_ms"])
                for r in intervals):
            raise ValueError("Select a source range inside one authorized interval")
    for r in profile["rules"]:
        if r["severity"] != "hard" or r["state"] == "not_applicable":
            continue
        key, op, value = r["target"], r["operator"], r["value"]
        if r["state"] == "conflict":
            raise ValueError("Resolve conflicting campaign rule " + r["id"])
        if key == "ai.auto_editing" and (op=="forbidden" or op=="eq" and value is False):
            raise ValueError("Campaign forbids automated editing")
        if key.startswith("source.") and (key != "source.allowed_intervals" or
                not profile["sources"] or not matches[0]["intervals"] or r.get("when") or r["scope"] or
                value != matches[0]["intervals"] or op != "within_intervals"):
            raise ValueError("Confirm the campaign source and permitted intervals before editing")
        if r.get("when") or r["scope"] or r["state"]=="unknown":
            continue
        if key == "video.duration_ms" and op=="between":
            if not (isinstance(value,list) and len(value)==2 and all(type(x) is int for x in value)
                    and value[0] <= policy.bounds[0] <= policy.bounds[1] <= value[1]):
                raise ValueError("Duration falls outside campaign limits")
        if key=="audio.effects" and op=="forbidden" and getattr(policy,"cue","off")!="off":
            raise ValueError("This campaign forbids added sound effects")
        if key=="video.resolution" and op=="gte" and (type(value)!=int or policy.resolution < value):
            raise ValueError("Increase output resolution for the campaign")
        actual = {"text.onscreen_title":policy.onscreen_title, "text.onscreen_cta":bool(policy.closing_cta.strip()),
                  "captions.position":policy.caption_position,"audio.profile":policy.audio_profile,"video.aspect_ratio":policy.aspect,"captions.required":policy.captions,
                  "video.layout":policy.layout,"delivery.clip_count":policy.clips}
        if key in actual and op=="eq" and value!=actual[key]:
            raise ValueError("Campaign mismatch for " + key)


def verify_export(root, row, video):
    """Bind the ZIP evidence to the actual rendered revision, including rolling offsets."""
    from .jobs import safe_path,read
    hashes = row.get("_hashes") or {}
    if not row.get("_edit_spec") or not hashes.get("edit_spec") or not hashes.get("preview"):
        raise ValueError("Missing campaign edit evidence. Render a fresh draft.")
    spec = safe_path(root,row["_edit_spec"])
    if digest_file(spec)!=hashes["edit_spec"] or digest_file(video)!=hashes["preview"]:
        raise ValueError("The campaign video or edit plan changed after rendering.")
    plan=read(spec)
    if not plan.get("source_id") or row.get("_source_id") and plan["source_id"]!=row["_source_id"]:
        raise ValueError("Campaign recording differs from the render plan.")
    offset = row.get("_offset",0)
    if any(plan["source_"+edge]+offset!=row[edge] for edge in ("start_ms","end_ms")):
        raise ValueError("Campaign source interval differs from the render plan.")
    title = plan.get("title") if plan.get("burn_hook") else None
    closing = (plan.get("requirements") or {}).get("closing_cta","").strip()
    if row.get("onscreen_title")!=title or row.get("closing_cta","")!=closing:
        raise ValueError("Campaign title or CTA differs from the render plan.")
    if row.get("cast_card") != plan.get("cast_card"):
        raise ValueError("Campaign cast evidence differs from the render plan.")
    if plan.get("title_resolution") is not None and row.get("title_resolution")!=plan["title_resolution"]:
        raise ValueError("Campaign title resolution differs from the render plan.")
    if hashes.get("captions_srt") and not row.get("_srt"):
        raise ValueError("Missing campaign subtitles.")
    if row.get("_srt") and digest_file(row["_srt"])!=hashes.get("captions_srt"):
        raise ValueError("Campaign subtitles changed after rendering.")
    row["_source_id"]=plan["source_id"]


def campaign_readiness(profile, row):
    """Campaign metadata gate, separate from technical draft acceptance.

    Even a draft with no detected blockers needs human compliance review.
    No local review decision is publication authorization.
    """
    if not profile:
        return None
    rules = {r["target"]:r["value"] for r in profile.get("rules",[])
             if r.get("state") in ("proposed","confirmed") and r.get("operator")=="eq"
             and not r.get("scope") and not r.get("when")}
    blockers = []
    title = row.get("onscreen_title") or ""
    if rules.get("text.onscreen_title") is True and not title:
        blockers.append({"code":"required_title_missing","message":"Required opening title is missing"})
    creator_first = rules.get("text.creator_first") is True
    if creator_first or profile.get("campaign",{}).get("creators"):
        card = row.get("cast_card") or {}
        name = card.get("name")
        frames = card.get("frames_ms")
        verified = bool(isinstance(name,str) and name.strip() and
                        isinstance(card.get("handle"),str) and card["handle"].strip() and
                        isinstance(frames,(list,tuple)) and all(type(t) is int and t>=0 for t in frames) and
                        len(set(frames))>=2)
        if not verified:
            blockers.append({"code":"creator_unverified","message":"Creator name and handle are not verified"})
        elif creator_first and not re.match(re.escape(name)+r"(?!\w)",title,re.I):
            blockers.append({"code":"creator_first_title_missing","message":"Title does not begin with the verified creator name"})
    return {"state":"blocked" if blockers else "manual_review_required",
            "campaign_ready":False, "blocking_reasons":blockers}


def bundle(archive, cfg, rows, assets):
    profile = cfg["campaign"]
    post = {"status":"human_review_required"}
    exact_captions = set()
    for rule in profile["rules"]:
        if (rule["target"]=="post.required_caption" and rule["operator"]=="eq"
                and rule["state"] in ("proposed","confirmed") and not rule.get("when") and not rule["scope"]
                and isinstance(rule["value"],str) and rule["value"].strip()):
            exact_captions.add(rule["value"])
        if (rule["target"] in ("post.hashtags","post.mentions") and rule["operator"]=="contains_all"
                and rule["state"] in ("proposed","confirmed") and not rule.get("when") and not rule["scope"]):
            post[rule["target"].split(".")[1]] = rule["value"]
    if len(exact_captions)==1:
        post["required_caption"] = next(iter(exact_captions))
    elif len(exact_captions)>1:
        post["caption_review"] = "conflicting_exact_caption"
    by_index = {row["index"]:row for row in rows}
    for i,path in assets:
        row = by_index[i]
        folder = f"draft-{i:03d}/"
        archive.write(path,folder+"clip.mp4")
        if row.get("_srt"):
            archive.write(row["_srt"],folder+"captions.srt")
        def save(name,obj):
            archive.writestr(folder+name+".json",json.dumps(obj,indent=2,ensure_ascii=False))
        save("campaign_revision",profile)
        save("source_manifest",dict(source=cfg.get("source"),start_ms=row["start_ms"],end_ms=row["end_ms"],
                                    revision_sha256=artifact_key(profile),source_upload=cfg.get("upload"),
                                    recording=cfg.get("recording_name") or (Path(cfg["local_file"]).name if cfg.get("local_file") else None),
                                    source_id=row.get("_source_id"),render_sha256=row.get("_hashes",{}).get("preview"),
                                    revision=row.get("revision"),
                                    evidence=row.get("beats",[]),caption_timing=row.get("caption_timing")))
        card = row.get("cast_card")
        tags = list(post.get("mentions",[]))
        if card and card.get("handle") not in tags:
            tags.append(card["handle"])
        copy = (" ".join(filter(None,[row.get("onscreen_title"), row.get("closing_cta"),
                                      *tags, *post.get("hashtags",[])])) if not exact_captions
                else post.get("required_caption"))
        if card and row.get("window_start_ms"):
            card = dict(card,frames_ms=[at+row["window_start_ms"] for at in card["frames_ms"]])
        save("post",dict(post,title=row.get("title"),onscreen_title=row.get("onscreen_title"),
                         suggested_caption=copy,cast_card=card,closing_cta=row.get("closing_cta"),disclosure=None))
        checks = {}
        for r in profile["rules"]:
            status = "review"
            if not r.get("when") and not r["scope"] and r["state"] in ("confirmed","proposed"):
                if (r["target"]=="video.duration_ms" and r["operator"]=="between" and row.get("media_duration_ms")
                        and isinstance(r["value"],list) and len(r["value"])==2 and all(type(x) is int for x in r["value"])):
                    lo,hi = r["value"]
                    status = "pass" if lo<=row["media_duration_ms"]<=hi else "fail"
                if r["target"]=="video.aspect_ratio" and r["operator"]=="eq" and row.get("width") and row.get("height"):
                    if r["value"] in ("9:16","16:9","1:1"):
                        w,h = map(int,r["value"].split(":"))
                        status = "pass" if row["width"]*h==row["height"]*w else "fail"
                if r["target"]=="video.resolution" and r["operator"]=="gte" and type(r["value"]) is int and row.get("width") and row.get("height"):
                    status = "pass" if min(row["width"],row["height"]) >= r["value"] else "fail"
                if r["target"] in ("text.onscreen_title","text.onscreen_cta") and r["operator"]=="eq":
                    key = "onscreen_title" if r["target"]=="text.onscreen_title" else "closing_cta"
                    if bool(row.get(key)) != r["value"]:
                        status = "fail"
                    elif key=="onscreen_title" and row.get(key) and sum(
                            (other.get(key) or "").casefold() == row[key].casefold() for other in rows)>1:
                        status = "review_duplicate"
                if r["target"]=="delivery.clip_count" and r["operator"]=="eq":
                    status = "pass" if len(assets)==r["value"] else "fail"
                if r["target"]=="captions.required" and r["operator"]=="eq" and r["value"] is True and row.get("caption_cues")==0:
                    status = "fail"
            checks[r["id"]] = status
        if profile["campaign"].get("creators"):
            checks["cast_tag"] = "review_printed_handle" if card else "missing_cast_evidence"
            checks["creator_first"] = ("review" if card and (row.get("onscreen_title") or "").casefold()
                                       .startswith(card["name"].casefold()) else "needs_editor")
        restrictions = [q for q in profile.get("unresolved_questions",[])
                        if isinstance(q,str) and q.startswith("Review permitted source episode")]
        if restrictions:
            checks["episode_eligibility"] = "verify_current_episode"
        save("compliance_report",dict(submittable=False,checks=checks,warnings=row["warnings"],
              campaign_readiness=campaign_readiness(profile,row),
              title_resolution=row.get("title_resolution"),
              source_review=restrictions,video_review=row.get("video_review"),
              overlay_check=row.get("overlay_check"),
              checklist=["Watch the whole cut","Check source rights and AI permission","Verify branding, captions and audio",
                         "Verify platform, deadline, audience, disclosures and account"]))

