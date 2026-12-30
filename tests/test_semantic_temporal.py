"""Pure source/role/temporal join controls; synthetic records are not ML evidence."""
from fractions import Fraction
import json

import pytest

from chomp.semantic_retrieval import Witness,WitnessIndex,VectorBank,canonical
from chomp.semantic_temporal import PhaseSpec,bind_phase_hits,link_phases

SOURCE="sha256:"+"a"*64
FINGERPRINT={"model_sha256":"test-model","preprocess_sha256":"test-normalization"}


def speech(name,s,e,text=None):
    return Witness(name,"speech",Fraction(s),Fraction(e),canonical({"text":text or name}).decode())


def visual(name,t):
    return Witness(name,"visual",Fraction(t),Fraction(t),
                   canonical({"image_sha256":"a"*64,"pts":t,"origin_us":0,"stream_index":0,"time_base":[1,1000]}).decode())


def idx(rows,source=SOURCE,scope=(0,120000)):
    return WitnessIndex(source,scope,tuple(sorted(rows,key=lambda r:(r.start,r.end,r.id))))


def lexical(index,spec,ids,scope=None,event_links=None):
    s=tuple(scope or index.scope);known=index.allowed(s)
    result={"lane":"lexical","query":spec.query,"scope_ms":list(s),"index_key":index.key,"found":None,
            "status":"lexical_matches" if ids else "no_lexical_match",
            "hits":[{"rank":i+1,"score":-1.0/(i+1),"score_kind":"fts5_bm25_lower_better","witness":known[r].record()} for i,r in enumerate(ids)]}
    return bind_phase_hits(index,spec,(result,),event_links=event_links,scope_ms=s)


def dense(index,spec,ids,scope=None,event_links=None):
    # Deterministic vectors test metadata binding; NO pretrained encoder call.
    bank=VectorBank.from_array(index,"image_dense",FINGERPRINT,ids,[[1,0] for _ in ids])
    result=bank.query(index,spec.query,[1,0],FINGERPRINT,scope=scope,limit=len(ids))
    return bind_phase_hits(index,spec,(result,),banks=(bank,),event_links=event_links,scope_ms=scope)


def fixture():
    return idx([speech("setup",1000,4000),visual("prev",8000),visual("core",10000),
                visual("next",12000),speech("payoff",15000,19000),visual("v30",30000),
                speech("setup2",40000,42000),visual("core2",46000),speech("payoff2",49000,52000),
                visual("v80",80000)])


def specs():
    return PhaseSpec("q1","setup","before"),PhaseSpec("q2","action","core"),PhaseSpec("q3","verdict","after")


def test_ordered_query_result_is_not_event_proof_and_clip_geometry():
    i=fixture();a,b,c=specs()
    phases=(lexical(i,a,["setup"]),dense(i,b,["core"]),lexical(i,c,["payoff"]))
    result=link_phases(i,phases,max_gap_ms=10000)
    assert result.as_dict()==link_phases(i,phases,max_gap_ms=10000).as_dict()
    assert result.status=="temporal_hypotheses_only" and len(result.hypotheses)==1
    h=result.hypotheses[0]
    assert h.span_ms==(1000,19000)
    assert h.exact_envelope_start_ms==(1000,1)
    assert h.evidence_union_ids==("core","payoff","setup")
    assert h.same_event_status=="same_event_unknown" and h.closure=="unknown"
    assert h.order_status=="ordered_evidence_envelopes_only"
    assert h.point_brackets[0].previous_id=="prev" and h.point_brackets[0].next_id=="next"
    assert h.point_brackets[0].status=="adjacent_sample_times_only_not_action_duration"
    assert h.clip_status=="geometry_only" and h.clip_options
    for option in h.clip_options:
        assert option.status=="geometry_only"
        assert 6000<=option.end_ms-option.start_ms<=45000
        assert option.start_ms<=1000<19000<=option.end_ms
        assert option.required_witness_ids==h.evidence_union_ids
        for edge in (option.start_edge,option.end_edge):
            if edge.witness_id is None:
                assert edge.ms in i.scope
            else:
                w=i.allowed()[edge.witness_id]
                assert edge.ms==(int(w.start) if edge.role=="start" else int(w.end)+int(w.start==w.end))


def test_declared_different_occurrences_block_cross_pairing_and_keep_variants():
    i=fixture();a,b,c=specs()
    binding={"setup":"episode1","core":"episode1","payoff":"episode1",
             "setup2":"episode2","core2":"episode2","payoff2":"episode2"}
    phases=(lexical(i,a,["setup","setup2"],event_links=binding),dense(i,b,["core","core2"],event_links=binding),
            lexical(i,c,["payoff","payoff2"],event_links=binding))
    out=link_phases(i,phases,max_gap_ms=60000,require_declared_event=True)
    assert len(out.hypotheses)==2 and out.candidate_groups==2
    assert {h.declared_event_key for h in out.hypotheses}=={"episode1","episode2"}
    assert len({h.occurrence_hypothesis_id for h in out.hypotheses})==2
    assert all(h.same_event_status=="caller_declared_common_event_unverified" for h in out.hypotheses)
    assert dict(out.rejections)["conflicting_declared_event_keys"]==6
    for h in out.hypotheses:
        assert len({binding[w] for w in h.evidence_union_ids})==1


