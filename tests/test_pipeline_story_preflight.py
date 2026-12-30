"""Visual STORY mode without optional YOLOX must reach ordinary planning."""
import json

import pytest

from chomp import batch, pipeline
from chomp.clipcontrol import ClipControl


def test_visual_story_no_yolox_reaches_planning(tmp_path,monkeypatch):
    source=tmp_path/"fixture.mp4"
    source.write_bytes(b"synthetic source")
    transcript=tmp_path/"transcript.json"
    transcript.write_text(json.dumps({"segments":[{"start_ms":0,"end_ms":1000,"text":"hello"}]}))
    req=ClipControl(mode="STORY",clips=1,layout="fit",source_end_ms=10000,
                    reasoning_calls=2,use_yolox=False,dialogue_only=False)
    class InertDirector:
        timeline=True
        fingerprint={"test":"no model"}
        def complete_structured_frames(self,*args,**kwargs):
            raise AssertionError("No model call in this regression")
    class PlanningReached(Exception):
        pass
    def plan(**kwargs):
        assert kwargs["weights"] is None
        assert kwargs["requirements"]==req
        assert kwargs["transcript"][0].text=="hello"
        raise PlanningReached
    monkeypatch.setattr(pipeline,"probe",lambda _:{"duration_ms":10000,"streams":[{"codec_type":"audio"}]})
    monkeypatch.setattr(pipeline,"_audio_curve",lambda *args:([],False))
    monkeypatch.setattr(batch,"plan",plan)
    with pytest.raises(PlanningReached):
        pipeline.process(source,tmp_path/"output",rights_ref="synthetic regression",transcript_path=transcript,
                         requirements=req,evolution_provider=InertDirector(),render=False)
