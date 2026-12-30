"""R06 scheduling-only replay. Read numeric B timing/status fields, not content.

No inference, images, transcripts, model downloads, or production imports.
Observed sticky execution is a receipt; later 4B durations/outcomes are unknown
and explicitly simulated, not measured or inferred quality.
"""
import argparse
from dataclasses import dataclass, field, asdict
from datetime import datetime
import json
import math
from pathlib import Path
import re
from statistics import median


def parse_timing(log):
    rows=[]
    current=None
    for line in log.read_text(errors="replace").splitlines():
        stamp=re.match(r"(\d+)\.(\d+)\.(\d+)\.(\d+) ",line)
        if not stamp:
            continue
        a,b,c,d=map(int,stamp.groups())
        t=a*60+b+c/1000+d/1_000_000
        if re.search(r"slot launch_slot_.*processing task, is_child = 0",line):
            current={"launch":t}
            rows.append(current)
        total=re.search(r"total time\s*=\s*([\d.]+) ms /",line)
        if total and current is not None:
            current["eval"]=float(total[1])/1000
        if "release:" in line and "stop processing:" in line and current is not None:
            current["release"]=t
    return rows


def quantiles(values):
    values=sorted(values)
    if not values:
        raise ValueError("Timing sample missing")
    return {"n":len(values),"first":None,"p50":median(values),
            "p90":values[math.ceil(.9*len(values))-1],"min":values[0],"max":values[-1]}


def observed(run):
    job=next((run/"jobs").iterdir())
    state=json.loads((job/"state.json").read_text(encoding="utf-8"))
    events={e["stage"]:datetime.fromisoformat(e["at"]) for e in state["events"]}
    manifest=Path(state["manifest"])
    m=json.loads(manifest.read_text(encoding="utf-8"))
    req=m["requirements"]
    counts=state["count_result"]
    reasoning=json.loads((manifest.parent/"evolution_evidence.json").read_text(encoding="utf-8"))["reasoning"]
    four=parse_timing(job/"local-editor-4b-cuda.log")
    nine=parse_timing(job/"local-editor-9b-cuda.log")
    assert len(four)==2 and len(nine)==35 and "eval" not in nine[-1]
    complete=nine[:-1]
    assert len(complete)==34 and all("eval" in r and "release" in r for r in complete)
    scene_gaps=[nine[i]["launch"]-nine[i-1]["release"] for i in range(2,len(nine),2)]
    judge_gaps=[complete[i]["launch"]-complete[i-1]["release"] for i in range(1,len(complete),2)]
    scouts=[r["eval"] for r in complete[::2]]
    judges=[r["eval"] for r in complete[1::2]]
    origin=events["finding_stories"]
    switch=(events["switching_to_9b"]-origin).total_seconds()
    deadline=(events["optimizing_boundaries"]-origin).total_seconds()
    # Final timeout release and end stage are close in wall time; align relative
    # model log clock to approximate switch->first request. Not a direct timer.
    switch_cold=deadline-switch-nine[-1]["release"]+nine[0]["launch"]
    result={"scene_count":counts["scenes_total"],"calls_cap":req["effective_reasoning_calls"],
            "reasoning_cap_s":req["reasoning_seconds"],"observed_reasoning_wall_s":deadline,
            "source_duration_ms":m["duration_ms"],"observed_job_wall_s":(datetime.fromisoformat(state["updated_at"])-datetime.fromisoformat(state["created_at"])).total_seconds(),
            "observed_calls":counts["model_calls"],"observed_judged":counts["scenes_seen"],
            "observed_scout_attempted":len(reasoning["packets"]),
            "observed_4b_completed":len(four),"observed_9b_completed":len(complete),
            "observed_timeout_9b":1,"observed_requested":counts["requested"],"observed_produced":counts["produced"],
            "observed_first_scene_4b_nominated":bool(reasoning["packets"][0]["first_attempt"]["events"]),
            "observed_first_scene_4b_explicit_reject":all(o.get("status")=="reject" for o in reasoning["packets"][0]["first_attempt"]["outcomes"].values()),
            "observed_switch_elapsed_s":switch,"switch_cold_proxy_s":switch_cold,
            "4b_cold_s":(events["running_story_editor"]-events["verifying_model"]).total_seconds(),
            "4b_first_scene_prep_s":(events["verifying_model"]-origin).total_seconds(),
            "4b_first_scout_s":four[0]["eval"],"4b_first_judge_s":four[1]["eval"],
            "4b_first_judge_gap_s":four[1]["launch"]-four[0]["release"],
            "9b_scout":quantiles(scouts),"9b_judge":quantiles(judges),
            "scene_prep_proxy":quantiles(scene_gaps),"judge_prep_proxy":quantiles(judge_gaps)}
    result["9b_scout"]["first"]=scouts[0]
    result["9b_judge"]["first"]=judges[0]
    assert result["observed_first_scene_4b_nominated"] and result["observed_first_scene_4b_explicit_reject"]
    return result


