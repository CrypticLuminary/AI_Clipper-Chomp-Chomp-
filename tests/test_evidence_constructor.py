"""Pure constructor controls; no semantic, media or model claims."""
from fractions import Fraction
import json

import pytest

from chomp.evidence_constructor import AnchorSeed, construct_candidates
from chomp.evidence_index import EvidenceIndex, EvidenceObservation


SOURCE = "sha256:" + "a"*64


def obs(i, lane, start, end=None):
    return EvidenceObservation(i, lane, "reported_utterance" if lane == "speech" else "sample_point",
                               Fraction(start), Fraction(start if end is None else end), "{}")


def index(rows, source=SOURCE, scope=(0, 60000)):
    return EvidenceIndex(source, scope, tuple(sorted(rows, key=lambda r:(r.start, r.end, r.id))),
                         json.dumps({"visual":{"state":"sampled_points_only"},
                                     "speech":{"state":"reported_segments_only"},
                                     "audio":{"state":"not_acquired"}}))


def fixture():
    return index([obs("f"+str(i), "visual", i*1000) for i in range(0, 60, 2)] +
                 [obs("s_setup", "speech", 8000, 11000),
                  obs("s_payoff", "speech", 22000, 24000),
                  obs("s_next", "speech", 26000, 29000),
                  obs("fraction", "visual", Fraction(72100,3))])


def options(plan):
    return tuple(c for seed in plan.seeds for c in seed.candidates)


def assert_edge(index, edge):
    if edge.ref is None:
        assert edge.kind in ("scope_start", "scope_end")
        return
    row = next(r for r in index.observations if r.id == edge.ref)
    from math import ceil, floor
    expected = (floor(row.start) if edge.kind.endswith("start")
                else floor(row.end)+1 if row.point else ceil(row.end))
    assert edge.ms == expected


def test_geometry_and_source_binding_and_determinism():
    ix = fixture()
    a = construct_candidates(ix)
    assert a.as_dict() == construct_candidates(ix).as_dict()
    assert 0 < len(a.seeds) <= 8 and options(a)
    for c in options(a):
        assert c.source_id == SOURCE and c.disposition == "geometry_only" and c.closure == "unknown"
        assert 6000 <= c.end_ms-c.start_ms <= 45000
        assert 0 <= c.start_ms < c.end_ms <= 60000
        assert_edge(ix, c.start_edge)
        assert_edge(ix, c.end_edge)
        for edge in (c.start_edge,c.end_edge):
            count=sum(o.modality=="speech" and o.start<edge.ms<o.end for o in ix.observations)
            assert edge.crossing_count == count
            assert (edge.seam_status=="inside_estimated_speech")==bool(count)
        assert (c.seam_status=="inside_estimated_speech")==bool(c.start_edge.crossing_count or c.end_edge.crossing_count)
        for group in c.contained_group_ids:
            assert group
            for oid in group:
                o = next(r for r in ix.observations if r.id == oid)
                assert c.start_ms <= o.start
                assert o.end < c.end_ms if o.point else o.end <= c.end_ms
    assert a.as_dict()["coverage"]["quietness"] == "unknown"
    assert "uniform_coverage" in a.as_dict()["coverage"]["selected_routes"]
    assert set(a.as_dict()["coverage"]["selected_routes"]) >= {"speech_cue", "visual_cue"}
    assert a.as_dict()["coverage"]["index"]["audio"]["state"] == "not_acquired"
    assert all(len(r.candidates) <= 4 for r in a.seeds)
    assert len({c.id for c in options(a)}) == len(options(a))
    other = construct_candidates(index(ix.observations, "sha256:"+"b"*64))
    assert a.source_index_sha256 != other.source_index_sha256
    assert not ({c.id for c in options(a)} & {c.id for c in options(other)})


