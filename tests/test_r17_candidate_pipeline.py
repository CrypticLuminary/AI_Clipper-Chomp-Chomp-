"""R17 synthetic allocation/menu integrity only; no semantic quality claims."""
from copy import deepcopy
import pytest
from tools.r17_candidate_pipeline import (
    Evidence, allocate, generate, raw_anchors, validate_index,
    proximity, MAX_MENU, MAX_SCOUTS, MIN_DUR, MAX_DUR,
)

SHA="a"*64
IDX_SHA="b"*64
RULE_SHA="c"*64


def row(id,s,e,lane,kind,salience=None,confidence=None):
    return {"id":id,"start_ms":s,"end_ms":e,"modality":lane,"kind":kind,
            "salience":salience,"confidence":confidence,"detail":{}}


def index(*rows,duration=60_000,missing=None):
    return {"schema":"chomp-r17-index/1","source_key":"toy",
            "source_id":"sha256:"+SHA,"source_sha256":SHA,"duration_ms":duration,
            "observations":list(rows),"missing":missing or {"speech":[],"audio":[],"visual":[]}}


def vision_grid(duration=60_000):
    return [row("v"+str(i),i,i+500,"visual","static_proxy",0.,.8)
            for i in range(0,duration,500)]


def test_raw_anchor_rule_bucket_and_optional_lanes():
    idx=index(row("s",100,300,"speech","asr_utterance"),
              row("p",200,500,"audio","acoustic_dynamics",.1),
              row("p2",600,900,"audio","acoustic_dynamics",.8),
              row("y",900,1200,"audio","yamnet_window",.999),
              row("u",900,1400,"visual","unknown_motion",None),
              row("v4",1000,1400,"visual","static_proxy",0.),
              row("v5",1500,2000,"visual","local_activity_proxy",.2))
    assert {r["id"] for r in raw_anchors(idx)}=={"s","p2","v5"}


def test_context_menu_source_provenance_and_bounds():
    a=row("s",28_000,30_000,"speech","asr_utterance")
    idx=index(a,*vision_grid())
    r=generate(idx,IDX_SHA,RULE_SHA)
    c=next(x for x in r["raw_candidates"] if x["anchor_id"]=="s")
    assert c["direct_evidence_ids"]==["s"]
    assert 1<=len(c["menu"])<=MAX_MENU
    assert len({(m["start_ms"],m["end_ms"]) for m in c["menu"]})==len(c["menu"])
    byid={r["id"]:r for r in idx["observations"]}
    for m in c["menu"]:
        s,e=m["start_ms"],m["end_ms"]
        assert 0<=s<=28_000<30_000<=e<=60_000
        assert MIN_DUR<=e-s<=MAX_DUR
        assert all(s<=byid[k]["start_ms"]<byid[k]["end_ms"]<=e for k in m["contained_context_ids"])
        assert byid[m["boundary_provenance"]["start"]["observation_id"]][m["boundary_provenance"]["start"]["field"]]==s
        assert byid[m["boundary_provenance"]["end"]["observation_id"]][m["boundary_provenance"]["end"]["field"]]==e
        assert len(m["evidence_ids"])<=9
        assert m["context_pointer"]["index_sha256"]==IDX_SHA
        assert m["role_status"]=="unassessed"
    assert c["worthiness"]=="not_assessed" and c["semantic_identity"]=="not_assessed"
    assert r["final_story_claim"] is None


def test_menu_wider_alternatives_not_shortest_only():
    a=row("s",29000,31000,"speech","asr_utterance")
    ev=Evidence(index(a,*vision_grid()))
    menu=ev.menus(a,IDX_SHA)
    assert {m["template"] for m in menu}=={"balanced_short","earlier_context","later_context","wide_context"}
    assert len({m["end_ms"]-m["start_ms"] for m in menu})>=3
    assert next(m for m in menu if m["template"]=="wide_context")["end_ms"]-next(m for m in menu if m["template"]=="wide_context")["start_ms"]>=39_000


def test_word_safe_actual_utterance_edges():
    # Overlapping speech intervals cause strict interior endpoints to be rejected.
    a=row("v",30_000,30_500,"visual","local_activity_proxy",.5)
    idx=index(a,row("s1",23500,26300,"speech","asr_utterance"),
              row("s2",25700,27500,"speech","asr_utterance"),
              row("s3",34800,39000,"speech","asr_utterance"),*vision_grid())
    ev=Evidence(idx)
    for m in ev.menus(a,IDX_SHA):
        assert not ev.speech.interior(m["start_ms"])
        assert not ev.speech.interior(m["end_ms"])


