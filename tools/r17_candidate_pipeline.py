"""R17 metadata-only candidate allocation; no final story or worthiness decisions."""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter

VERSION = "chomp-r17-candidates/1"
LANES = ("speech", "audio", "visual")
MAX_SCOUTS = 8
MAX_MENU = 4
MIN_DUR = 6000
MAX_DUR = 45000
BUCKET = 2000
PROX_MS = 3000
PROX_IOU = .70
BOUNDARY_TOL = 2500
MAX_EDGES = 8
TEMPLATES = (("balanced_short", -6000, 6000),
             ("earlier_context", -15000, 9000),
             ("later_context", -9000, 15000),
             ("wide_context", -20000, 20000))
PROTOCOL_FILE = Path(__file__).resolve().parent.parent/"docs"/"r17-candidate-pipeline-protocol.md"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require_num(x):
    return x is None or (type(x) in (int, float) and math.isfinite(x))


def validate_index(index):
    require(index["schema"] == "chomp-r17-index/1", "wrong index version")
    require(type(index["duration_ms"]) is int and index["duration_ms"] > 0, "bad duration")
    source_hash = index["source_sha256"]
    require(isinstance(source_hash, str) and len(source_hash)==64
            and all(x in "0123456789abcdef" for x in source_hash), "bad source fingerprint")
    require(index["source_id"]=="sha256:"+source_hash, "source identity mismatch")
    seen = set()
    for r in index["observations"]:
        require(isinstance(r["id"], str) and r["id"] and r["id"] not in seen, "duplicate/invalid observation ID")
        seen.add(r["id"])
        require(r["modality"] in LANES and isinstance(r["kind"],str) and bool(r["kind"]), "unrecognized lane/kind")
        require(type(r["start_ms"]) is int and type(r["end_ms"]) is int
                and 0<=r["start_ms"]<r["end_ms"]<=index["duration_ms"], "invalid observation interval")
        require(require_num(r["salience"]) and require_num(r["confidence"]), "invalid numeric observation cue")
    require(isinstance(index["missing"],dict) and set(index["missing"])==set(LANES), "missing lane map")
    for lane, rs in index["missing"].items():
        require(isinstance(rs,list), "missing coverage must be explicit list")
        for r in rs:
            require(type(r["start_ms"]) is int and type(r["end_ms"]) is int and
                    0<=r["start_ms"]<r["end_ms"]<=index["duration_ms"], "invalid missing range")
            require(bool(r.get("reason")), "missingness reason required")
    return index


def midpoint(r):
    return (r["start_ms"] + r["end_ms"]) / 2


class SpanIndex:
    def __init__(self, rows):
        self.rows=sorted(rows,key=lambda r:(r["start_ms"],r["end_ms"],r.get("id","")))
        self.starts=[r["start_ms"] for r in self.rows]
        self.prefix_max_end=[]
        p=-1
        for r in self.rows:
            p=max(p,r["end_ms"])
            self.prefix_max_end.append(p)

    def interior(self,t):
        i=bisect_left(self.starts,t)-1
        return i>=0 and self.prefix_max_end[i]>t

    def overlap(self,s,e):
        i=bisect_right(self.prefix_max_end,s)
        j=bisect_left(self.starts,e)
        return [r for r in self.rows[i:j] if s<r["end_ms"]]