def test_anchor_group_or_and_and_optional_unknown():
    ix = fixture()
    seed = AnchorSeed("s_payoff", "declared_cue", (("missing_alt", "s_setup"),),
                      ("s_next", "no_such_id", "f58"))
    res = construct_candidates(ix, seeds=(seed,)).seeds[0]
    assert res.candidates
    for c in res.candidates:
        assert c.contained_group_ids == (("s_payoff",), ("s_setup",))
        assert "no_such_id" in c.optional_unknown_ids
        assert "f58" in c.optional_outside_ids
        assert c.required_groups[1] == ("missing_alt", "s_setup")
        assert c.closure == "unknown"
    assert construct_candidates(ix, seeds=(AnchorSeed("s_payoff","cue",(("missing",),)),)).seeds[0].status == "unavailable_required_reference"
    assert construct_candidates(ix, seeds=(AnchorSeed("missing","cue"),)).seeds[0].status == "unavailable_required_reference"


def test_a_bad_required_seed_does_not_invalidate_sibling():
    ix = fixture()
    result = construct_candidates(ix, seeds=(AnchorSeed("s_payoff","cue",(("missing",),)),
                                             AnchorSeed("f30","cue")))
    assert not result.seeds[0].candidates
    assert result.seeds[1].candidates


def test_fractional_point_never_excluded_and_context_not_causality():
    ix = fixture()
    plan = construct_candidates(ix, seeds=(AnchorSeed("fraction","visual_cue"),))
    assert options(plan)
    for c in options(plan):
        assert c.start_ms <= Fraction(72100,3) < c.end_ms
        assert c.closure == "unknown"
        assert set(c.context_before_ids).isdisjoint(c.context_after_ids)


def test_empty_and_all_speech_gap_not_silence():
    ix = index([])
    plan = construct_candidates(ix)
    assert not plan.seeds
    assert plan.as_dict()["coverage"]["quietness"] == "unknown"
    assert plan.as_dict()["coverage"]["missing_or_unsampled_is_unknown"] is True
    assert construct_candidates(ix, seeds=(AnchorSeed("absent","cue"),)).seeds[0].status == "unavailable_required_reference"


def test_subscope_protects_asr_crossing_boundary():
    ix=index([obs("cross","speech",5000,12000)] +
             [obs("f"+str(i),"visual",i*1000) for i in range(8,34,2)])
    out=construct_candidates(ix,scope_ms=(8000,33000),seeds=(AnchorSeed("f20","cue"),))
    assert options(out)
    for c in options(out):
        assert 8000 <= c.start_ms < c.end_ms <=33000
        assert (c.start_edge.seam_status=="inside_estimated_speech")==bool(c.start_ms<12000)
        assert "cross" not in c.contained_group_ids[0]


def test_no_menu_when_duration_unavailable():
    ix=index([obs("a", "visual", 2000)],scope=(0,5000))
    out=construct_candidates(ix,seeds=(AnchorSeed("a","cue"),))
    assert out.seeds[0].status == "scope_too_short"
    assert not options(out)


@pytest.mark.parametrize("kwargs", [{"max_anchors":0}, {"max_menu":5}, {"min_ms":5999},
                                     {"max_ms":45001}, {"scope_ms":(-1,50000)},
                                     {"seeds":(AnchorSeed("f0","cue"),AnchorSeed("f0","cue"))},
                                     {"seeds":(AnchorSeed("f0","cue",((),)),)}])
def test_bad_limits_seed_or_scope_fail_closed(kwargs):
    with pytest.raises(ValueError):
        construct_candidates(fixture(), **kwargs)


