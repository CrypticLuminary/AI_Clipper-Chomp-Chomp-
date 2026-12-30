import json
from fractions import Fraction
import pytest
import numpy as np
from chomp.semantic_retrieval import Witness, WitnessIndex, VectorBank, canonical
from chomp.semantic_query_planner import CampaignQuery, plan_queries

SHA="a"*64
def s(i,a,b,text):
    return Witness(i,"speech",Fraction(a),Fraction(b),canonical({"text":text,"provenance":"estimated_asr"}).decode())
def v(i,t):
    return Witness(i,"visual",Fraction(t),Fraction(t),canonical({"image_sha256":SHA,"pts":t,"time_base":[1,1000],"origin_us":0,"stream_index":0}).decode())
def ix(rows=(),scope=(0,60000),source=SHA):
    return WitnessIndex("sha256:"+source,scope,tuple(sorted(rows,key=lambda r:(r.start,r.end,r.id))))
def test_exact_source_query_and_context():
    x=ix([s("T1",1000,2000,"Will it work?"),s("T2",3000,4000,"Maybe.")])
    r=plan_queries(x,max_queries=4)
    q=next(q for q in r.intents if q.query_text=="Will it work?")
    assert q.seed_witness_ids==("T1",) and q.context_witness_ids==("T2",)
    assert q.excluded_self_hit_ids==("T1","T2") and q.source_id==x.source_id and q.index_key==x.key
    assert "question_answer_relation_unknown" in q.unknowns
def test_duplicate_near_and_distant():
    x=ix([s("T1",1000,2000,"hello"),s("T2",3500,4000,"HELLO"),s("T3",30000,32000,"hello")])
    r=plan_queries(x,max_queries=8)
    qs=[q for q in r.intents if q.kind=="extractive_text"]
    assert r.duplicates==(("T2","T1"),)
    assert {q.seed_witness_ids for q in qs}=={("T1",),("T3",)}
    assert set(next(q for q in qs if q.seed_witness_ids==("T1",)).excluded_self_hit_ids)=={"T1","T2"}
def test_campaign_separate_and_bound():
    x=ix()
    r=plan_queries(x,campaign_queries=[CampaignQuery("A question",SHA,"brief p1")])
    q=r.intents[0]
    assert q.campaign_document_sha256==SHA and not q.seed_witness_ids and q.seed_time_ms is None
    assert q.origin=="campaign_requirement" and q.kind=="campaign_literal"
    with pytest.raises(ValueError):plan_queries(x,campaign_queries=[CampaignQuery("x","bad","ref")])
def test_visual_intent_bank_verified_not_execution():
    x=ix([v("F1",1000),v("F2",20000)])
    b=VectorBank.from_array(x,"image_dense",{"model_sha256":SHA,"preprocess_sha256":SHA},["F2"],np.asarray([[1,2]],dtype=np.float32))
    r=plan_queries(x,visual_bank=b)
    q=next(q for q in r.intents if q.route=="visual")
    assert q.image_witness_id=="F2" and q.image_bank_key==b.key and q.query_text is None
    assert q.execution_status=="image_query_intent_unexecuted"
    with pytest.raises(ValueError):plan_queries(ix([v("F2",20000)],source="b"*64),visual_bank=b)
def test_bounded_deterministic_route_and_coverage():
    x=ix([s("T",100,400,"phrase"),v("F1",8000),v("F2",40000),v("F3",55000)])
    kwargs=dict(max_queries=4,campaign_queries=[CampaignQuery("topic",SHA,"p1")])
    r=plan_queries(x,**kwargs)
    assert r==plan_queries(x,**kwargs) and len(r.intents)==4
    assert [q.route for q in r.intents]==["speech","visual","campaign","coverage"]
    q=r.intents[-1];assert "quiet_status_unknown" in q.unknowns
    assert q.seed_witness_ids!=r.intents[1].seed_witness_ids
    assert len(set(q.query_id for q in r.intents))==4
def test_empty_scope_or_zero_no_forced_intent():
    assert not plan_queries(ix()).intents
    assert not plan_queries(ix([v("F",1000)]),max_queries=0).intents
    assert not plan_queries(ix([v("F",1000)]),scope_ms=(2000,3000)).intents
def test_scope_and_overlapping_asr():
    x=ix([s("T1",1000,3000,"a?"),s("T2",2000,4000,"b"),v("F",5000)])
    r=plan_queries(x,scope_ms=(1000,5000))
    assert all(q.scope_ms==(1000,5000) and q.seed_witness_ids!=("F",) for q in r.intents)
    assert all(not q.context_witness_ids for q in r.intents)
    with pytest.raises(ValueError):plan_queries(x,scope_ms=(-1,5000))
    with pytest.raises(ValueError):plan_queries(x,max_queries=33)
def test_no_fabricated_truncated_phrase():
    text="x"*300
    r=plan_queries(ix([s("T",1000,2000,text)]))
    assert not any(q.kind=="extractive_text" for q in r.intents)
    r=plan_queries(ix([s("T",1000,2000,text+". Actual sentence.")]))
    assert any(q.query_text=="Actual sentence." for q in r.intents)