def test_order_overlap_unknown_but_unordered_not_causal():
    i=idx([speech("a",1000,10000),speech("b",7000,18000)])
    a,b=PhaseSpec("x","x","before"),PhaseSpec("y","y","after")
    pa,pb=lexical(i,a,["a"]),lexical(i,b,["b"])
    out=link_phases(i,(pa,pb))
    assert not out.hypotheses and dict(out.rejections)["ordered_envelopes_not_established"]==1
    out=link_phases(i,(pa,pb),relation="unordered")
    assert out.hypotheses and out.hypotheses[0].order_status=="unordered_no_causal_claim"


def test_missing_phase_and_declared_link_required_do_not_force_pair():
    i=fixture();a,b,c=specs()
    pa=lexical(i,a,["setup"]);pb=dense(i,b,["core"])
    out=link_phases(i,(pa,pb,lexical(i,c,[])))
    assert out.status=="missing_phase_witness_unknown" and not out.hypotheses
    out=link_phases(i,(pa,pb),require_declared_event=True)
    assert not out.hypotheses and dict(out.rejections)["same_event_binding_unknown"]==1


def test_gap_larger_than_bound_is_not_joined():
    i=fixture();a,b,c=specs()
    out=link_phases(i,(lexical(i,a,["setup"]),lexical(i,c,["payoff2"])),max_gap_ms=1000)
    assert not out.hypotheses and dict(out.rejections)["maximum_gap_exceeded"]==1


def test_long_search_span_is_retained_but_no_legal_clip_trim():
    i=idx([speech("first",1000,6000),speech("last",50000,55000)])
    a,c=PhaseSpec("a","setup","before"),PhaseSpec("c","payoff","after")
    out=link_phases(i,(lexical(i,a,["first"]),lexical(i,c,["last"])),max_gap_ms=50000,max_event_ms=90000)
    assert out.hypotheses
    h=out.hypotheses[0]
    assert h.span_ms==(1000,55000) and h.clip_status=="support_envelope_exceeds_clip_limit"
    assert not h.clip_options and h.closure=="unknown"


def test_distinct_core_occurrences_round_robin_no_silent_same_event_claim():
    i=fixture();a,b,c=specs()
    out=link_phases(i,(lexical(i,a,["setup","setup2"]),dense(i,b,["core","core2"]),
                       lexical(i,c,["payoff","payoff2"])),max_gap_ms=10000,max_hypotheses=2)
    assert len(out.hypotheses)==2 and len({h.occurrence_hypothesis_id for h in out.hypotheses})==2
    assert all(h.same_event_status=="same_event_unknown" for h in out.hypotheses)


def test_same_witness_not_independent_phase_evidence():
    i=fixture();a,c=PhaseSpec("a","setup","before"),PhaseSpec("c","payoff","after")
    out=link_phases(i,(lexical(i,a,["setup"]),lexical(i,c,["setup"])),relation="unordered")
    assert not out.hypotheses and dict(out.rejections)["same_witness_not_independent_phase_evidence"]==1


def test_source_and_actual_witness_binding_rejects_tampering():
    i=fixture();a,c=PhaseSpec("a","setup","before"),PhaseSpec("c","payoff","after")
    other=idx(i.rows,"sha256:"+"b"*64)
    with pytest.raises(ValueError,match="mixed source"):
        link_phases(i,(lexical(i,a,["setup"]),lexical(other,c,["payoff"])))
    record=i.allowed()["setup"].record();record["start_ms"]=[0,1]
    result={"lane":"lexical","query":a.query,"scope_ms":list(i.scope),"index_key":i.key,"found":None,
            "status":"lexical_matches","hits":[{"rank":1,"score":-1.0,"score_kind":"fts5_bm25_lower_better","witness":record}]}
    with pytest.raises(ValueError,match="altered"):
        bind_phase_hits(i,a,(result,))
    bank=VectorBank.from_array(i,"image_dense",FINGERPRINT,["core"],[[1,0]])
    actual=bank.query(i,a.query,[1,0],FINGERPRINT)
    with pytest.raises(ValueError,match="bank mismatch"):
        bind_phase_hits(i,a,(actual,))


def test_explicit_roles_and_scope_binding():
    i=fixture();a,b,c=specs()
    with pytest.raises(ValueError,match="unique"):
        link_phases(i,(lexical(i,a,["setup"]),lexical(i,PhaseSpec("other","other","before"),["payoff"])))
    result=link_phases(i,(lexical(i,a,["setup"],scope=(0,8000)),dense(i,b,["core"],scope=(8000,15000))),
                       scope_ms=(0,15000))
    assert result.hypotheses and result.scope_ms==(0,15000)

