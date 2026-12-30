"""R49 research-only label-blind backward payoff-anchor proposal geometry on exact R17 indexes.
No new media decode/model/labels, no ranker or selected clips. Compare equal-budget geometric uniform.
"""
from __future__ import annotations
import argparse,bisect,hashlib,json,math,statistics,time,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/"outputs/r17-evidence";OUT=ROOT/"outputs/r49-payoff-anchor-geometry-20261230"
BASE_FREEZE="1e1385c36d80902a08efff3d4455a2ca1fea47e402ac98f2a5c168e1706f4"
DENSE_FREEZE="755c0b590e7f3cc3f1ed1ffb9e319865a09ff9a1bd387f6ac4103b8969501d8f"
START_OFFSETS=(6000,12000,18000,24000,36000)
END_OFFSETS=(1000,2000,4000,6000,8000)
ROUTES=("speech_end","audio_energy","visual_local","speech_adjacent","audio_band","visual_cut","speech_end","audio_joint","visual_local","speech_adjacent")
MIN_SEPARATION=12000;SNAP_RADIUS=2500
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def seal(p,x):Path(p).write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf8")
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def disk():
    f=shutil.disk_usage(ROOT).free;require(f>=8*1024**3,"disk floor");return f
def prepare_index(path,expected_sha,key):
    require(sha(path)==expected_sha,"R17 index changed");x=read(path)
    require(x["schema"]=="chomp-r17-index/1" and x["source_key"]==key and x["source_id"]=="sha256:"+x["source_sha256"],"source identity mismatch")
    d=x["duration_ms"];require(type(d) is int and d>0,"invalid duration")
    seen=set();obs=x["observations"]
    for r in obs:
        i=r["id"];a,b=r["start_ms"],r["end_ms"]
        require(type(i) is str and i not in seen and r["modality"] in ("speech","audio","visual") and type(a) is int and type(b) is int and 0<=a<b<=d,"invalid R17 observation")
        seen.add(i)
    # Verify independent lane SHA and same source identity from sealed index; no source media decode.
    for lane,meta in x["lanes"].items():
        p=BASE/f"{key}-{lane}.json";require(sha(p)==meta["sha256"],"lane hash mismatch")
        z=read(p);require(z["source_id"]==x["source_id"] and z["source_sha256"]==x["source_sha256"] and z["duration_ms"]==d and z["modality"]==lane,"lane clock/identity mismatch")
        require({r["id"] for r in z["observations"]}=={r["id"] for r in obs if r["modality"]==lane},"lane/index membership mismatch")
    return x
def percentiles(values):
    """Empirical average-tie percentile; no clipping, no calibrated probability."""
    if not values:return {}
    a=sorted(values,key=lambda x:(x[1],x[0]));n=len(a);out={};j=0
    while j<n:
        k=j+1
        while k<n and a[k][1]==a[j][1]:k+=1
        mid=(j+k-1)/2
        for i in range(j,k):out[a[i][0]]=mid/(n-1) if n>1 else .5
        j=k
    return out
