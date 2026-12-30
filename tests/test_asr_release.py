"""Idle ASR release regression: no native engines, GPU or media decoding."""
from types import SimpleNamespace

import pytest

from chomp import asr, batch, pipeline
from chomp.clipcontrol import ClipControl
from chomp.models import TranscriptSegment


class FakeWhisper:
    device = "cuda"

    def __init__(self, *, active=0, queued=0, loaded=True, error=False, remains=False):
        self.num_active_batches=active
        self.num_queued_batches=queued
        self.model_is_loaded=loaded
        self.error=error
        self.remains=remains
        self.calls=[]

    def unload_model(self, *, to_cpu):
        self.calls.append(to_cpu)
        if self.error:
            raise RuntimeError("fixture unload failed")
        if not self.remains:
            self.model_is_loaded=False


def transcriber_with(fake, device="cuda"):
    tr=asr.LocalTranscriber("small",device)
    tr.device=device
    tr.fingerprint={"device":device,"model":"small"}
    tr.engine=SimpleNamespace(model=fake)
    return tr


def test_release_idle_cuda_preserves_cache_hit_and_identity(tmp_path,monkeypatch):
    model=FakeWhisper()
    tr=transcriber_with(model)
    fingerprint=tr.fingerprint
    monkeypatch.setattr(tr,"transcribe",lambda *_args,**_kw:[
        {"start_ms":100,"end_ms":200,"text":"hello"}])
    first,path=tr.cached(tmp_path/"cache",tmp_path/"source","id",1000,0,words=True)
    assert not tr.last_cache_hit
    assert tr.release_idle_cuda_engine()=={"state":"unloaded"}
    assert model.calls==[False] and not model.model_is_loaded
    assert "engine" not in tr.__dict__
    assert tr.fingerprint is fingerprint and tr.device=="cuda" and not tr.last_cache_hit
    monkeypatch.setattr(tr,"transcribe",lambda *_a,**_k:pytest.fail("cache hit must not load engine"))
    second,other=tr.cached(tmp_path/"cache",tmp_path/"source","id",1000,0,words=True)
    assert first==second and other==path and tr.last_cache_hit
    assert tr.release_idle_cuda_engine()=={"state":"not_loaded"}
    assert "engine" not in tr.__dict__


def test_no_engine_release_does_not_trigger_cuda_preflight(monkeypatch):
    tr=asr.LocalTranscriber("small","cuda")
    monkeypatch.setattr(asr,"_cuda_blocker",lambda:pytest.fail("must not initialize CUDA"))
    assert tr.release_idle_cuda_engine()=={"state":"not_loaded"}
    assert "device" not in tr.__dict__


@pytest.mark.parametrize("kwargs,state,calls",[
    ({"active":1},"busy",[]),
    ({"queued":1},"busy",[]),
    ({"error":True},"unload_failed",[False]),
    ({"remains":True},"unload_failed",[False]),
    ({"loaded":False},"already_unloaded",[]),
])
def test_release_busy_or_failed_engine_is_not_discarded(kwargs,state,calls):
    model=FakeWhisper(**kwargs)
    tr=transcriber_with(model)
    assert tr.release_idle_cuda_engine()["state"]==state
    assert model.calls==calls
    assert ("engine" in tr.__dict__)==(state!="already_unloaded")


def test_release_never_unloads_effective_cpu():
    model=FakeWhisper()
    tr=transcriber_with(model,"cpu")
    assert tr.release_idle_cuda_engine()=={"state":"not_cuda"}
    assert model.calls==[] and "engine" in tr.__dict__


