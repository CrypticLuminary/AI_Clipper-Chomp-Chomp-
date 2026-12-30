"""R27 synthetic mechanical tests; no semantic quality claims or source data."""
from copy import deepcopy
import pytest

from tools.r27_dense_interval_pipeline import (rank_series,Prefix,AnchorIndex,feature_series,
    lattice,generate,allocate,MenuIndex,proximity,anchor_ok,MAX_MENU,MAX_SCOUTS,MIN_DUR,MAX_DUR)
from tools.r17_candidate_pipeline import Evidence

SHA="a"*64;IDX="b"*64;RULE="c"*64


def row(id,s,e,lane,kind,detail=None,salience=None):
    return {"id":id,"start_ms":s,"end_ms":e,"modality":lane,"kind":kind,
            "salience":salience,"confidence":None,"detail":detail or {}}


def index(rows,duration=60_000):
    return {"schema":"chomp-r17-index/1","source_key":"toy","source_id":"sha256:"+SHA,
            "source_sha256":SHA,"duration_ms":duration,"observations":rows,
            "missing":{"speech":[],"audio":[],"visual":[]}}


def toy(duration=60_000):
    rows=[]
    for t in range(0,duration,1000):
        n=t//1000
        rows.append(row("v"+str(n),t,t+1000,"visual","local_activity_proxy" if 8<=n%20<=12 else "static_proxy",
                        {"residual_changed_fraction":.1 if n%2 else .3,"raw_changed_fraction":.2}))
        # Old salience deliberately saturated; raw dynamics remain informative.
        rows.append(row("a"+str(n),t,t+1000,"audio","acoustic_dynamics",
                        {"delta_db_from_preceding_bin":float(n%10),"normalized_band_shape_l1_half_distance":float(n%7)/7},
                        salience=1.))
    for t in range(5000,duration-2000,5000):
        rows.append(row("s"+str(t),t,t+2000,"speech","asr_utterance",
                        {"words":[{"start_ms":t,"end_ms":t+400},{"start_ms":t+700,"end_ms":t+1100}]}))
    return index(rows,duration)


def test_tie_midranks_and_unknown_constant():
    x=rank_series([1,1,None,5,2])
    assert x==[pytest.approx(1/6),pytest.approx(1/6),None,1,pytest.approx(2/3)]
    assert rank_series([1,1,None,1])==[None]*4


def test_prefix_exact_fully_contained_bins_and_missing():
    p=Prefix([.1,None,.7,.4])
    score,frac,known=p.query(100,4000)
    assert score==pytest.approx(.55) and frac==pytest.approx(2/3) and known==2
    assert p.query(1000,2000)==(None,0.,0)
    assert p.change(2000,True)==pytest.approx(.45)
    assert p.change(0,True) is None


def test_feature_uses_raw_not_old_saturated_salience():
    idx=toy()
    a,d=feature_series(idx)
    q=deepcopy(idx)
    for r in q["observations"]:
        r["salience"]=-15
    b,e=feature_series(q)
    assert a==b and d==e
    assert len({x for x in a["audio"] if x is not None})>1
    assert d["speech"]["lane_known_bins"]<d["speech"]["full_source_bins"]


def test_raw_and_safe_inventory_source_bound_unique():
    idx=toy()
    ev=Evidence(idx);anchors=AnchorIndex([r for r in idx["observations"] if anchor_ok(r)])
    raw,safe,dropped=lattice(idx,ev,anchors)
    # 60-second grid, 6-45s intervals inclusive: for each duration d,
    # number of starts =61-d.
    assert len(raw)==sum(61-d for d in range(6,46))
    assert len(safe)<=len(raw)
    assert len({(r["start_ms"],r["end_ms"]) for r in safe})==len(safe)
    assert len(safe)+sum(dropped.values())==len(raw)
    for r in safe:
        s,e=r["start_ms"],r["end_ms"]
        assert 0<=s<e<=60_000 and MIN_DUR<=e-s<=MAX_DUR
        assert not ev.speech.interior(s) and not ev.speech.interior(e)
        assert anchors.nearest(s,e)
        assert ev.edge_times[ev.edge_times.index(s)]==s