def build_routes(x):
    obs=x["observations"];routes={k:[] for k in dict.fromkeys(ROUTES)}
    speech=sorted((r for r in obs if r["kind"]=="asr_utterance"),key=lambda r:(r["start_ms"],r["end_ms"],r["id"]))
    def row(r,route,score,features,evidence_ids=None):
        return {"route":route,"lane":r["modality"],"anchor_ms":r["end_ms"],"anchor_start_ms":r["start_ms"],"anchor_end_ms":r["end_ms"],
                "anchor_observation_id":r["id"],"evidence_ids":evidence_ids or [r["id"]],"score_key":list(score),"raw_features":features,
                "observed_anchor":True,"kind":r["kind"],"semantics":"scouting proxy, not observed payoff"}
    for i,r in enumerate(speech):
        prev=speech[i-1] if i else None;nxt=speech[i+1] if i+1<len(speech) else None
        dur=r["end_ms"]-r["start_ms"];sid=r["detail"].get("speaker_id")
        # Following timestamp gap is observation spacing, NOT silence or reaction label.
        if nxt:
            gap=nxt["start_ms"]-r["end_ms"];other=nxt["detail"].get("speaker_id")
            changed=int(sid is not None and other is not None and sid!=other)
            if 0<gap<=8000:
                routes["speech_end"].append(row(r,"speech_end",(changed,min(gap,4000),dur),{"after_observed_ASR_gap_ms":gap,"known_speaker_changed":bool(changed)},[r["id"],nxt["id"]]))
        if prev:
            gap=r["start_ms"]-prev["end_ms"];other=prev["detail"].get("speaker_id")
            changed=int(sid is not None and other is not None and sid!=other)
            if 0<=gap<=1500 and 600<=dur<=6000:
                routes["speech_adjacent"].append(row(r,"speech_adjacent",(changed,-gap,-dur),{"prior_observed_ASR_gap_ms":gap,"utterance_duration_ms":dur,"known_speaker_changed":bool(changed)},[prev["id"],r["id"]]))
    aud=[]
    for r in obs:
        if r["kind"]!="acoustic_dynamics":continue
        z=r["detail"];en=z.get("delta_db_from_preceding_bin");bd=z.get("normalized_band_shape_l1_half_distance")
        if z.get("partial_bin") or z.get("near_zero_amplitude") or not finite(en) or not finite(bd):continue
        aud.append((r,abs(en),bd))
    ep=percentiles([(r["id"],a) for r,a,b in aud]);bp=percentiles([(r["id"],b) for r,a,b in aud])
    for r,a,b in aud:
        features={"abs_raw_delta_db":a,"raw_band_shape_half_L1":b,"within_source_energy_percentile":ep[r["id"]],"within_source_band_percentile":bp[r["id"]]}
        for name,score in (("audio_energy",(ep[r["id"]],a)),("audio_band",(bp[r["id"]],b)),("audio_joint",((ep[r["id"]]+bp[r["id"]])/2,max(ep[r["id"]],bp[r["id"]])))):
            routes[name].append(row(r,name,score,features))
    for r in obs:
        z=r["detail"]
        if r["kind"]=="local_activity_proxy" and finite(z.get("residual_changed_fraction")) and z.get("residual_changed_fraction")>0:
            routes["visual_local"].append(row(r,"visual_local",(z["residual_changed_fraction"],),{"raw_residual_changed_fraction":z["residual_changed_fraction"],
                    "to_source_pts":z.get("to_pts"),"to_source_ms":z.get("to_source_ms"),"to_pixel_sha256":z.get("to_pixel_sha256")}))
        elif r["kind"]=="shot_discontinuity_proxy" and finite(z.get("histogram_distance")):
            routes["visual_cut"].append(row(r,"visual_cut",(z["histogram_distance"],),{"raw_histogram_distance":z["histogram_distance"],
                    "to_source_pts":z.get("to_pts"),"to_source_ms":z.get("to_source_ms"),"to_pixel_sha256":z.get("to_pixel_sha256")}))
    for name,rows in routes.items():rows.sort(key=lambda r:(tuple(-v for v in r["score_key"]),r["anchor_ms"],r["anchor_observation_id"]))
    return routes
def endpoint_index(x):
    endpoints={}
    for r in x["observations"]:
        if r["kind"] not in ("asr_utterance","acoustic_dynamics","local_activity_proxy","shot_discontinuity_proxy","camera_motion_proxy","static_proxy","illumination_change_proxy"):continue
        if r["kind"]=="acoustic_dynamics" and r["detail"].get("partial_bin"):continue
        for q,edge in ((r["start_ms"],"start"),(r["end_ms"],"end")):endpoints.setdefault(q,[]).append((r["id"],edge))
    speech=[(r["start_ms"],r["end_ms"]) for r in x["observations"] if r["kind"]=="asr_utterance"]
    # Unknown/uncovered intervals not proof of silence. Endpoint safety means only no archived utterance crossing.
    safe={q:sorted(v) for q,v in endpoints.items() if not any(a<q<b for a,b in speech)}
    return safe,speech
