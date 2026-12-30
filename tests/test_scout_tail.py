"""A sub-stride trailing scene must not cost a separate scout packet."""
from types import SimpleNamespace

import numpy as np
import pytest

from chomp import batch_director as bd
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.models import TranscriptSegment


class Offline:
    timeline = True
    fingerprint = {"provider":"test_no_model"}
    def complete_structured_frames(self, prompt, contract, images, *, timeout):
        key=next(iter(contract["properties"]))
        return Response("response_received",decision={key:[]})


def run(monkeypatch,left,right,*,dialogue_only=False,mode="STORY",calls=12,cuts=(),segments=None,vision_override=None):
    if segments is None:
        segments=[TranscriptSegment(left,left+1,"opening"),TranscriptSegment(right-10,right,"final answer")]
    times=[]
    def sheet(_source, stamps, end, **kwargs):
        assert all(left<=t<end<=right for t in stamps)
        times.append(set(stamps))
        return {f"F{i}":[t,t+1] for i,t in enumerate(sorted(set(stamps)))},[b"test"]*len(set(stamps))
    monkeypatch.setattr(bd,"sheet",sheet)
    vision={"frames":[] if dialogue_only else [[left-1,99,0,[]],[right,99,0,[]],
                                             [left+10,1,0,[]],[right-1,10,0,[]]]}
    if vision_override is not None:
        vision = vision_override
    req=ClipControl(mode=mode,dialogue_only=dialogue_only,reasoning_calls=calls)
    progress=[]
    report=bd.direct(Offline(),None,(left,right),segments,vision,req,cuts,
                     lambda *a,**k:progress.append(k),lambda c:False)
    assert report["calls"]<=calls
    assert all(p["scenes_total"]==report["scenes"] for p in progress if "scenes_total" in p)
    return report,times


@pytest.mark.parametrize("left,duration,dialogue,expected", [
    (0,180000,False,[(0,90000),(90000,180000)]),
    (0,180023,False,[(0,90000),(90000,180023)]),
    (0,181000,False,[(0,90000),(90000,181000)]),
    (0,181001,False,[(0,90000),(90000,180000),(180000,181001)]),
    (0,90023,False,[(0,90023)]),
    (0,8000,False,[(0,8000)]),
    (7635,180023,False,[(7635,97635),(97635,187658)]),
    (1000,90023,True,[(1000,46000),(46000,91023)]),
    (1000,91000,True,[(1000,46000),(46000,92000)]),
    (1000,91001,True,[(1000,46000),(46000,91000),(91000,92001)]),
])
def test_full_half_open_scene_coverage(monkeypatch,left,duration,dialogue,expected):
    right=left+duration
    report,times=run(monkeypatch,left,right,dialogue_only=dialogue)
    central=[tuple(p["central"]) for p in report["packets"]]
    assert central==expected and report["scenes"]==len(expected)
    assert central[0][0]==left and central[-1][1]==right
    assert all(a[1]==b[0] for a,b in zip(central,central[1:]))
    assert report["packets"][-1]["evidence"]["T1"]==[right-10,right]
    if not dialogue:
        assert right-1 in times[-1]
        assert all(right not in t and left-1 not in t for t in times)
    else:
        assert times==[]


def test_exact_limited_regional_routing_uses_tail_anchor_and_ignores_outside(monkeypatch):
    right=270023
    cuts=[SimpleNamespace(anchor=170000,value=5),SimpleNamespace(anchor=270010,value=8),
          SimpleNamespace(anchor=right,value=999),SimpleNamespace(anchor=-1,value=999)]
    report,_=run(monkeypatch,0,right,mode="EXACT",calls=2,cuts=cuts)
    assert report["scenes"]==3
    assert [tuple(p["central"]) for p in report["packets"]]==[(0,90000),(180000,right)]
    assert report["calls"]==2


def test_dialogue_priority_buckets_tail_in_merged_final_scene(monkeypatch):
    captured=[]
    class Encoder:
        fingerprint={"model":"offline_fixture"}
        def __init__(self,*args):pass
        def encode(self,phrases):
            captured.extend(phrases)
            return np.array([[1.0 if "surprise" in text else 0.] for text in phrases])
    monkeypatch.setattr("chomp.evolution_memory.MiniLM",Encoder)
    left,right,width,n=1000,181023,90000,2
    speech=[TranscriptSegment(181001,181023,"The surprise was waiting until this very moment."),
            TranscriptSegment(181023,181100,"out-of-scope surprise must never be retrieved again"),
            TranscriptSegment(999,1000,"out-of-scope surprise must never be retrieved again")]
    scores,report=bd.dialogue_priority(speech,ClipControl(mode="STORY",instructions="surprise"),True,left,width,n,right=right)
    assert scores=={1:1}
    assert report["matches"][0]["scene"]==2
    assert left+width<=report["matches"][0]["at_ms"]<right
    assert not any("out-of-scope" in line for line in captured)


def test_invalid_empty_scope():
    with pytest.raises(ValueError,match="positive duration"):
        bd._scene_count(1000,1000,90000)


@pytest.mark.parametrize("mode",["STORY","EXACT"])
def test_weak_visual_tail_is_reserved_within_cap(monkeypatch,mode):
    right=181000
    anchors=[97510,109020,120030,132040]
    weak=180010
    vision={"frames":[*[ [t,1+index,0,[]] for index,t in enumerate(anchors)], [weak,.001,0,[]]]}
    protected=[]
    def options(_req,_anchors,bursts):
        protected.append(set(bursts));return {}
    monkeypatch.setattr(bd,"trial_options",options)
    report,times=run(monkeypatch,0,right,mode=mode,vision_override=vision)
    assert report["scenes"]==2 and report["packets"][-1]["merged_tail_sample_ms"]==weak
    assert weak in times[-1] and len(times[-1])<=bd.SCOUT_FRAME_LIMIT
    if mode=="STORY":
        assert weak in protected[-1]  # The optional detail/tail trial may not displace this observation.
    else:
        assert {t+d for t in anchors for d in (-550,0,550)}<=times[-1]


def test_tail_boundary_request_when_no_observation_in_residual(monkeypatch):
    report,times=run(monkeypatch,0,180023,vision_override={"frames":[[100000,2,0,[]]]})
    assert report["packets"][-1]["merged_tail_sample_ms"]==180000 and 180000 in times[-1]