def test_no_observed_anchor_means_no_safe_candidates_not_negative():
    idx=index([row("b",0,500,"visual","unknown_motion",{})],duration=8000)
    r=generate(idx,IDX,RULE)
    assert r["dense_raw_intervals"]
    assert not r["dense_safe_intervals"] and not r["raw_candidates"]
    assert all(a["nomination_count"]==0 and a["final_selection"]=="not_evaluated" for a in r["arms"].values())


def test_constant_lanes_not_forced_for_dense_scoring():
    idx=index([row("v"+str(t),t,t+1000,"visual","static_proxy",{},0) for t in range(0,40_000,1000)],duration=40_000)
    r=generate(idx,IDX,RULE)
    assert r["arms"]["dense_pool_union"]["nomination_count"]==0
    assert r["arms"]["boundary_pair_union"]["nomination_count"]==0
    assert r["arms"]["fixed30_stratified"]["nomination_count"]>0
    assert r["final_story_claim"] is None


def test_all_arms_menu_anchor_provenance_constraints_and_nms():
    idx=toy()
    r=generate(idx,IDX,RULE)
    byid={c["candidate_id"]:c for c in r["raw_candidates"]}
    assert r["schema"]=="chomp-r27-dense-candidates/1"
    assert set(r["arms"])=={"fixed30_stratified","dense_pool_union","boundary_pair_union"}
    for arm,d in r["arms"].items():
        assert d["nomination_count"]<=MAX_SCOUTS
        chosen=[byid[k] for k in d["nomination_ids"]]
        for i,a in enumerate(chosen):
            s,e=a["representative_span_ms"]
            assert a["menu"][0]["start_ms"]==s and a["menu"][0]["end_ms"]==e
            for b in chosen[:i]:
                x,y=b["representative_span_ms"]
                assert not proximity({"start_ms":s,"end_ms":e},{"start_ms":x,"end_ms":y})
            assert len(a["menu"])<=MAX_MENU and a["worthiness"]=="not_assessed"
            for m in a["menu"]:
                assert m["start_ms"]<=a["anchor_span_ms"][0]<a["anchor_span_ms"][1]<=m["end_ms"]
                assert MIN_DUR<=m["end_ms"]-m["start_ms"]<=MAX_DUR
                assert m["role_status"]=="unassessed"
                assert a["anchor_id"] in m["evidence_ids"]
            if arm=="fixed30_stratified":
                assert a["representative_has_fixed30"]
    assert r["final_story_claim"] is None


def test_independent_endpoint_arm_requires_positive_left_right():
    idx=toy()
    r=generate(idx,IDX,RULE)
    byid={c["candidate_id"]:c for c in r["raw_candidates"]}
    selected=[byid[k] for k in r["arms"]["boundary_pair_union"]["nomination_ids"]]
    assert selected
    for c in selected:
        f=c["representative_lane_features"][c["lane"]]
        assert f["onset"]>0 and f["offset"]>0
        assert f["pair_strength"]==pytest.approx(min(f["onset"],f["offset"]))
        assert f["observed_fraction"]>=.5


def test_duplicate_clock_boundary_and_exact_canonical_grid():
    idx=toy()
    ev=Evidence(idx)
    a=AnchorIndex([r for r in idx["observations"] if anchor_ok(r)])
    raw,safe,_=lattice(idx,ev,a)
    assert len({(x["start_ms"],x["end_ms"]) for x in raw})==len(raw)
    assert all(0<=x["grid_span_ms"][0]<x["grid_span_ms"][1]<=idx["duration_ms"] for x in safe)


def test_input_integrity_and_deterministic_arms():
    idx=toy()
    old=deepcopy(idx)
    a=generate(idx,IDX,RULE);b=generate({**idx,"observations":list(reversed(idx["observations"]))},IDX,RULE)
    assert idx==old
    assert a["dense_raw_intervals"]==b["dense_raw_intervals"]
    assert a["arms"]==b["arms"]
    assert a["raw_candidates"]==b["raw_candidates"]
    bad=deepcopy(idx);bad["source_id"]="wrong"
    with pytest.raises(ValueError):generate(bad,IDX,RULE)

