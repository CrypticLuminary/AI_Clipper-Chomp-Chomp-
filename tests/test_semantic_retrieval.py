import json
from fractions import Fraction as F
import numpy as np
import pytest
from chomp.semantic_retrieval import Witness,WitnessIndex,VectorBank,LexicalSearch,canonical

def row(i,a,b,text):
    return Witness(i,'speech',F(a),F(b),canonical({'text':text,'provenance':'estimate'}).decode())

def idx(text='first pizza'):
    return WitnessIndex('sha256:'+'a'*64,(0,100),(row('T1',0,10,text),row('T2',10,20,'pizza lunch'),row('T3',20,30,'game')))

def fp():return {'model_sha256':'x','preprocess_sha256':'y'}

def test_lexical_literal_and_scope():
    q=LexicalSearch(idx())
    try:
        assert [x['witness']['id'] for x in q.query('pizza',(10,30))['hits']]==['T2']
        assert q.query('pizza lunch',phrase=True)['hits'][0]['witness']['id']=='T2'
        assert q.query('noexist')['status']=='no_lexical_match'
        assert q.query('---')['status']=='unsupported_query'
        assert q.query('the or a')['status']=='unsupported_query'
        assert q.query('a pizza')['hits']==q.query('pizza')['hits']
        assert q.query('pizza " OR *')['found'] is None
    finally:q.close()

def test_dense_exact_and_unknown():
    x=idx();bank=VectorBank.from_array(x,'text_dense',fp(),('T1','T2','T3'),[[2,0],[0,3],[1,1]])
    hit=bank.query(x,'query',[1,0],fp(),limit=3)
    assert [h['witness']['id'] for h in hit['hits']]==['T1','T3','T2']
    assert hit['found'] is None
    assert bank.query(x,'q',[1,0],fp(),scope=(10,30),limit=1)['hits'][0]['witness']['id']=='T3'
    assert bank.query(x,'q',[1,0],fp(),scope=(30,40))['status']=='no_indexed_witness'
    assert not bank.matrix.flags.writeable
    with pytest.raises(ValueError):bank.matrix[0,0]=5

def test_invalid_inputs():
    x=idx()
    for v in ([[0,0]],[[float('nan'),1]]):
        with pytest.raises(ValueError):VectorBank.from_array(x,'text_dense',fp(),('T1',),v)
    with pytest.raises(ValueError):VectorBank.from_array(x,'image_dense',fp(),('T1',),[[1,0]])
    with pytest.raises(ValueError):WitnessIndex(x.source_id,x.scope,(x.rows[0],x.rows[0]))
    with pytest.raises(ValueError):WitnessIndex(x.source_id,(0,10),x.rows)

def test_content_and_model_binding():
    x=idx();y=idx('changed pizza')
    assert x.key!=y.key
    bank=VectorBank.from_array(x,'text_dense',fp(),('T1',),[[1,0]])
    with pytest.raises(ValueError):bank.query(y,'q',[1,0],fp())
    with pytest.raises(ValueError):bank.query(x,'q',[1,0],{'model_sha256':'z','preprocess_sha256':'y'})
    with pytest.raises(ValueError):bank.query(x,'q',[0,0],fp())

def test_pts_half_open():
    d={'image_sha256':'a'*64,'pts':20,'time_base':[1,1000],'origin_us':0,'stream_index':0}
    f=Witness('F1','visual',F(20),F(20),canonical(d).decode())
    x=WitnessIndex('sha256:'+'a'*64,(0,100),(f,))
    assert x.allowed((0,20))=={}
    assert 'F1' in x.allowed((20,21))
    with pytest.raises(ValueError):Witness('F2','visual',F(21),F(21),canonical(d).decode())


def test_exact_exclude_before_rank_limit():
    x=idx()
    bank=VectorBank.from_array(x,'text_dense',fp(),('T1','T2','T3'),[[1,0],[.8,.2],[0,1]])
    hit=bank.query(x,'query',[1,0],fp(),limit=1,exclude=('T1',))
    assert hit['hits'][0]['witness']['id']=='T2'
    assert hit['excluded_witness_ids']==['T1']
    with pytest.raises(ValueError):bank.query(x,'q',[1,0],fp(),exclude=('foreign',))
    lex=LexicalSearch(x)
    try:
        assert lex.query('pizza',limit=1,exclude=('T1',))['hits'][0]['witness']['id']=='T2'
        assert lex.query('pizza',limit=1,exclude=('T1','T2'))['status']=='no_lexical_match'
    finally:lex.close()

def test_image_self_seed_exact_bank():
    def frame(k,t):
        return Witness(k,'visual',F(t),F(t),canonical({'image_sha256':'a'*64,'pts':t,'time_base':[1,1000],'origin_us':0,'stream_index':0}).decode())
    x=WitnessIndex('sha256:'+'a'*64,(0,100),(frame('F1',0),frame('F2',10),frame('F3',20)))
    bank=VectorBank.from_array(x,'image_dense',fp(),('F1','F2','F3'),[[1,0],[.9,.1],[0,1]])
    q=bank.query_image_seed(x,'F1',bank.key,limit=1,exclude=('F2',))
    assert q['query_kind']=='same_bank_image_seed' and q['seed_witness_id']=='F1'
    assert q['hits'][0]['witness']['id']=='F3' and q['excluded_witness_ids']==['F1','F2']
    assert q['found'] is None
    with pytest.raises(ValueError):bank.query_image_seed(x,'F1','wrong')
    with pytest.raises(ValueError):bank.query_image_seed(x,'F1',bank.key,scope=(10,30))
