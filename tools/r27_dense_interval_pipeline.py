"""R27 dense source-clock retrieval lattice; research only, no model/media/labels."""
from __future__ import annotations
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter
from tools.r17_candidate_pipeline import Evidence, LANES, MIN_DUR, MAX_DUR, read, sha, validate_index, require

VERSION="chomp-r27-dense-candidates/1"
GRID=1000
SNAP_TOL=1000
ALT_TOL=1500
MAX_SCOUTS=8
MAX_MENU=4
MIN_OBS_FRAC=.5
FIXED=30_000
CENTER_DUP=6000
IOU_DUP=.5
PROTOCOL=Path(__file__).resolve().parent.parent/"docs"/"r27-dense-interval-protocol.md"
DEPENDENCY=Path(__file__).resolve().parent/"r17_candidate_pipeline.py"
KNOWN_VISUAL={"local_activity_proxy","camera_motion_proxy","static_proxy","illumination_change_proxy","shot_discontinuity_proxy"}


def mid(r):
    return (r["start_ms"]+r["end_ms"])/2


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def average(xs):
    return sum(xs)/len(xs) if xs else None


def anchor_ok(r):
    lane=r["modality"]; kind=r["kind"]; d=r["detail"]
    if lane=="speech": return kind=="asr_utterance"
    if lane=="visual": return kind in KNOWN_VISUAL
    return kind=="acoustic_dynamics" and (finite(d.get("delta_db_from_preceding_bin"))
            or finite(d.get("normalized_band_shape_l1_half_distance")))


class AnchorIndex:
    def __init__(self,rows):
        self.rows=sorted(rows,key=lambda r:(mid(r), LANES.index(r["modality"]),r["start_ms"],r["end_ms"],r["id"]))
        self.centers=[mid(r) for r in self.rows]

    def nearest(self,s,e):
        target=(s+e)/2
        i=bisect_left(self.centers,target)-1
        j=i+1
        while i>=0 or j<len(self.rows):
            picks=[]
            if i>=0 and self.centers[i]>=s:picks.append(i)
            if j<len(self.rows) and self.centers[j]<e:picks.append(j)
            if not picks:return None
            k=min(picks,key=lambda k:(abs(self.centers[k]-target),self.centers[k],LANES.index(self.rows[k]["modality"]),self.rows[k]["id"]))
            if k==i:i-=1
            else:j+=1
            r=self.rows[k]
            if s<=r["start_ms"]<r["end_ms"]<=e:return r
        return None


def rank_series(values):
    known=[(v,i) for i,v in enumerate(values) if finite(v)]
    result=[None]*len(values)
    # A constant feature has no ordering information; never assign an
    # artificial high rank or use saturated input as importance.
    if len(known)<2 or min(v for v,i in known)==max(v for v,i in known):
        return result
    known.sort()
    i=0
    while i<len(known):
        j=i+1
        while j<len(known) and known[j][0]==known[i][0]:j+=1
        rank=(i+j-1)/2/(len(known)-1)
        for _,k in known[i:j]:result[k]=rank
        i=j
    return result