@dataclass
class Budget:
    calls_cap:int
    wall_cap:float
    calls:int=0
    elapsed:float=0.
    timeouts:int=0
    records:list=field(default_factory=list)

    def prep(self,seconds,cutoff):
        ceiling=min(cutoff,self.wall_cap)
        if self.elapsed>=ceiling:
            return False
        if self.elapsed+seconds>=ceiling:
            self.elapsed=ceiling
            return False
        self.elapsed+=seconds
        return True

    def call(self,seconds,cutoff,scene,role):
        ceiling=min(cutoff,self.wall_cap)
        if self.calls>=self.calls_cap or self.elapsed>=ceiling:
            return None
        self.calls+=1
        start=self.elapsed
        completed=self.elapsed+seconds<=ceiling
        self.elapsed=min(ceiling,self.elapsed+seconds)
        self.records.append(dict(scene=scene,role=role,completed=completed,seconds=round(self.elapsed-start,3)))
        if not completed:
            self.timeouts+=1
        return completed


def breadth_order(n):
    """Midpoint breadth-first: label-blind coverage across the full timeline."""
    spans=[(0,n)]
    out=[]
    while spans:
        a,b=spans.pop(0)
        if a>=b:
            continue
        mid=(a+b-1)//2
        out.append(mid)
        spans.extend(((a,mid),(mid+1,b)))
    return out


def spaced_subset(values,fraction):
    """Exactly floor(n*f) deterministic evenly spaced memberships."""
    return {v for i,v in enumerate(values) if math.floor((i+1)*fraction)>math.floor(i*fraction)}