def raw_menu(anchor,d,speech):
    t=anchor["anchor_ms"];aa=anchor["anchor_start_ms"];bb=anchor["anchor_end_ms"];out=[]
    for left in START_OFFSETS:
        for right in END_OFFSETS:
            a,b=t-left,t+right
            if 0<=a<=aa<=bb<=b<=d and 6000<=b-a<=45000:
                out.append({"start_ms":a,"end_ms":b,"desired_start_offset_ms":-left,"desired_end_offset_ms":right,
                            "archive_utterance_crossed_at_start":any(s<a<e for s,e in speech),"archive_utterance_crossed_at_end":any(s<b<e for s,e in speech)})
    return out
def safe_menu(anchor,d,by_end):
    t=anchor["anchor_ms"];aa=anchor["anchor_start_ms"];bb=anchor["anchor_end_ms"];pts=sorted(by_end)
    def choose(desired,side):
        if not 0<=desired<=d:return None
        l=bisect.bisect_left(pts,desired-SNAP_RADIUS);h=bisect.bisect_right(pts,desired+SNAP_RADIUS)
        choices=[q for q in pts[l:h] if (q<=aa if side=="start" else q>=bb)]
        if not choices:return None
        q=min(choices,key=lambda i:(abs(i-desired),i))
        return q,desired,by_end[q][0]
    left=[choose(t-k,"start") for k in START_OFFSETS];right=[choose(t+k,"end") for k in END_OFFSETS]
    out={}
    for l in left:
        for r in right:
            if l is None or r is None:continue
            a,da,pa=l;b,db,pb=r
            if not 0<=a<=aa<=bb<=b<=d or not 6000<=b-a<=45000:continue
            key=(a,b)
            q={"start_ms":a,"end_ms":b,"desired_start_ms":da,"desired_end_ms":db,"start_ref":{"observation_id":pa[0],"edge":pa[1]},"end_ref":{"observation_id":pb[0],"edge":pb[1]},"archive_utterance_safe_only":True}
            if key not in out or abs(a-da)+abs(b-db)<abs(a-out[key]["desired_start_ms"])+abs(b-out[key]["desired_end_ms"]):out[key]=q
    return list(out.values())
def select(x):
    d=x["duration_ms"];routes=build_routes(x);safe,speech=endpoint_index(x);picked=[];skips={k:{"too_close":0,"no_geometry":0} for k in routes};miss=[]
    for slot,name in enumerate(ROUTES):
        chosen=None
        for r in routes[name]:
            if any(abs(r["anchor_ms"]-p["anchor_ms"])<MIN_SEPARATION for p in picked):skips[name]["too_close"]+=1;continue
            g=raw_menu(r,d,speech)
            if not g:skips[name]["no_geometry"]+=1;continue
            chosen={**r,"id":f"P{slot+1:02}","slot":slot+1,"geometry_menu":g,"safe_menu":safe_menu(r,d,safe)};break
        if chosen:picked.append(chosen)
        else:miss.append({"slot":slot+1,"route":name,"reason":"no available distinct feasible anchor, no cross-route backfill"})
    n=len(picked);uniform=[]
    for i in range(n):
        t=(2*i+1)*d//(2*n)
        q={"id":f"U{i+1:02}","route":"uniform","lane":None,"anchor_ms":t,"anchor_start_ms":t,"anchor_end_ms":t,
           "anchor_observation_id":None,"evidence_ids":[],"observed_anchor":False,"semantics":"geometric control point, not evidence"}
        uniform.append({**q,"geometry_menu":raw_menu(q,d,speech),"safe_menu":safe_menu(q,d,safe)})
    require(len(picked)==len(uniform)<=10,"budget mismatch")
    def stats(rows):
        return {"anchors":len(rows),"raw_menus":sum(len(r["geometry_menu"]) for r in rows),"unique_raw_intervals":len({(m["start_ms"],m["end_ms"]) for r in rows for m in r["geometry_menu"]}),
            "safe_menus":sum(len(r["safe_menu"]) for r in rows),"unique_safe_intervals":len({(m["start_ms"],m["end_ms"]) for r in rows for m in r["safe_menu"]}),
            "raw_inside_asr_crossing":sum(m["archive_utterance_crossed_at_start"] or m["archive_utterance_crossed_at_end"] for r in rows for m in r["geometry_menu"]),
            "anchor_no_safe_menu":sum(not r["safe_menu"] for r in rows)}
    return {"source_key":x["source_key"],"source_id":x["source_id"],"source_sha256":x["source_sha256"],"duration_ms":d,
            "route_candidate_counts":{k:len(v) for k,v in routes.items()},"route_skip_attempts":skips,"missing_slots":miss,
            "availability":{k:{"observations":v["observation_count"],"missing":v["missing_count"],"sha256":v["sha256"]} for k,v in x["lanes"].items()},
            "arms":{"payoff_anchors":picked,"uniform_anchors":uniform},"stats":{"payoff_anchors":stats(picked),"uniform_anchors":stats(uniform)}}
