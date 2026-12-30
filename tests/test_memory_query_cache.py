"""Query embedding reuse must not alter scoped evidence ranking."""
from types import SimpleNamespace

import numpy as np
import pytest

from chomp import evolution_memory as em
from chomp.research_interfaces import evidence_item


def make_memory():
    identity={"source_id":"synthetic","duration_ms":100000}
    rows=[evidence_item(**identity,start_ms=start,end_ms=start+2000,modality="utterance",
                       model_fingerprint={"fixture":True},provenance={"original":"test"},
                       text="A blue envelope appears",speaker_id=speaker)
          for start,speaker in [(1000,"one"),(35000,"two"),(70000,"one")]]
    m=em.Memory(rows,**identity)
    m.vectors=np.asarray([[1.,0.],[.8,.6],[0.,1.]],dtype=np.float32)
    return m,rows


class Probe:
    def __init__(self,vector=(1.,0.)):
        self.calls=[]
        self.value=np.asarray(vector,dtype=np.float32)[None]

    def encode(self,texts):
        self.calls.extend(texts)
        return self.value


def test_exact_query_reused_across_scopes_only_for_embedding(monkeypatch):
    stock,rows=make_memory()
    cached,_=make_memory()
    stock.encoder,cached.encoder=Probe(),Probe()
    monkeypatch.setattr(stock,"_embed_query",lambda text:stock.encoder.encode([text])[0])
    requests=[("blue envelope",{"scope":"past","anchor":50000}),
              ("blue envelope",{"scope":"future","anchor":50000}),
              ("blue envelope",{"speaker":"two"}),
              ("blue envelope",{"exclude":[rows[0]["id"]]}),
              ("Blue Envelope",{"scope":"future","anchor":10000})]
    a=[stock.search(q,**opts) for q,opts in requests]
    b=[cached.search(q,**opts) for q,opts in requests]
    assert a==b and stock.history==cached.history
    assert stock.encoder.calls==[q for q,_ in requests]
    assert cached.encoder.calls==["blue envelope","Blue Envelope"]
    assert set(cached._query_embeddings)=={"blue envelope","Blue Envelope"}
    original=cached._query_embeddings["blue envelope"]
    assert not original.flags.writeable
    cached.encoder.value[:]=0
    assert np.array_equal(original,np.asarray([1.,0.],dtype=np.float32))


def test_model_or_source_vectors_change_invalidates_both_caches():
    m,_=make_memory()
    m.encoder=Probe()
    before=m.search("blue envelope",limit=1)
    assert m.encoder.calls==["blue envelope"]
    m.encoder=Probe((0.,1.))
    after=m.search("blue envelope",limit=1)
    assert m.encoder.calls==["blue envelope"] and before!=after
    m.vectors=np.asarray([[0.,1.],[.8,.6],[1.,0.]],dtype=np.float32)
    again=m.search("blue envelope",limit=1)
    assert m.encoder.calls==["blue envelope","blue envelope"] and again!=after
    assert len(m._query_embeddings)==1


def test_embedding_lru_is_bounded_and_evicts_oldest(monkeypatch):
    monkeypatch.setattr(em,"_QUERY_EMBEDDING_LIMIT",2)
    m,_=make_memory()
    m.encoder=Probe()
    m._sync_query_caches()
    for query in ("first","second","first","third","second"):
        m._embed_query(query)
    assert m.encoder.calls==["first","second","third","second"]
    assert list(m._query_embeddings)==["third","second"]


def test_failed_embedding_is_not_cached_and_fallback_remains_lexical():
    m,_=make_memory()
    def fail(_):
        raise RuntimeError("encoder fault")
    m.encoder=SimpleNamespace(encode=fail)
    result=m.search("blue envelope")
    assert result and all(row["cosine"] is None for row in result)
    assert m.encoder is None and m.dense_failure=="encoder fault"
    assert not m._query_embeddings
    m.encoder=Probe()
    recovered=m.search("blue envelope")
    assert m.encoder.calls==["blue envelope"]
    assert any(row["cosine"] is not None for row in recovered)