@pytest.mark.parametrize("mode,engine,internal,expected",[
    ("STORY","evolution",True,True),
    ("STORY","evolution",False,False),
    ("EXACT","evolution",True,False),
    ("TARGET","evolution",True,False),
    ("TARGET","heuristic",True,False),
])
def test_release_gate_before_planning_preserves_later_caption_routes(tmp_path,monkeypatch,mode,engine,internal,expected):
    source=tmp_path/"fixture.mp4"
    source.write_bytes(b"synthetic source")
    subtitle=tmp_path/"transcript.json"
    subtitle.write_text('{"segments":[{"start_ms":0,"end_ms":1000,"text":"hello"}]}')
    req=ClipControl(mode=mode,engine=engine,clips=1,layout="fit",use_yolox=False,reasoning_calls=2)
    calls=[]
    class Director:
        timeline=True
        fingerprint={"test":"no model"}
    class InertASR:
        fingerprint={"test":"asr"}
        last_cache_hit=False
        def __init__(self,*_a,**_kw):
            pass
        def cached(self,*_a,**_kw):
            calls.append("transcript")
            return [TranscriptSegment(0,1000,"hello")],subtitle
        def release_idle_cuda_engine(self):
            calls.append("release")
            return {"state":"unloaded"}
    class PlanningReached(Exception):
        pass
    def stop(*_args,**_):
        assert ("release" in calls)==expected
        if internal:
            assert calls[0]=="transcript"
        else:
            assert not calls
        raise PlanningReached
    monkeypatch.setattr(pipeline,"LocalTranscriber",InertASR)
    monkeypatch.setattr(pipeline,"probe",lambda _:{"duration_ms":10000,"streams":[{"codec_type":"audio"}]})
    monkeypatch.setattr(pipeline,"_audio_curve",lambda *args:([],False))
    monkeypatch.setattr(batch,"plan",stop)
    monkeypatch.setattr(pipeline,"run_evolution",stop)
    monkeypatch.setattr(pipeline,"discover",lambda *_a,**_kw:stop())
    with pytest.raises(PlanningReached):
        pipeline.process(source,tmp_path/"output",rights_ref="synthetic regression",transcribe=internal,
                         transcript_path=None if internal else subtitle,render=True,refine_captions=True,
                         requirements=req,evolution_provider=Director())


def test_story_gpu_execution_failure_retains_cpu_fallback_transcript(tmp_path,monkeypatch):
    source=tmp_path/"fixture.mp4"
    source.write_bytes(b"synthetic source")
    req=ClipControl(mode="STORY",clips=1,layout="fit",use_yolox=False,reasoning_calls=2)
    calls=[]
    class Director:
        timeline=True
        fingerprint={"test":"no model"}
    class FallbackASR:
        last_cache_hit=False
        def __init__(self,model,device,*_a,**_kw):
            self.device=device
            self.fingerprint={"device":device}
        def cached(self,*_a,**_kw):
            calls.append(("cached",self.device))
            if self.device=="cuda":
                raise RuntimeError("fixture CUDA inference failure")
            return [TranscriptSegment(0,1000,"hello")],tmp_path/"transcript.json"
        def release_idle_cuda_engine(self):
            calls.append(("release",self.device))
            assert self.device=="cpu"
            return {"state":"not_cuda"}
    class PlanningReached(Exception):
        pass
    def stop(**kw):
        assert kw["transcript"][0].text=="hello"
        assert calls==[("cached","cuda"),("cached","cpu"),("release","cpu")]
        raise PlanningReached
    monkeypatch.setattr(pipeline,"LocalTranscriber",FallbackASR)
    monkeypatch.setattr(pipeline,"probe",lambda _:{"duration_ms":10000,"streams":[{"codec_type":"audio"}]})
    monkeypatch.setattr(pipeline,"_audio_curve",lambda *args:([],False))
    monkeypatch.setattr(batch,"plan",stop)
    with pytest.raises(PlanningReached):
        pipeline.process(source,tmp_path/"output",rights_ref="synthetic regression",transcribe=True,
                         asr_device="cuda",requirements=req,evolution_provider=Director())


def test_release_does_not_swallow_interruption(monkeypatch):
    model=FakeWhisper()
    tr=transcriber_with(model)
    def cancelled(**_):
        raise InterruptedError("cancelled")
    monkeypatch.setattr(model,"unload_model",cancelled)
    with pytest.raises(InterruptedError):
        tr.release_idle_cuda_engine()
    assert "engine" in tr.__dict__