def feature_series(index):
    n=index["duration_ms"]//GRID
    av=[ [[] for _ in range(n)] for _ in range(2)]
    vv=[ [[] for _ in range(n)] for _ in range(2)]
    speech_touch=[False]*n
    utterance_edges=[0]*n
    word_hits=[0]*n
    for r in index["observations"]:
        lane=r["modality"];kind=r["kind"];d=r["detail"]
        k=int(mid(r)//GRID)
        if lane=="audio" and kind=="acoustic_dynamics" and 0<=k<n:
            for j,v in enumerate((d.get("delta_db_from_preceding_bin"),d.get("normalized_band_shape_l1_half_distance"))):
                if finite(v):av[j][k].append(abs(v) if j==0 else v)
        elif lane=="visual" and kind in KNOWN_VISUAL and 0<=k<n:
            if kind=="local_activity_proxy":
                v=d.get("residual_changed_fraction")
                if finite(v):vv[0][k].append(v)
            elif kind!="shot_discontinuity_proxy":
                vv[0][k].append(0.)
            if kind=="shot_discontinuity_proxy":
                v=d.get("raw_changed_fraction")
                if finite(v):vv[1][k].append(v)
            else:
                vv[1][k].append(0.)
        elif lane=="speech" and kind=="asr_utterance":
            for b in range(r["start_ms"]//GRID,min(n,(r["end_ms"]+GRID-1)//GRID)):
                speech_touch[b]=True
            for t in (r["start_ms"],r["end_ms"]):
                b=t//GRID
                if 0<=b<n:utterance_edges[b]+=1
            for w in d.get("words",[]):
                if type(w.get("start_ms")) is not int or type(w.get("end_ms")) is not int:continue
                b=(w["start_ms"]+w["end_ms"])//(2*GRID)
                if 0<=b<n and r["start_ms"]<=w["start_ms"]<w["end_ms"]<=r["end_ms"]:
                    word_hits[b]+=1
    features={"speech":[("observed_utterance_edges",[x if observed or x else None for x,observed in zip(utterance_edges,speech_touch)]),
                        ("aligned_word_count",[x if x else None for x in word_hits])],
              "audio":[("abs_raw_delta_db",[average(x) for x in av[0]]),
                       ("raw_band_shape_delta",[average(x) for x in av[1]])],
              "visual":[("local_residual",[average(x) for x in vv[0]]),
                        ("appearance_discontinuity",[average(x) for x in vv[1]])]}
    series={}
    diagnostics={}
    for lane, axes in features.items():
        ranked=[(name,rank_series(values),values) for name,values in axes]
        series[lane]=[average([v[i] for _,v,_ in ranked if v[i] is not None]) for i in range(n)]
        diagnostics[lane]={"features":{name:{"known_bins":sum(finite(x) for x in raw),
                 "distinct_known_values":len({x for x in raw if finite(x)}),
                 "informative":any(x is not None for x in rank)}
                 for name,rank,raw in ranked},"lane_known_bins":sum(x is not None for x in series[lane]),
                 "full_source_bins":n}
    return series,diagnostics


class Prefix:
    def __init__(self,values):
        self.sums=[0.]
        self.counts=[0]
        for v in values:
            self.sums.append(self.sums[-1]+(v if v is not None else 0.))
            self.counts.append(self.counts[-1]+int(v is not None))
        self.n=len(values)
    def query(self,s,e):
        lo=max(0,min(self.n,math.ceil(s/GRID)))
        hi=max(0,min(self.n,e//GRID))
        if lo>=hi:return None,0.,0
        known=self.counts[hi]-self.counts[lo]
        return ((self.sums[hi]-self.sums[lo])/known if known else None,known/(hi-lo),known)
    def change(self,t,onset):
        before,_,n0=self.query(t-2000,t)
        after,_,n1=self.query(t,t+2000)
        if not n0 or not n1:return None
        return after-before if onset else before-after


def snap_edge(ev,t):
    i=bisect_left(ev.edge_times,t)
    nearby=ev.edge_times[max(0,i-1):i+1]
    if not nearby:return None
    v=min(nearby,key=lambda x:(abs(x-t),x))
    return v if abs(v-t)<=SNAP_TOL else None


def lattice(index,ev,anchors):
    duration=index["duration_ms"]
    grid=list(range(0,duration+1,GRID))
    if grid[-1]!=duration:grid.append(duration)
    snapped={t:snap_edge(ev,t) for t in grid}
    raw=[]
    safe={}
    dropped=Counter()
    for s in grid:
        i=bisect_left(grid,s+MIN_DUR)
        j=bisect_right(grid,s+MAX_DUR)
        for e in grid[i:j]:
            raw.append({"start_ms":s,"end_ms":e})
            a,b=snapped[s],snapped[e]
            if a is None or b is None:
                dropped["no_observed_safe_edge"]+=1;continue
            if not MIN_DUR<=b-a<=MAX_DUR:
                dropped["snapped_duration_invalid"]+=1;continue
            key=(a,b)
            prior=safe.get(key)
            if prior is not None:
                prior["has_fixed30"]|= e-s==FIXED
                dropped["duplicate_safe_mapping"]+=1;continue
            if not anchors.nearest(a,b):
                dropped["no_contained_comparable_anchor"]+=1;continue
            safe[key]={"start_ms":a,"end_ms":b,"grid_span_ms":[s,e],"has_fixed30":e-s==FIXED,
                       "boundary_provenance":{
                           "start":{"observation_id":ev.edge_ids[a][0],"field":ev.edge_ids[a][1]},
                           "end":{"observation_id":ev.edge_ids[b][0],"field":ev.edge_ids[b][1]}}}
    return raw,sorted(safe.values(),key=lambda r:(r["start_ms"],r["end_ms"])),dict(dropped)


def enrich(safe,series,anchors_by_lane):
    prefixes={lane:Prefix(x) for lane,x in series.items()}
    for r in safe:
        s,e=r["start_ms"],r["end_ms"]
        gs,ge=r["grid_span_ms"]
        scores={}
        for lane, prefix in prefixes.items():
            score, frac, known=prefix.query(s,e)
            a=anchors_by_lane[lane].nearest(s,e)
            if score is None or frac<MIN_OBS_FRAC or a is None:
                scores[lane]={"pooled_rank":None,"observed_fraction":frac,"known_bins":known,"anchor_id":None,
                              "onset":None,"offset":None,"pair_strength":None}
                continue
            on=prefix.change(gs,True);off=prefix.change(ge,False)
            strength=min(on,off) if on is not None and off is not None and on>0 and off>0 else None
            scores[lane]={"pooled_rank":score,"observed_fraction":frac,"known_bins":known,
                          "anchor_id":a["id"],"onset":on,"offset":off,"pair_strength":strength}
        r["lane_features"]=scores


def proximity(a,b):
    s,e=a["start_ms"],a["end_ms"]; x,y=b["start_ms"],b["end_ms"]
    if abs(mid(a)-mid(b))<CENTER_DUP:return "representative_center_within_6000ms"
    intersection=max(0,min(e,y)-max(s,x));union=max(e,y)-min(s,x)
    return "representative_iou_at_least_0.5" if union and intersection/union>=IOU_DUP else None


def allocate(safe,duration,all_anchors,arm):
    chosen=[]
    suppressed=set()
    no_strata=[]
    skipped_lanes=[]
    def allowed(r):
        conflict=next((why for _,x,_ in chosen if (why:=proximity(r,x))),None)
        if conflict:suppressed.add((r["start_ms"],r["end_ms"],conflict));return False
        return True

    if arm=="fixed30_stratified":
        for k in range(MAX_SCOUTS):
            lo=k*duration//MAX_SCOUTS;hi=(k+1)*duration//MAX_SCOUTS
            center=(lo+hi)/2
            candidates=[r for r in safe if r["has_fixed30"] and lo<=mid(r)<hi]
            candidates.sort(key=lambda r:(abs(mid(r)-center),abs(r["end_ms"]-r["start_ms"]-FIXED),r["start_ms"],r["end_ms"]))
            for r in candidates:
                if allowed(r):
                    a=all_anchors.nearest(r["start_ms"],r["end_ms"])
                    if a:
                        chosen.append((a["modality"],r,a["id"]))
                        break
            else:no_strata.append(k)
    else:
        ranked={}
        for lane in LANES:
            scored=[]
            for r in safe:
                f=r["lane_features"][lane]
                pooled=f["pooled_rank"]
                if pooled is None:continue
                if arm=="boundary_pair_union":
                    if f["pair_strength"] is None:continue
                    score=(round(f["pair_strength"],6),round(pooled,6))
                else:score=(round(pooled,6),)
                scored.append((score,r,f["anchor_id"]))
            if len({x[0] for x in scored})<2:
                skipped_lanes.append(lane)
                ranked[lane]=[]
            else:ranked[lane]=scored
        while len(chosen)<MAX_SCOUTS:
            any_new=False
            for lane in LANES:
                if len(chosen)>=MAX_SCOUTS:break
                if not ranked[lane]:continue
                possible=[(score,r,a) for score,r,a in ranked[lane] if allowed(r)]
                if not possible:
                    ranked[lane]=[]
                    continue
                centers=[mid(r) for _,r,_ in chosen]
                def rank_key(item):
                    score,r,_=item
                    dist=min(abs(mid(r)-x) for x in centers) if centers else 0
                    return (*(-v for v in score),abs(r["end_ms"]-r["start_ms"]-FIXED),
                            -dist,abs(mid(r)-duration/2),r["start_ms"],r["end_ms"])
                score,r,a=min(possible,key=rank_key)
                chosen.append((lane,r,a));any_new=True
                ranked[lane]=[x for x in ranked[lane] if x[1] is not r]
            if not any_new:break
    return chosen,{"nomination_count":len(chosen),"budget_max":MAX_SCOUTS,
                   "shortfall":MAX_SCOUTS-len(chosen),"lane_counts":dict(Counter(x[0] for x in chosen)),
                   "suppressed_distinct_spans":len({(a,b) for a,b,_ in suppressed}),
                   "suppressed_by_reason":dict(Counter(c for _,_,c in suppressed)),
                   "unfilled_strata":no_strata,"unranked_lanes":skipped_lanes,"final_selection":"not_evaluated"}


class MenuIndex:
    def __init__(self,safe):
        self.safe=safe
        self.starts=[r["start_ms"] for r in safe]

    def menu(self,rep,anchor):
        s,e=rep["start_ms"],rep["end_ms"]
        out=[("representative",rep)]
        seen={(s,e)}
        for name,ts,te in (("earlier_context",s-6000,e),("later_context",s,e+6000),
                           ("shorter_context",s+4000,e-4000)):
            lo=bisect_left(self.starts,ts-ALT_TOL);hi=bisect_right(self.starts,ts+ALT_TOL)
            feasible=[r for r in self.safe[lo:hi] if abs(r["end_ms"]-te)<=ALT_TOL and
                      r["start_ms"]<=anchor["start_ms"]<anchor["end_ms"]<=r["end_ms"] and
                      (r["start_ms"],r["end_ms"]) not in seen]
            if feasible:
                r=min(feasible,key=lambda r:(abs(r["start_ms"]-ts)+abs(r["end_ms"]-te),
                                              r["start_ms"],r["end_ms"]))
                out.append((name,r));seen.add((r["start_ms"],r["end_ms"]))
        return out


def group_id(source,rep,anchor):
    s,e=rep["start_ms"],rep["end_ms"]
    return hashlib.sha256((VERSION+"\0"+source+"\0"+str(s)+"\0"+str(e)+"\0"+anchor).encode()).hexdigest()[:24]


def candidate_group(source,lane,rep,anchor,ev,menus,index_sha):
    options=[]
    for name,r in menus.menu(rep,anchor):
        s,e=r["start_ms"],r["end_ms"]
        b=r["boundary_provenance"]
        ctx,counts=ev.context_refs(anchor,s,e)
        evidence_ids=sorted(set(ctx)|{b["start"]["observation_id"],b["end"]["observation_id"]})
        missing=ev.missing_summary(s,e)
        flags=["context_roles_unassessed","not_a_story_decision","ASR_gap_not_silence",
               "unobserved_between_leaf_samples_unknown"]
        if s==0 or e==ev.duration or s<1000 or e>ev.duration-1000:
            flags.append("source_edge_proximity_censored")
        for k,v in missing.items():
            if v["union_missing_ms"]>0:flags.append(k+"_coverage_missing")
        options.append({"start_ms":s,"end_ms":e,"template":name,
                        "boundary_provenance":b,"evidence_ids":evidence_ids,
                        "contained_context_ids":ctx,"lane_context":counts,
                        "context_pointer":{"index_sha256":index_sha,"interval_ms":[s,e]},
                        "missingness":missing,"unknown_flags":flags,"role_status":"unassessed"})
    return {"candidate_id":group_id(source,rep,anchor["id"]),"anchor_id":anchor["id"],
            "anchor_span_ms":[anchor["start_ms"],anchor["end_ms"]],"lane":lane,"anchor_kind":anchor["kind"],
            "direct_evidence_ids":[anchor["id"]],"representative_span_ms":[rep["start_ms"],rep["end_ms"]],
            "representative_grid_span_ms":rep["grid_span_ms"],"representative_has_fixed30":rep["has_fixed30"],
            "representative_lane_features":rep["lane_features"],"menu":options,
            "worthiness":"not_assessed","semantic_identity":"not_assessed"}


def generate(index,index_sha,rules_sha):
    validate_index(index)
    timings={}
    t=perf_counter()
    ev=Evidence(index)
    anchors=[r for r in index["observations"] if anchor_ok(r)]
    all_anchors=AnchorIndex(anchors)
    anchors_by_lane={lane:AnchorIndex([r for r in anchors if r["modality"]==lane]) for lane in LANES}
    series,diag=feature_series(index)
    timings["features_and_index_seconds"]=perf_counter()-t
    t=perf_counter()
    raw,safe,dropped=lattice(index,ev,all_anchors)
    timings["geometry_and_snap_seconds"]=perf_counter()-t
    t=perf_counter()
    enrich(safe,series,anchors_by_lane)
    timings["prefix_pool_and_boundary_seconds"]=perf_counter()-t
    t=perf_counter()
    menus=MenuIndex(safe)
    arms={}
    groups={}
    for arm in ("fixed30_stratified","dense_pool_union","boundary_pair_union"):
        selection,stats=allocate(safe,index["duration_ms"],all_anchors,arm)
        ids=[]
        for lane,rep,aid in selection:
            c=candidate_group(index["source_id"],lane,rep,ev.rows[aid],ev,menus,index_sha)
            cid=c["candidate_id"]
            if cid in groups:require(c==groups[cid],"group identity collision")
            else:groups[cid]=c
            ids.append(cid)
        arms[arm]={**stats,"nomination_ids":ids}
    timings["allocation_and_menu_seconds"]=perf_counter()-t
    return {"schema":VERSION,"version":VERSION,"source_key":index["source_key"],
            "source_id":index["source_id"],"source_sha256":index["source_sha256"],"duration_ms":index["duration_ms"],
            "index_sha256":index_sha,"rules_sha256":rules_sha,"code_sha256":sha(__file__),
            "dependency_sha256":sha(DEPENDENCY),"budget_max":MAX_SCOUTS,"menu_cap":MAX_MENU,
            "duration_bounds_ms":[MIN_DUR,MAX_DUR],"grid_ms":GRID,
            "dense_raw_intervals":raw,"dense_safe_intervals":safe,"raw_candidates":list(groups.values()),"arms":arms,
            "counts":{"dense_geometry":len(raw),"dense_safe":len(safe),"dropped_mappings":dropped,
                      "unique_selected_groups":len(groups),"fixed30_safe_count":sum(r["has_fixed30"] for r in safe)},
            "feature_diagnostics":diag,"timings":timings,"scope":"development_temporal_interval_hypotheses_only",
            "final_story_claim":None}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--index",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();r=generate(read(a.index),sha(a.index),sha(PROTOCOL))
    with a.out.open("x",encoding="utf8") as f:json.dump(r,f,ensure_ascii=False,allow_nan=False,indent=2)
    print(json.dumps({"counts":r["counts"],"timings":r["timings"],"arms":r["arms"]},indent=2))

