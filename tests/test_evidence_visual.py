from fractions import Fraction
from hashlib import sha256
import json
import pytest
from chomp.evidence_visual import VisualFrame,Region,literal_observation,acquire_literal


def frame(tmp_path):
    p=tmp_path/"frame.png";p.write_bytes(b"fixture")
    return VisualFrame("sha256:"+"a"*64,0,0,1001,Fraction(1,30000),
                       p,sha256(b"fixture").hexdigest(),100,80)


def raw(f,r,word="$778.00",angle=0):
    return {"dimensions":[r.width*r.scale,r.height*r.scale],
            "image_sha256":f.image_sha256 if r==Region(0,0,100,80,1) else "b"*64,
            "text":word,"lines":[{"text":word,"words":[{"text":word,"rect":[4,6,8,10]}]}],
            "angle":angle,"language":"en-GB","elapsed_seconds":0.1}


def test_literal_source_and_transform(tmp_path):
    f=frame(tmp_path);r=Region(10,20,30,40,2)
    o=literal_observation(f,r,raw(f,r));d=json.loads(o.detail_json)
    assert o.start==o.end==Fraction(1001,30)
    assert o.kind=="literal_text" and d["source_id"]==f.source_id
    assert d["lines"][0]["words"][0]["native_polygon"]==[[12,23],[16,23],[16,28],[12,28]]
    assert d["confidence"] is None and d["track_id"] is None and d["semantic_outcome"]=="unknown"


def test_rotated_unknown_not_invented(tmp_path):
    f=frame(tmp_path);r=Region(10,20,30,40,2)
    for angle in (None,20):
        d=json.loads(literal_observation(f,r,raw(f,r,angle=angle)).detail_json)
        assert d["geometry_state"]=="unverified_orientation" and d["lines"][0]["words"][0]["native_polygon"] is None


def test_budget_and_unmapped_pixels(tmp_path):
    f=frame(tmp_path)
    for r in (Region(-1,0,10,10),Region(99,0,2,10),Region(0,0,10,10,3)):
        with pytest.raises(ValueError): r.validate(f)
    r=Region(0,0,5,5)
    with pytest.raises(ValueError): literal_observation(f,r,raw(f,r))


def test_explicit_refine_only_and_correlated_unknown(tmp_path):
    f=frame(tmp_path); calls=[]
    def backend(frame,regions):
        calls.extend(regions)
        return [raw(frame,r) for r in regions]
    result=acquire_literal(f,backend=backend)
    assert calls==[Region(0,0,100,80,1)] and result["actual_calls"]==1
    calls.clear()
    result=acquire_literal(f,unresolved_regions=(Region(10,20,30,40),),backend=backend)
    assert len(calls)==2 and result["instance_count"] is None
    assert result["observations"][0].id != result["observations"][1].id


def test_hash_failure_refuses_backend(tmp_path):
    f=frame(tmp_path);f.image_path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        acquire_literal(f,backend=lambda *_:pytest.fail("must not invoke backend"))


def test_incomplete_and_invalid_receipts(tmp_path):
    f=frame(tmp_path);r=Region(0,0,100,80,1)
    with pytest.raises(ValueError): acquire_literal(f,backend=lambda *_:[])
    value=raw(f,r);value["image_sha256"]="b"*64
    with pytest.raises(ValueError): literal_observation(f,r,value)