def regions(indices,n):
    return sorted({min(3,4*i//n) for i in indices})


def summary(b,n,scouts,judged,escalated,nominated,switch):
    attempts={r["scene"] for r in b.records if "scout" in r["role"]}
    return dict(calls_used=b.calls,elapsed_s=round(b.elapsed,3),timeouts=b.timeouts,
                scout_attempted=len(attempts),scout_completed=len(scouts),scout_regions=regions(scouts,n),
                nominated_scenes=len(nominated),judged_scenes=len(judged),
                judged_regions=regions(judged,n),unjudged_nominated=len(set(nominated)-set(judged)),
                escalated_scenes=len(escalated),escalated_completed=sum(r["completed"] for r in b.records if r["role"]=="9b_judge" and r["scene"] in escalated),
                switches=switch,records=b.records)


def timing_for(obs,profile,multiplier):
    """Later 4B per-role times are UNKNOWN. Explicit scaling hypothesis only."""
    if profile not in ("p50","p90") or multiplier<=0:
        raise ValueError("Invalid scenario")
    s9=obs["9b_scout"][profile]
    j9=obs["9b_judge"][profile]
    return dict(four_scout=obs["4b_first_scout_s"]*s9/obs["9b_scout"]["first"]*multiplier,
                four_judge=obs["4b_first_judge_s"]*j9/obs["9b_judge"]["first"]*multiplier,
                nine_scout=s9,nine_judge=j9,
                scene_prep=obs["scene_prep_proxy"][profile],
                four_judge_prep=max(obs["4b_first_judge_gap_s"],obs["judge_prep_proxy"][profile]),
                nine_judge_prep=obs["judge_prep_proxy"][profile],
                first_prep=obs["4b_first_scene_prep_s"],cold=obs["4b_cold_s"],
                switch_cold=max(0,obs["switch_cold_proxy_s"]))


def sticky(obs,timing):
    """Model the observed sticky policy: all later 9B scouts assumed to nominate.

    The observed run itself is reported separately; this is the p50/p90
    scenario, not a reconstruction of later unobserved scenes.
    """
    n=obs["scene_count"]
    b=Budget(obs["calls_cap"],obs["reasoning_cap_s"])
    cap=b.wall_cap
    scouts=set(); judged=set(); nominated=set()
    b.prep(timing["cold"]+timing["first_prep"],cap)
    if b.call(obs["4b_first_scout_s"],cap,0,"4b_scout"):
        scouts.add(0); nominated.add(0)
    if b.prep(obs["4b_first_judge_gap_s"],cap) and b.call(obs["4b_first_judge_s"],cap,0,"4b_judge"):
        judged.add(0)
    # Align measured first-pair overhead where the switch was actually observed.
    b.prep(max(0,obs["observed_switch_elapsed_s"]-b.elapsed),cap)
    switched=int(b.prep(timing["switch_cold"],cap))
    if switched:
        for i in range(n):
            if i and not b.prep(timing["scene_prep"],cap):
                break
            if not b.call(timing["nine_scout"],cap,i,"9b_scout"):
                break
            scouts.add(i); nominated.add(i)
            if not b.prep(timing["nine_judge_prep"],cap) or not b.call(timing["nine_judge"],cap,i,"9b_judge"):
                break
            judged.add(i)
    # R06 escalation metric reserved for bounded retry queue; sticky switch
    # makes 9B the main policy, count its calls separately in records.
    return summary(b,n,scouts,judged,set(),nominated,switched)


def staged(obs,timing,nomination_fraction,uncertain_fraction):
    n=obs["scene_count"]
    order=breadth_order(n)
    b=Budget(obs["calls_cap"],obs["reasoning_cap_s"])
    cap=b.wall_cap
    scout_deadline=.55*cap
    judge_deadline=.80*cap
    scouts=[]; judged=[]; nominated=[]; escalated=set()
    # First observed scene had a valid scout nomination and explicit judge
    # rejection. Other scenes' 4B nomination/uncertainty are hypotheses.
    want=spaced_subset([i for i in order if i!=0],nomination_fraction)|{0}
    if b.prep(timing["cold"],scout_deadline):
        for i in order[:min(n,b.calls_cap//2)]:
            if not b.prep(timing["scene_prep"],scout_deadline):
                break
            done=b.call(timing["four_scout"],scout_deadline,i,"4b_scout")
            if not done:
                break
            scouts.append(i)
            if i in want:
                nominated.append(i)
    # Unknown uncertain membership expressed as scenario fraction. Explicit
    # rejection from scene 0 is NEVER promoted.
    uncertain=spaced_subset([i for i in nominated if i!=0],uncertain_fraction)
    cursor=0
    def judge_until(cutoff,target=None):
        nonlocal cursor
        while cursor<len(nominated) and b.calls<b.calls_cap and (target is None or len(judged)<target):
            i=nominated[cursor]
            if not b.prep(timing["four_judge_prep"],cutoff):
                return
            done=b.call(timing["four_judge"],cutoff,i,"4b_judge")
            if done is None:
                return
            cursor+=1
            if not done:
                return
            judged.append(i)
    judge_until(judge_deadline)
    # Maintain baseline judged breadth where nominations permit; don't sacrifice
    # that coverage for escalation. Use full remaining 4B capacity if necessary.
    minimum=min(obs["observed_judged"],len(nominated))
    if len(judged)<minimum:
        judge_until(cap,minimum)
    eligible=[i for i in judged if i in uncertain]
    switched=0
    if len(judged)>=minimum and eligible and b.calls<b.calls_cap and b.elapsed+timing["switch_cold"]<cap:
        switched=int(b.prep(timing["switch_cold"],cap))
        if switched:
            for i in eligible[:4]:
                if b.calls>=b.calls_cap:
                    break
                if not b.prep(timing["nine_judge_prep"],cap):
                    break
                done=b.call(timing["nine_judge"],cap,i,"9b_judge")
                if done is None:
                    break
                escalated.add(i)
                if not done:
                    break
    else:
        # No justified escalation: remaining capacity may judge further
        # 4B nominations, never invent new cut candidates.
        judge_until(cap)
    return summary(b,n,scouts,judged,escalated,nominated,switched)


def compact(result):
    return {k:v for k,v in result.items() if k!="records"}


def run_replay(obs):
    all_scenarios=[]
    sticky_cases={}
    for profile in ("p50","p90"):
        sticky_cases[profile]=compact(sticky(obs,timing_for(obs,profile,1)))
        for mult in (1.,1.5,2.):
            for nominations in (0.,.25,.5,1.):
                for uncertain in (0.,.25,1.):
                    timing=timing_for(obs,profile,mult)
                    r=staged(obs,timing,nominations,uncertain)
                    all_scenarios.append(dict(profile=profile,four_b_multiplier=mult,
                                              nomination_fraction=nominations,uncertain_fraction=uncertain,
                                              timing_s=timing,**compact(r)))
    return dict(observed=obs,sticky_sensitivity=sticky_cases,staged_scenarios=all_scenarios,
                note="Scheduling counts only. No hypothesis about accepted clips or later 4B quality.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",type=Path,default=Path("outputs/user-acceptance-20261229-B"))
    args=p.parse_args()
    print(json.dumps(run_replay(observed(args.run)),indent=2))
