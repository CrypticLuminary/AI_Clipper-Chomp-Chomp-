import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location("r38_interval",Path(__file__).parents[1]/"tools"/"r38_interval_evaluator.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
SRC="sha256:"+"a"*64
LABELS={"schema":"chomp-r38-source-first-provisional/1","rows":[{"source_id":SRC,"source_sha256":"a"*64,"duration_ms":60000,"events":[
    {"id":"positive","label":"positive","family":"f1","core_ms":[15000,22000],"essential_ms":[10000,25000],"start_range_ms":[8000,10000],"end_range_ms":[25000,27000]},
    {"id":"negative","label":"hard_negative","window_ms":[30000,35000]},
    {"id":"unknown","label":"unknown","window_ms":[25000,30000]},
]}]}
def row(id,s,e,src=SRC):
    return {"anonymous_id":id,"source_id":src,"start_ms":s,"end_ms":e}
def eval_one(s,e):
    return m.evaluate(LABELS,[row("A",s,e)])["rows"][0]

def test_inclusive_strict():
    for s,e in [(8000,25000),(10000,27000)]:
        assert eval_one(s,e)["positives"][0]["strict_admissible"]

def test_essential_not_strict():
    p=eval_one(7000,28000)["positives"][0]
    assert p["essential_fully_contained"] and not p["strict_admissible"]

def test_core_only():
    p=eval_one(15000,22000)["positives"][0]
    assert p["core_fully_contained"] and not p["essential_fully_contained"]

def test_half_open_and_unknown():
    a=eval_one(10000,25000)["other_annotations"]
    assert a[1]["overlap_ms"]==0
    a=eval_one(24000,31000)["other_annotations"]
    assert a[1]["overlap_ms"]==5000 and a[1]["annotation_fully_contained"] and not a[1]["clip_fully_contained"]
    assert a[0]["overlap_ms"]==1000 and not a[0]["annotation_fully_contained"]

def test_clip_within_negative():
    a=eval_one(30000,35000)["other_annotations"][0]
    assert a["clip_fully_contained"] and a["annotation_fully_contained"]

def test_duration_flag():
    assert not eval_one(0,50000)["legal_duration"]
    assert not eval_one(0,50000)["positives"][0]["strict_admissible"]

@pytest.mark.parametrize("bad",[row("A",-1,25000),row("A",0,61000),row("A",1.0,25000),row("A",0,25000,SRC+"x")])
def test_invalid_clip(bad):
    with pytest.raises(ValueError):m.evaluate(LABELS,[bad])

def test_arm_duplicates_and_zero():
    mapped=m.evaluate(LABELS,[row("A",8000,25000),row("B",10000,26000),row("C",15000,22000)])
    out=m.summarize(mapped,{"A":"first","B":"first","C":"second"},["first","second","empty"])["arms"]
    assert out["first"]["family_coverage"]=={"core":1,"essential":1,"strict":1}
    assert out["first"]["family_duplicate_assignments"]=={"core":1,"essential":1,"strict":1}
    assert out["second"]["family_coverage"]=={"core":1,"essential":0,"strict":0}
    assert out["empty"]["clip_count"]==0 and out["empty"]["family_denominator"]==1

def test_exact_arm_map():
    with pytest.raises(ValueError):m.summarize(m.evaluate(LABELS,[row("A",8000,25000)]),{},["first"])
    with pytest.raises(ValueError):m.evaluate(LABELS,[row("A",8000,25000),row("A",8000,25000)])