def test_outer_scope_crossings_from_index_receipt_protect_seams():
    original = index([obs("f"+str(i), "visual", i*1000) for i in range(10,42,2)], scope=(10000,42000))
    ix = EvidenceIndex(original.source_id, original.scope, original.observations,
                       json.dumps({"speech":{"boundary_crossings":[{"start_ms":8000,"end_ms":14000},
                                                                       {"start_ms":38000,"end_ms":46000}]}}))
    result = construct_candidates(ix, seeds=(AnchorSeed("f24","cue"),))
    assert options(result)
    assert any(14000<=c.start_ms and c.end_ms<=38000 and c.seam_status=="not_inside_known_asr_estimate" for c in options(result))
    assert any(c.seam_status=="inside_estimated_speech" for c in options(result))
    for c in options(result):
        assert (c.start_edge.seam_status=="inside_estimated_speech")==bool(c.start_ms<14000 or c.start_ms>38000)
        assert (c.end_edge.seam_status=="inside_estimated_speech")==bool(c.end_ms<14000 or c.end_ms>38000)
    assert result.as_dict()["coverage"]["index"]["speech"]["boundary_crossings"]


def test_declared_context_guides_bounded_search_beyond_anchor_template():
    ix = fixture()
    plan = construct_candidates(ix,seeds=(AnchorSeed("f30","cue",(("f4",),("f42",))),))
    assert options(plan)
    assert all(c.start_ms <= 4000 and c.end_ms > 42000 for c in options(plan))

def test_audio_timing_only_is_not_a_candidate_anchor():
    audio = EvidenceObservation("a_timing", "audio", "native_sample_timing", Fraction(10000), Fraction(15000), "{}")
    ix = index([audio])
    assert not construct_candidates(ix).seeds
    assert construct_candidates(ix,seeds=(AnchorSeed("a_timing","audio_cue"),)).seeds[0].status == "unsupported_anchor_kind"
    cue = EvidenceObservation("a_cue", "audio", "acoustic_cue", Fraction(20000), Fraction(20500), "{}")
    ix = index([audio,cue,obs("f0","visual",0),obs("f40","visual",40000)])
    assert all(s.seed.anchor_id != "a_timing" for s in construct_candidates(ix).seeds)

def test_sparse_anchor_fallback_finds_legal_source_bound_option():
    ix=index([obs("anchor","visual",30000)])
    p=construct_candidates(ix,seeds=(AnchorSeed("anchor","cue"),))
    assert options(p)
    receipt=p.seeds[0].search
    assert receipt.template_options==0 and receipt.fallback_status=="found"
    assert receipt.fallback_exhaustive is True
    assert all(c.template=="bounded_feasible_edge_fallback" for c in options(p))
    for c in options(p):
        assert c.start_ms<=30000<c.end_ms
        assert_edge(ix,c.start_edge)
        assert_edge(ix,c.end_edge)
        assert 6000<=c.end_ms-c.start_ms<=45000


def test_soft_seam_available_when_only_long_estimated_speech_overlaps():
    ix=index([obs("long","speech",0,60000),obs("anchor","visual",30000)])
    p=construct_candidates(ix,seeds=(AnchorSeed("anchor","cue"),))
    assert options(p)
    assert all(c.seam_status=="inside_estimated_speech" for c in options(p))
    assert all(c.closure=="unknown" for c in options(p))


def test_infeasible_dependency_and_bounded_miss_distinguished():
    required=(("early",),("late",))
    sparse=index([obs("early","visual",0),obs("anchor","visual",30000),obs("late","visual",59000)])
    r=construct_candidates(sparse,seeds=(AnchorSeed("anchor","cue",required),)).seeds[0]
    assert r.status=="no_legal_edge_pair" and r.search.fallback_exhaustive is True
    dense=index(list(sparse.observations)+[obs("d"+str(i),"visual",i*50) for i in range(1,599)])
    r=construct_candidates(dense,seeds=(AnchorSeed("anchor","cue",required),)).seeds[0]
    assert r.status=="bounded_search_miss" and r.search.fallback_exhaustive is False
    assert r.search.fallback_start_probes==256
    assert r.search.fallback_start_edges>256


def test_no_edge_vocabulary_for_anchor_wider_than_legal_duration():
    ix=index([obs("long","speech",0,55000)])
    result=construct_candidates(ix,seeds=(AnchorSeed("long","cue"),)).seeds[0]
    assert not result.candidates
    assert result.status=="no_edge_vocabulary"