def run():
    disk();require(sha(BASE/"candidate-freeze.json")==BASE_FREEZE,"R17 freeze changed")
    require(sha(ROOT/"outputs/r27-dense-interval-20261230/candidate-freeze.json")==DENSE_FREEZE,"R27 oracle freeze changed")
    OUT.mkdir(exist_ok=False);m=read(BASE/"candidate-freeze.json");rows=[];inputs=[];t=time.perf_counter()
    for r in m["sources"]:
        start=time.perf_counter();x=prepare_index(Path(r["index_path"]),r["index_sha256"],r["key"])
        q=select(x);q["index_sha256"]=r["index_sha256"];q["wall_seconds"]=time.perf_counter()-start
        rows.append(q);inputs.append({"key":r["key"],"index_path":r["index_path"],"index_sha256":r["index_sha256"],"source_sha256":x["source_sha256"],"lane_hashes":{k:v["sha256"] for k,v in x["lanes"].items()}})
    data={"schema":"chomp-r49-payoff-anchor-geometry/1","primary_arm":"payoff_anchors","primary_menu":"geometry_menu","secondary_menu":"safe_menu",
          "sources":rows,"wall_seconds":time.perf_counter()-t,"labels_read":False,"no_model_calls":True}
    seal(OUT/"proposals.json",data)
    manifest={"schema":"chomp-r49-freeze/1","protocol_sha256":sha(ROOT/"docs/r49-payoff-anchor-protocol.md"),"script_sha256":sha(Path(__file__)),
       "r17_freeze_sha256":BASE_FREEZE,"r27_dense_oracle_freeze_sha256":DENSE_FREEZE,"inputs":inputs,"proposal_sha256":sha(OUT/"proposals.json"),
       "primary_arm":"payoff_anchors","primary_menu":"geometry_menu","secondary_menu":"safe_menu","labels_read":False,
       "anchor_slots":ROUTES,"min_separation_ms":MIN_SEPARATION,"starts_ms":START_OFFSETS,"ends_ms":END_OFFSETS,"snap_radius_ms":SNAP_RADIUS,"disk_free":disk()}
    seal(OUT/"producer-freeze.json",manifest)
    print(json.dumps({"freeze_sha256":sha(OUT/"producer-freeze.json"),"proposal_sha256":manifest["proposal_sha256"],"wall_seconds":data["wall_seconds"],
        "sources":[{"key":x["source_key"],"stats":x["stats"],"routes":[a["route"] for a in x["arms"]["payoff_anchors"]],"missing_slots":x["missing_slots"]} for x in rows]},indent=2))
if __name__=="__main__":run()