def test_no_fabricated_minimum_or_forced_clip():
    idx=index(row("a",30000,30250,"audio","acoustic_dynamics",1.))
    r=generate(idx,IDX_SHA,RULE_SHA)
    assert r["raw_candidates"][0]["menu"]==[]
    assert r["raw_candidates"][0]["status"]=="no_feasible_context_menu"
    assert all(a["nomination_count"]==0 and a["shortfall"]==8 for a in r["arms"].values())


def test_missingness_union_flanks_and_no_silence_inference():
    idx=index(row("s",1000,2000,"speech","asr_utterance"),*vision_grid(),
              missing={"speech":[{"start_ms":0,"end_ms":1000,"reason":"no_asr"},
                                 {"start_ms":2000,"end_ms":5000,"reason":"no_asr"},
                                 {"start_ms":4000,"end_ms":6000,"reason":"overlap"}],"audio":[],"visual":[]})
    ev=Evidence(idx)
    assert ev.missing_summary(500,5500)["speech"]["union_missing_ms"]==4000
    for m in ev.menus(idx["observations"][0],IDX_SHA):
        assert "source_edge_censored" in m["unknown_flags"]
        assert "ASR_gap_not_silence" in m["unknown_flags"]
        assert m["missingness"]["speech"]["union_missing_ms"]>0


def candidate(cid,at,lane,salience,menu=True):
    return {"candidate_id":cid,"anchor_span_ms":[at,at+500],"lane":lane,
            "salience":salience,"menu":[{"start_ms":at-1,"end_ms":at+6500}] if menu else []}


def test_allocation_union_preserves_independent_lanes():
    raw=[candidate("a"+str(k),k*4000,"audio",100-k) for k in range(1,10)]
    raw+= [candidate("v",42_000,"visual",.1),candidate("s",50_000,"speech",None)]
    arms=allocate(raw,60_000)
    assert arms["modality_union"]["lane_counts"]["speech"]==1
    assert arms["modality_union"]["lane_counts"]["visual"]==1
    assert arms["score_order"]["lane_counts"].get("speech",0)==0
    assert all(a["nomination_count"]<=MAX_SCOUTS for a in arms.values())


def test_proximity_skips_and_no_semantic_claim():
    raw=[candidate("a",5000,"audio",.9),candidate("b",5500,"visual",.99),
         candidate("c",10_000,"speech",None)]
    arms=allocate(raw,60_000)
    for a in arms.values():
        assert not {"a","b"}<=set(a["nomination_ids"])
        assert a["nomination_count"]<8
        assert a["final_selection"]=="not_evaluated"
    assert proximity(raw[0],raw[1])


def test_temporal_baseline_uses_only_its_stratum_and_no_fill():
    raw=[candidate("a",2000,"audio",100),candidate("b",3000,"speech",None),
         candidate("c",34_000,"visual",.01),candidate("infeasible",55_000,"audio",1.,False)]
    a=allocate(raw,64_000)["temporal_stratified"]
    assert a["nomination_count"]==2 and a["unfilled_strata"]
    assert "infeasible" not in a["nomination_ids"]


def test_invalid_identity_missing_bounds_scores_rejected():
    idx=index(row("a",1000,2000,"speech","asr_utterance"))
    for mutate in (lambda x:x.update(source_id="wrong"),
                   lambda x:x["observations"].append(deepcopy(x["observations"][0])),
                   lambda x:x["observations"][0].update(salience=float("nan")),
                   lambda x:x["observations"][0].update(start_ms=-1),
                   lambda x:x["missing"]["speech"].append({"start_ms":10,"end_ms":10,"reason":"x"})):
        q=deepcopy(idx);mutate(q)
        with pytest.raises(ValueError):validate_index(q)


def test_determinism_independent_order_and_input_not_mutated():
    idx=index(row("s",12_000,17_000,"speech","asr_utterance"),*vision_grid(30_000),duration=30_000)
    old=deepcopy(idx)
    a=generate(idx,IDX_SHA,RULE_SHA)
    b=generate({**idx,"observations":list(reversed(idx["observations"]))},IDX_SHA,RULE_SHA)
    assert idx==old
    assert a["raw_candidates"]==b["raw_candidates"]
    assert a["arms"]==b["arms"]


