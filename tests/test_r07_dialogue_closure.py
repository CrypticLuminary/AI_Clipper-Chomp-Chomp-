import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from r07_dialogue_closure_replay import closure

def s(a,b,t,words=()):
    return dict(start_ms=a,end_ms=b,text=t,words=[dict(start_ms=x,end_ms=y,text='word') for x,y in words])

def test_adjacent_answer_and_stock_containment():
    assert closure(0,10000,[s(7000,10000,'Have you seen my phone?'),s(10500,12000,'Yes, over there.')],30000)==((0,12000),['adjacent_question_response'])

def test_related_content_and_no_skipping():
    q=s(7000,10000,'Where is the green phone?')
    assert closure(0,10000,[q,s(10500,12000,'The green phone is here.')],30000)[0]==(0,12000)
    assert closure(0,10000,[q,s(10500,11000,'Lovely weather.'),s(11500,12000,'The phone.')],30000)[0]==(0,10000)

def test_gap_and_duration_and_scope():
    q=s(7000,10000,'Did you see it?')
    for answer in [s(11501,12000,'Yes.'),s(10500,16000,'Yes.'),s(10500,13000,'Yes.')]:
        assert closure(0,10000,[q,answer],12500)[0]==(0,10000)
    assert closure(0,10000,[q,s(10500,12000,'Yes.')],30000,6000,11000)[0]==(0,10000)

def test_clipped_word_evidence_both_edges():
    speech=[s(1000,4000,'Start here.',[(1000,1800),(2200,4000)]),s(8500,11000,'Finish here.',[(8500,9000),(10200,11000)])]
    assert closure(2000,10000,speech,20000)==((1000,11000),['clipped_left_utterance','clipped_right_utterance'])
    assert closure(2000,10000,[s(1000,4000,'No words.'),s(8500,11000,'No words.')],20000)==((2000,10000),[])

def test_no_padding_and_no_unbounded_edge():
    assert closure(0,5000,[],30000)==((0,5000),[])
    assert closure(5000,12000,[s(1000,8000,'Too long.',[(2000,3000),(6000,7000)])],30000)==((5000,12000),[])