class Evidence:
    def __init__(self,index):
        self.duration=index["duration_ms"]
        self.rows={r["id"]:r for r in index["observations"]}
        self.by_lane={k:SpanIndex([r for r in self.rows.values() if r["modality"]==k]) for k in LANES}
        self.speech=SpanIndex([r for r in self.by_lane["speech"].rows if r["kind"]=="asr_utterance"])
        self.missing={k:SpanIndex(v) for k,v in index["missing"].items()}
        edges=defaultdict(list)
        for r in self.rows.values():
            for field in ("start_ms","end_ms"):
                t=r[field]
                if not self.speech.interior(t):
                    edges[t].append((LANES.index(r["modality"]),r["id"],field))
        self.edge_times=sorted(edges)
        self.edge_ids={t:min(v)[1:] for t,v in edges.items()}

    def edge_options(self,target,lo,hi):
        if lo>hi:
            return []
        i=bisect_left(self.edge_times,max(lo,target-BOUNDARY_TOL))
        j=bisect_right(self.edge_times,min(hi,target+BOUNDARY_TOL))
        # These are safe observed endpoints, not synthesized time offsets.
        return sorted(self.edge_times[i:j],key=lambda t:(abs(t-target),t))[:MAX_EDGES]

    def missing_summary(self,s,e):
        result={}
        for lane, ix in self.missing.items():
            rows=ix.overlap(s,e)
            spans=sorted((max(s,r["start_ms"]),min(e,r["end_ms"])) for r in rows)
            total=0
            end=None
            for a,b in spans:
                if end is None or a>=end:
                    total+=b-a
                    end=b
                else:
                    total+=max(0,b-end)
                    end=max(end,b)
            scoped=defaultdict(list)
            for r in rows:
                scoped[str(r.get("scope","unspecified"))].append(r)
            scopes={}
            for scope, ranges in scoped.items():
                points=sorted((max(s,r["start_ms"]),min(e,r["end_ms"])) for r in ranges)
                union=0; max_end=None
                for lo,hi in points:
                    union+=hi-lo if max_end is None else max(0,hi-max(lo,max_end))
                    max_end=hi if max_end is None else max(max_end,hi)
                scopes[scope]={"overlapping_ranges":len(ranges),"union_missing_ms":union,
                               "reasons":sorted({str(r["reason"]) for r in ranges})}
            result[lane]={"overlapping_ranges":len(rows),"union_missing_ms":total,
                          "reasons":sorted({str(r["reason"]) for r in rows}),"by_scope":scopes}
        return result

    def context_refs(self,a,s,e):
        selected={a["id"]}
        details={}
        m=midpoint(a)
        for lane, ix in self.by_lane.items():
            overlapping=ix.overlap(s,e)
            contained=[r for r in overlapping if s<=r["start_ms"] and r["end_ms"]<=e and r["id"]!=a["id"]]
            before=[r for r in contained if midpoint(r)<m]
            after=[r for r in contained if midpoint(r)>=m]
            chosen=[]
            for group in (before,after):
                if group:
                    found=min(group,key=lambda r:(abs(midpoint(r)-m),r["start_ms"],r["end_ms"],r["id"]))
                    selected.add(found["id"]);chosen.append(found["id"])
            details[lane]={"overlap_count":len(overlapping),"contained_count":len(contained)+int(a["modality"]==lane),
                           "selected_context_ids":chosen}
        return sorted(selected),details

    def menus(self,a,index_sha):
        m=midpoint(a)
        options=[]
        seen=set()
        for template, left, right in TEMPLATES:
            raw_s=min(m+left,a["start_ms"])
            raw_e=max(m+right,a["end_ms"])
            target_s=max(0,raw_s)
            target_e=min(self.duration,raw_e)
            starts=self.edge_options(target_s,0,a["start_ms"])
            ends=self.edge_options(target_e,a["end_ms"],self.duration)
            pairs=[]
            for s in starts:
                for e in ends:
                    if MIN_DUR<=e-s<=MAX_DUR and s<=a["start_ms"]<a["end_ms"]<=e:
                        pairs.append((s,e))
            if not pairs:
                continue
            s,e=min(pairs,key=lambda p:(abs(p[0]-target_s)+abs(p[1]-target_e),
                                         abs((p[1]-p[0])-(target_e-target_s)),p[0],p[1]))
            if (s,e) in seen:
                continue
            seen.add((s,e))
            context, counts=self.context_refs(a,s,e)
            boundary_ids=[self.edge_ids[s][0],self.edge_ids[e][0]]
            # Boundary provenance can cite an endpoint of an outside observation;
            # only fully contained actual leaves are context observations.
            evidence_ids=sorted(set(context)|set(boundary_ids))
            require(len(evidence_ids)<=9,"bounded reference cap exceeded")
            missing=self.missing_summary(s,e)
            flags=["context_roles_unassessed","not_a_story_decision",
                   "unobserved_between_leaf_samples_unknown","ASR_gap_not_silence"]
            if raw_s<0 or raw_e>self.duration or s==0 or e==self.duration:
                flags.append("source_edge_censored")
            for lane,r in missing.items():
                if r["union_missing_ms"]>0:
                    flags.append(lane+"_coverage_missing")
            options.append({"start_ms":s,"end_ms":e,"template":template,
                            "target_span_ms":[target_s,target_e],
                            "boundary_provenance":{
                                "start":{"observation_id":boundary_ids[0],"field":self.edge_ids[s][1]},
                                "end":{"observation_id":boundary_ids[1],"field":self.edge_ids[e][1]}},
                            "evidence_ids":evidence_ids,"contained_context_ids":context,"lane_context":counts,
                            "context_pointer":{"index_sha256":index_sha,"interval_ms":[s,e]},
                            "missingness":missing,"unknown_flags":flags,"role_status":"unassessed"})
        return options


