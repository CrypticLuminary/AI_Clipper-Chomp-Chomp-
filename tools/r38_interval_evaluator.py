"""R38 isolated interval-only evaluator; no model text or media inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

LABEL_SHA256 = "de14bcfa68a7442aa5aa2cf23ed10c2debf72457d5b141e296830e39382ecb63"
RULES = {
    "schema": "chomp-r38-interval-mapping/1",
    "reference": "frozen source-first AI provisional, not human gold",
    "clock": "integer derivative-local half-open ms; exact source_id",
    "containment": "clip.start <= span.start and clip.end >= span.end",
    "strict": "legal 6000..45000ms duration, essential fully contained, both endpoints in inclusive label ranges",
    "overlap": "max(0,min(end)-max(start)); no overlap at touching endpoint",
    "negative_unknown": "report overlap, clip contained in annotation, annotation contained in clip; unknown/unmarked not negative; no automatic editorial grade",
    "duplicates": "per arm per positive family count clips containing full essential span, excess=max(0,count-1); report strict-family duplicates separately; a clip may map to multiple families",
    "zero_outputs": "report count 0 for declared arms absent in map; all labels remain denominator",
}

def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def json_sha(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def int_ms(x):
    if type(x) is not int:
        raise ValueError("clock must be exact integer milliseconds")
    return x

def span(pair):
    if len(pair) != 2:
        raise ValueError("span must have 2 endpoints")
    a, b = map(int_ms, pair)
    if not 0 <= a < b:
        raise ValueError("invalid half-open span")
    return a, b

def contains(outer, inner):
    return outer[0] <= inner[0] and inner[1] <= outer[1]

def overlap(a, b):
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))

def inclusive_range(x, pair):
    lo, hi = map(int_ms, pair)
    if not 0 <= lo <= hi:
        raise ValueError("invalid allowable endpoint range")
    return lo <= x <= hi

def validate_labels(manifest):
    if manifest.get("schema") != "chomp-r38-source-first-provisional/1":
        raise ValueError("wrong reference schema")
    sources = {}
    counts = Counter()
    families = set()
    for row in manifest["rows"]:
        source_id = row["source_id"]
        if source_id != "sha256:" + row["source_sha256"] or source_id in sources:
            raise ValueError("source identity mismatch or duplicate")
        duration = int_ms(row["duration_ms"])
        if duration <= 0:
            raise ValueError("invalid source duration")
        ids = set()
        for event in row["events"]:
            event_id = event["id"]
            if event_id in ids:
                raise ValueError("duplicate source event id")
            ids.add(event_id)
            kind = event["label"]
            counts[kind] += 1
            if kind == "positive":
                family = (source_id, event["family"])
                if family in families:
                    raise ValueError("ambiguous duplicate reference family")
                families.add(family)
                core, essential = span(event["core_ms"]), span(event["essential_ms"])
                if not contains(essential, core) or essential[1] > duration:
                    raise ValueError("core must be contained in essential span and source")
                sr, er = event["start_range_ms"], event["end_range_ms"]
                if not inclusive_range(sr[0], sr) or not inclusive_range(er[0], er):
                    raise ValueError("invalid allowable endpoints")
                if sr[1] > essential[0] or er[0] < essential[1] or er[1] > duration:
                    raise ValueError("allowable endpoints incompatible with required span")
            elif kind in ("hard_negative", "unknown"):
                if span(event["window_ms"])[1] > duration:
                    raise ValueError("annotation outside source")
            else:
                raise ValueError("unsupported label kind")
        sources[source_id] = row
    return sources, counts, families

def evaluate(manifest, rows):
    sources, counts, families = validate_labels(manifest)
    results, ids = [], set()
    for row in rows:
        anon = row["anonymous_id"]
        if not isinstance(anon, str) or not anon or anon in ids:
            raise ValueError("missing/duplicate anonymous clip id")
        ids.add(anon)
        source_id = row["source_id"]
        if source_id not in sources:
            raise ValueError("clip source identity not in frozen manifest")
        src = sources[source_id]
        cut = span([row["start_ms"], row["end_ms"]])
        if cut[1] > src["duration_ms"]:
            raise ValueError("clip outside derivative")
        duration = cut[1] - cut[0]
        legal = 6000 <= duration <= 45000
        positives, annotations = [], []
        for event in src["events"]:
            event_id, kind = event["id"], event["label"]
            if kind == "positive":
                core, ess = span(event["core_ms"]), span(event["essential_ms"])
                core_overlap, ess_overlap = overlap(cut, core), overlap(cut, ess)
                core_full, ess_full = contains(cut, core), contains(cut, ess)
                start_allowed = inclusive_range(cut[0], event["start_range_ms"])
                end_allowed = inclusive_range(cut[1], event["end_range_ms"])
                strict = legal and ess_full and start_allowed and end_allowed
                positives.append(dict(event_id=event_id, family=f"{source_id}/{event['family']}",
                                      core_overlap_ms=core_overlap, essential_overlap_ms=ess_overlap,
                                      core_fully_contained=core_full, essential_fully_contained=ess_full,
                                      start_allowed=start_allowed,end_allowed=end_allowed,
                                      strict_admissible=strict))
            else:
                target = span(event["window_ms"])
                ms = overlap(cut,target)
                annotations.append(dict(event_id=event_id,kind=kind,overlap_ms=ms,
                                        annotation_fully_contained=contains(cut,target),
                                        clip_fully_contained=contains(target,cut)))
        results.append(dict(anonymous_id=anon,source_id=source_id,start_ms=cut[0],end_ms=cut[1],
                            duration_ms=duration,legal_duration=legal,positives=positives,
                            other_annotations=annotations))
    return dict(schema="chomp-r38-interval-mapping/1",rules_sha256=json_sha(RULES),
                reference_counts=dict(sorted(counts.items())),reference_family_count=len(families),
                reference_source_count=len(sources),clip_count=len(results),rows=results)

def summarize(mapped, arm_map, arms):
    ids={row["anonymous_id"] for row in mapped["rows"]}
    if set(arm_map)!=ids or len(set(arms))!=len(arms) or not arms:
        raise ValueError("arm map must cover each anonymous clip exactly once; unique declared arms")
    if any(arm not in arms for arm in arm_map.values()):
        raise ValueError("undeclared arm")
    result={}
    for arm in arms:
        rows=[r for r in mapped["rows"] if arm_map[r["anonymous_id"]]==arm]
        family_counts={name:Counter() for name in ["core","essential","strict"]}
        overlaps={k:{"touched":0,"clip_inside":0,"annotation_inside":0} for k in ["hard_negative","unknown"]}
        for row in rows:
            for p in row["positives"]:
                for name,field in [("core","core_fully_contained"),("essential","essential_fully_contained"),("strict","strict_admissible")]:
                    if p[field]:
                        family_counts[name][p["family"]]+=1
            for k in overlaps:
                annotations=[a for a in row["other_annotations"] if a["kind"]==k]
                overlaps[k]["touched"]+=any(a["overlap_ms"]>0 for a in annotations)
                overlaps[k]["clip_inside"]+=any(a["clip_fully_contained"] for a in annotations)
                overlaps[k]["annotation_inside"]+=any(a["annotation_fully_contained"] for a in annotations)
        result[arm]=dict(clip_count=len(rows),family_denominator=mapped["reference_family_count"],
                         legal_duration_count=sum(r["legal_duration"] for r in rows),
                         family_coverage={k:len(v) for k,v in family_counts.items()},
                         family_duplicate_assignments={k:sum(max(0,n-1) for n in v.values()) for k,v in family_counts.items()},
                         family_counts={k:dict(v) for k,v in family_counts.items()},
                         other_annotation_clip_counts=overlaps)
    return dict(schema="chomp-r38-interval-arm-summary/1",rules_sha256=mapped["rules_sha256"],arms=result)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--labels",type=Path)
    parser.add_argument("--packet",type=Path)
    parser.add_argument("--mapped",type=Path)
    parser.add_argument("--arm-map",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    load=lambda p:json.loads(p.read_text(encoding="utf-8-sig"))
    if args.arm_map:
        if not args.mapped or args.labels or args.packet: parser.error("arm mode requires mapped+arm-map only")
        mapped=load(args.mapped); amap=load(args.arm_map)
        if mapped["rules_sha256"]!=json_sha(RULES): raise ValueError("mapped rule hash mismatch")
        result=summarize(mapped,amap["arm_map"],amap["arms"])
        result.update(mapped_sha256=digest(args.mapped),arm_map_sha256=digest(args.arm_map))
    else:
        if not args.labels or not args.packet or args.mapped: parser.error("mapping mode requires labels+packet")
        if digest(args.labels)!=LABEL_SHA256: raise ValueError("reference hash changed")
        packet=load(args.packet)
        result=evaluate(load(args.labels),packet["rows"])
        if result["reference_counts"]!={"hard_negative":4,"positive":6,"unknown":6}: raise ValueError("reference count mismatch")
        result.update(reference_sha256=LABEL_SHA256,packet_sha256=digest(args.packet))
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
if __name__ == "__main__":
    main()
