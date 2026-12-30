"""Fault isolation: deterministic stock contract, not semantic model evidence."""
from types import SimpleNamespace
import pytest
from chomp import evidence_audio, evidence_index, evidence_constructor
from test_story import Director, SPOT, EDIT, run


def fails(exc):
    def fail(*args, **kwargs):
        raise exc
    return fail


@pytest.mark.parametrize("stage,module,name",[
    ("native_audio_clock",evidence_audio,"inspect_audio_clock"),
    ("observation_index",evidence_index,"build_index"),
    ("shadow_constructor",evidence_constructor,"construct_candidates")])
def test_diagnostic_fault_preserves_stock(monkeypatch, stage, module, name):
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK", raising=False)
    base=Director({"events":[SPOT]},{"edits":[EDIT]})
    _, expected, report=run(monkeypatch,base)
    assert "evidence_shadow_status" not in report
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    monkeypatch.setattr(evidence_audio,"inspect_audio_clock",lambda *a,**k: {"test":True})
    monkeypatch.setattr(evidence_index,"build_index",lambda *a,**k: SimpleNamespace(as_dict=lambda:{"observations":[]}))
    monkeypatch.setattr(evidence_constructor,"construct_candidates",lambda *a,**k: SimpleNamespace(as_dict=lambda:{"status":"geometry_only"}))
    monkeypatch.setattr(module,name,fails(RuntimeError("test private failure")))
    current=Director({"events":[SPOT]},{"edits":[EDIT]})
    _, chosen, report=run(monkeypatch,current)
    assert chosen==expected and current.requests==base.requests
    assert report["evidence_shadow_status"]=={"state":"degraded","errors":[{"stage":stage,"error_type":"RuntimeError"}]}
    assert "test private failure" not in str(report["evidence_shadow_status"])


@pytest.mark.parametrize("module,name",[(evidence_audio,"inspect_audio_clock"),
                                        (evidence_index,"build_index"),
                                        (evidence_constructor,"construct_candidates")])
def test_diagnostic_cancellation_not_swallowed(monkeypatch,module,name):
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    monkeypatch.setattr(evidence_audio,"inspect_audio_clock",lambda *a,**k: {})
    monkeypatch.setattr(evidence_index,"build_index",lambda *a,**k: SimpleNamespace(as_dict=lambda: {}))
    monkeypatch.setattr(module,name,fails(InterruptedError("cancel")))
    director=Director({"events":[SPOT]},{"edits":[EDIT]})
    with pytest.raises(InterruptedError):
        run(monkeypatch,director)
    assert not director.requests


def test_actual_selector_failure_not_swallowed(monkeypatch):
    monkeypatch.setattr(evidence_audio,"inspect_audio_clock",fails(RuntimeError("audit")))
    director=Director()
    monkeypatch.setattr(director,"complete_structured_frames",fails(RuntimeError("selector")))
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK",raising=False)
    _, expected, stock=run(monkeypatch,director)
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    _, actual, experimental=run(monkeypatch,director)
    assert actual==expected==[]
    assert experimental["reasoning"]["errors"]==stock["reasoning"]["errors"]
    assert stock["reasoning"]["errors"]


def test_delivery_diagnostic_failure_preserves_request(monkeypatch):
    import json
    from chomp import story_provider
    from chomp.story import SPOTS
    model=story_provider.LocalDirector()
    seen=[]
    def request(path, timeout, payload=None):
        if path=="/v1/models":
            return {"data":[{"id":"vision"}]}
        seen.append(payload)
        return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"events":[]})}}]}
    monkeypatch.setattr(model,"request",request)
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK",raising=False)
    first=model.complete_structured_frames("test",SPOTS,[b"frame"],timeout=5)
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    monkeypatch.setattr(story_provider,"delivery_receipt",fails(RuntimeError("receipt")))
    second=model.complete_structured_frames("test",SPOTS,[b"frame"],timeout=5)
    assert first.decision==second.decision and seen[0]==seen[1]
    assert second.delivery["state"]=="degraded" and second.delivery["transport_state"]=="server_response"
    assert second.delivery["server_processed_media"] is None
    monkeypatch.setattr(story_provider,"delivery_receipt",fails(InterruptedError("cancel")))
    with pytest.raises(InterruptedError):
        model.complete_structured_frames("test",SPOTS,[b"frame"],timeout=5)
    assert len(seen)==2


def test_scan_flag_preserves_stock_float_selection(monkeypatch,tmp_path):
    from fractions import Fraction
    import av
    import numpy as np
    from chomp import batch_vision
    class Frame:
        width=64
        height=36
        time_base=Fraction(1,2000)
        def __init__(self,pts,t):
            self.pts,self.time=pts,t
        def reformat(self,**kw):return self
        def to_ndarray(self):return np.zeros((36,64),dtype=np.uint8)
    class Container:
        start_time=0
        streams=SimpleNamespace(video=[SimpleNamespace(index=0,thread_type=None)])
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def seek(self,*a):pass
        def decode(self,stream):
            # Deliberately force a float projection disagreement near the target,
            # and consecutive duplicate native coordinates on a skipped point.
            return iter([Frame(0,0),Frame(1003,.501499999999),Frame(1003,.5015),Frame(2000,1.0)])
    monkeypatch.setattr(av,"open",lambda *a:Container())
    source="sha256:"+"a"*64
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK",raising=False)
    base=batch_vision.scan("unused",source,(0,1500),tmp_path,lambda *a,**k:None)
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    result=batch_vision.scan("unused",source,(0,1500),tmp_path,lambda *a,**k:None)
    assert result["frames"]==base["frames"]
    assert result["source_clock"]["stock_rounding_disagreements"]>=1
    assert result["source_clock"]["observed_duplicate_pts"]==1
    assert result["source_clock"]["ambiguous_presentation_ids"]
    from chomp.evidence_index import build_index
    ix=build_index(source,(0,1500),result,[],0)
    assert ix.as_dict()["coverage"]["visual"]["state"]=="partial_or_unknown"


def test_sheet_receipt_failure_preserves_frames_and_bytes(monkeypatch):
    import av
    import numpy as np
    from fractions import Fraction
    from chomp import batch_vision, artifacts
    class Frame:
        pts=0
        time_base=Fraction(1,1000)
        width=64
        height=36
        def reformat(self,**kw):
            return SimpleNamespace(to_ndarray=lambda: np.zeros((kw["height"],kw["width"],3),dtype=np.uint8))
    class Container:
        start_time=0
        streams=SimpleNamespace(video=[SimpleNamespace(index=0,thread_type=None)])
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def seek(self,*a):pass
        def decode(self,**kw):return iter([Frame()])
    monkeypatch.setattr(av,"open",lambda *a:Container())
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK",raising=False)
    frames,images=batch_vision.sheet("unused",[0],1,individual=True)
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK","1")
    monkeypatch.setattr(artifacts,"source_identity",lambda p: "sha256:"+"a"*64)
    monkeypatch.setattr(batch_vision,"frame_receipt",fails(RuntimeError("receipt")))
    actual,output=batch_vision.sheet("unused",[0],1,individual=True)
    assert actual==frames and output==images
    assert actual.trace["source_clock"]=={"schema":"chomp-clock/1","state":"degraded","error_type":"RuntimeError"}
    monkeypatch.setattr(batch_vision,"frame_receipt",fails(InterruptedError("cancel")))
    with pytest.raises(InterruptedError):
        batch_vision.sheet("unused",[0],1,individual=True)