def raw_anchors(index):
    speech=[]
    buckets=defaultdict(list)
    for r in index["observations"]:
        lane=r["modality"]
        if lane=="speech" and r["kind"]=="asr_utterance":
            speech.append(r)
        if lane in ("audio","visual") and r["salience"] is not None:
            # Numeric local observation cue, never semantic certainty. Audio
            # semantic posterior must not be silently treated as salience.
            if lane=="audio" and r["kind"]!="acoustic_dynamics":
                continue
            k=int(midpoint(r)//BUCKET)
            buckets[lane,k].append(r)
    selected=[]
    for (lane,k),rows in buckets.items():
        selected.append(min(rows,key=lambda r:(-r["salience"],abs(midpoint(r)-(k+.5)*BUCKET),
                                                r["start_ms"],r["id"])))
    return sorted(speech+selected,key=lambda r:(r["start_ms"],r["end_ms"],r["modality"],r["id"]))


def candidate_id(source_id,anchor):
    return hashlib.sha256((VERSION+"\0"+source_id+"\0"+anchor).encode()).hexdigest()[:24]


def anchor_mid(c):
    return sum(c["anchor_span_ms"])/2


def proximity(a,b):
    a0,a1=a["anchor_span_ms"]; b0,b1=b["anchor_span_ms"]
    if abs(anchor_mid(a)-anchor_mid(b))<PROX_MS:
        return "anchor_midpoint_within_3000ms"
    overlap=max(0,min(a1,b1)-max(a0,b0))
    union=max(a1,b1)-min(a0,b0)
    if union and overlap/union>=PROX_IOU:
        return "anchor_temporal_iou_at_least_0.7"
    return None


def temporal_order(candidates,duration):
    # Label-blind dyadic coverage for unscored observations. This is not
    # calibrated confidence, language semantics, or salience.
    pending={c["candidate_id"]:c for c in candidates}
    result=[]
    queue=deque([(0.,float(duration))])
    while pending:
        lo,hi=queue.popleft()
        target=(lo+hi)/2
        chosen=min(pending.values(),key=lambda c:(abs(anchor_mid(c)-target),anchor_mid(c),c["candidate_id"]))
        result.append(chosen)
        del pending[chosen["candidate_id"]]
        queue.extend(((lo,target),(target,hi)))
    return result


def score_key(c):
    # Deliberately naive scalar ordering comparator, not recommended fusion.
    v=c["salience"]
    return (v is None,-v if v is not None else 0.,anchor_mid(c),c["candidate_id"])


def allocate(candidates,duration):
    eligible=[x for x in candidates if x["menu"]]
    arms={}
    for arm in ("modality_union","score_order","temporal_stratified"):
        selected=[]
        skipped=[]
        no_stratum=[]
        def consider(c):
            conflict=next(((s,why) for s in selected if (why:=proximity(c,s))),None)
            if conflict:
                s,why=conflict
                skipped.append({"candidate_id":c["candidate_id"],"retained_id":s["candidate_id"],"reason":why})
                return False
            selected.append(c);return True
        if arm=="score_order":
            for c in sorted(eligible,key=score_key):
                if len(selected)>=MAX_SCOUTS:break
                consider(c)
        elif arm=="modality_union":
            lanes={}
            for lane in LANES:
                pool=[c for c in eligible if c["lane"]==lane]
                scored=sorted([c for c in pool if c["salience"] is not None],key=score_key)
                unscored=temporal_order([c for c in pool if c["salience"] is None],duration)
                lanes[lane]=deque(scored+unscored)
            while len(selected)<MAX_SCOUTS and any(lanes.values()):
                for lane in LANES:
                    if len(selected)>=MAX_SCOUTS:break
                    while lanes[lane]:
                        c=lanes[lane].popleft()
                        if consider(c):break
        else:
            for i in range(MAX_SCOUTS):
                lo=i*duration//MAX_SCOUTS
                hi=(i+1)*duration//MAX_SCOUTS
                target=(lo+hi)/2
                pool=[c for c in eligible if lo<=anchor_mid(c)<hi]
                for c in sorted(pool,key=lambda c:(abs(anchor_mid(c)-target),anchor_mid(c),c["candidate_id"])):
                    if consider(c):break
                else:no_stratum.append(i)
        arms[arm]={"nomination_ids":[c["candidate_id"] for c in selected],
                   "nomination_count":len(selected),"budget_max":MAX_SCOUTS,
                   "shortfall":MAX_SCOUTS-len(selected),
                   "lane_counts":dict(Counter(c["lane"] for c in selected)),
                   "skipped_proximity":skipped,"unfilled_strata":no_stratum,
                   "final_selection":"not_evaluated"}
    return arms


def generate(index,index_sha,rules_sha):
    validate_index(index)
    t=perf_counter()
    ev=Evidence(index)
    anchors=raw_anchors(index)
    evidence_seconds=perf_counter()-t
    raw=[]
    t=perf_counter()
    for a in anchors:
        menu=ev.menus(a,index_sha)
        cid=candidate_id(index["source_id"],a["id"])
        raw.append({"candidate_id":cid,"anchor_id":a["id"],
                    "anchor_span_ms":[a["start_ms"],a["end_ms"]],"lane":a["modality"],
                    "anchor_kind":a["kind"],"salience":a["salience"],"confidence":a["confidence"],
                    "direct_evidence_ids":[a["id"]],"menu":menu,
                    "status":"scout_hypothesis" if menu else "no_feasible_context_menu",
                    "worthiness":"not_assessed","semantic_identity":"not_assessed"})
    require(len({c["candidate_id"] for c in raw})==len(raw),"candidate ID collision")
    menu_seconds=perf_counter()-t
    t=perf_counter()
    arms=allocate(raw,index["duration_ms"])
    allocation_seconds=perf_counter()-t
    return {"schema":VERSION,"version":VERSION,"source_key":index["source_key"],"source_id":index["source_id"],
            "source_sha256":index["source_sha256"],"duration_ms":index["duration_ms"],
            "index_sha256":index_sha,"rules_sha256":rules_sha,"code_sha256":sha(__file__),
            "budget_max":MAX_SCOUTS,"menu_cap":MAX_MENU,"duration_bounds_ms":[MIN_DUR,MAX_DUR],
            "raw_candidates":raw,"arms":arms,
            "counts":{"raw_anchors":len(raw),"raw_menus":sum(len(c["menu"]) for c in raw),
                      "eligible_anchors":sum(bool(c["menu"]) for c in raw),
                      "raw_lane_counts":dict(Counter(c["lane"] for c in raw)),
                      "eligible_lane_counts":dict(Counter(c["lane"] for c in raw if c["menu"]))},
            "timings":{"index_seconds":evidence_seconds,"menu_seconds":menu_seconds,
                       "allocation_seconds":allocation_seconds},
            "scope":"development_temporal_scout_hypotheses_only","final_story_claim":None}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--index",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    result=generate(read(args.index),sha(args.index),sha(PROTOCOL_FILE))
    with args.out.open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2,ensure_ascii=False,allow_nan=False)
    print(json.dumps({"source_key":result["source_key"],"counts":result["counts"],
                      "arms":{k:{x:y for x,y in v.items() if x!="skipped_proximity"} for k,v in result["arms"].items()},
                      "timings":result["timings"]},indent=2))


if __name__=="__main__":
    main()

