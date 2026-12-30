import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from r10_rhapsody_replay import edges,bin_for,documents,bm25,percentiles,chain,route,audio_scores

def s(a,b,text):return dict(start_ms=a,end_ms=b,text=text,words=[])
def r(i,lane='dialogue',anchor=10,rank=None,score=4):
    return dict(candidate_id=str(i),lane=lane,anchor_ms=anchor,start_ms=0,end_ms=30000,global_rank=i,shortlist_rank=rank,anchor_bin=i,text_score=score,fusion_score=score)

def test_bins_greatest_overlap_earliest_tie():
    e=edges(10000);assert bin_for(50,150,e)==0;assert bin_for(90,160,e)==1;assert bin_for(10000,10001,e) is None
    docs,c=documents([dict(start_ms=0,end_ms=200,text='unused',words=[dict(start_ms=50,end_ms=150,text='Hi')]),s(250,270,'Next')],e)
    assert docs[0]==['hi'] and docs[2]==['next'] and c['segment_fallbacks']==1 and c['timed_words_assigned']==1

def test_bm25_and_percentile():
    docs=[['alpha','alpha'],['beta'],[],[],[]]; scores=bm25(docs,['alpha']);assert scores[0]>0 and scores[1:]==[0]*4
    assert bm25([[],[]],['alpha'])==[0,0];assert percentiles([0,0,1])==[.25,.25,1]

def test_chain_adjacent_only_and_immutable_window():
    speech=[s(0,1000,'Where is the phone?'),s(1100,2000,'Yes, phone there.'),s(2200,3000,'Weather.'),s(3100,4000,'phone')]
    row=dict(anchor_ms=1500,start_ms=0,end_ms=3000); c=chain(row,speech,edges(10000));assert c['utterance_indices']==[0,1] and c['complete']
    row['start_ms']=1000;assert not chain(row,speech,edges(10000))['complete'];assert chain(dict(anchor_ms=6000,start_ms=0,end_ms=8000),speech,edges(10000)) is None

def test_route_same_budget_kept_and_threshold():
    stock=[r(1,'visual',0,1),r(2,anchor=20000,rank=2),r(3,anchor=40000,rank=3)]
    pool=[r(4,anchor=1000,score=99),r(5,anchor=30000,score=7),r(6,anchor=50000,score=2.9)]
    out=route(stock,pool,'text_score'); assert [x['candidate_id'] for x in out]==['1','5','3'];assert out[0] is stock[0] and out[2] is stock[2]
    assert route(stock,[], 'fusion_score')==stock

def test_missing_audio_observation_explicit():
    scores,observed=audio_scores([dict(modality='acoustic_measurement',strength=.7,start_ms=50,end_ms=150)],edges(10000));assert scores[:3]==[.7,.7,0] and observed[:3]==[True,True,False]
