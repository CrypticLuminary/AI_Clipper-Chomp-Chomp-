from pathlib import Path
from threading import Event
import json
import wave

import pytest

from chomp.clipcontrol import ClipControl
from chomp.evolution import EvolutionConfig
from chomp.finishing import effects
from chomp.story_provider import LocalDirector
from chomp.story import SPOTS
from chomp.studio import rolling
from chomp.studio.campaign import check, validate
from chomp.studio.campaign_import import extract
from chomp.studio.jobs import Store
from chomp.streambridge.youtube import section_args

URL = "https://www.youtube.com/watch?v=abcdefghijk"


def test_job_timing_tracks_reentered_stage(tmp_path, monkeypatch):
    from chomp.studio import jobs

    timestamps = iter(f"2026-12-13T00:00:0{second}+00:00" for second in range(4))
    monkeypatch.setattr(jobs, "utc", lambda: next(timestamps))
    store = Store(tmp_path)
    jid = "a" * 32
    store.folder(jid).mkdir(parents=True)

    entered = store.update(jid, stage="running_story_editor")
    same_stage = store.update(jid, stage="running_story_editor", progress={"model": "4b"})
    store.update(jid, stage="checking_story_context")
    reentered = store.update(jid, stage="running_story_editor", progress={"model": "9b"})

    assert same_stage["stage_started_at"] == entered["created_at"]
    assert reentered["stage_started_at"] == reentered["updated_at"] == "2026-12-13T00:00:03+00:00"
    assert [event["stage"] for event in reentered["events"]] == ["running_story_editor", "checking_story_context"]


def test_story_inference_preserves_timeline_progress(tmp_path):
    store = Store(tmp_path)
    jid = "a" * 32
    store.folder(jid).mkdir(parents=True)
    scene = {"scene_number": 7, "scenes_total": 12, "scenes_reviewed": 1, "section": 1, "sections": 2}
    store.update(jid, stage="reviewing_scenes", progress={**scene, "investigated": 2})
    store.update(jid, stage="verifying_model", progress={"model": "4b"})
    store.update(jid, stage="loading_model", progress={"model": "4b"})
    store.update(jid, stage="checking_story_context", progress={"candidates": 2})
    run = store.update(jid, stage="running_story_editor", progress={"model": "4b"})
    assert run["progress"] == {**scene, "model": "4b"}

    store.update(jid, stage="waiting_for_editor", progress={"section": 2, "sections": 2})
    next_section = store.update(jid, stage="loading_model", progress={"model": "9b"})
    assert next_section["progress"] == {"model": "9b"}


def test_campaign_profile_provenance_and_enforcement():
    brief = ("Deliver 2 clips.\nMinimum 1080p.\nInclude #Example and @Creator\n"
             "Clips must be 10-30 seconds.\nNo sound effects.")
    profile = validate(extract(brief)["profile"])
    assert profile["rules"][2]["value"]==["#Example"]
    assert len(profile["rules"][0]["evidence"][0]["sha256"])==64
    req = ClipControl(clips=2,resolution=1080,min_ms=10000,max_ms=30000)
    check(profile, req, None)
    with pytest.raises(ValueError,match="resolution"):
        check(profile,ClipControl(clips=2),None)
    with pytest.raises(ValueError,match="forbids"):
        check(extract("No AI editing.")["profile"],req,None)
    profile["sources"] = [dict(platform="youtube",media_id="abcdefghijk",url=URL,channel_id=None,
        event_date=None,timezone=None,rights_state="confirmed",evidence=[],
        intervals=[dict(start_ms=9989000,end_ms=10089000,boundary_state="confirmed")])]
    from dataclasses import replace
    req = replace(req,source_start_ms=9989000,source_end_ms=10089000)
    check(profile,req,URL)
    with pytest.raises(ValueError,match="interval"):
        check(profile,replace(req,source_start_ms=9988999),URL)
    with pytest.raises(ValueError,match="match"):
        check(profile,req,URL[:-1]+"z")


def test_local_timeline_uses_direct_images_and_cited_turns(monkeypatch):
    provider=LocalDirector()
    def call(endpoint,timeout,payload=None):
        if endpoint=="/v1/models":
            return {"data":[{"id":"test"}]}
        schema=payload["response_format"]["json_schema"]["schema"]
        assert schema["properties"]["events"]["items"]["properties"]["turn"]["enum"] == ["T1","F1"]
        parts=payload["messages"][0]["content"]
        assert [p["type"] for p in parts]==["text","text","image_url","text","image_url","text"]
        assert "F0 at 50ms" in parts[1]["text"]
        assert "T1" in parts[3]["text"] and "F1" in parts[3]["text"]
        return {"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}
    monkeypatch.setattr(provider,"request",call)
    data=dict(central=[100,200],speech={"T1":[102,180,"reversal",None]},frames={"F0":[50,51],"F1":[150,151]})
    provider.complete_structured_frames(json.dumps(data),SPOTS,[b"early",b"late"],timeout=20)
    assert "enum" not in SPOTS["properties"]["events"]["items"]["properties"]["turn"]


def test_rolling_select_ignores_a_higher_score_framing_diagnostic():
    candidate = dict(start_ms=1000,end_ms=9000,anchor_ms=3000,score=.5)
    draft = dict(preview="draft.mp4",visual_disposition="NEEDS_REVIEW",
                 candidate=candidate,window_start_ms=0)
    diagnostic = dict(draft,preview="diagnostic.mp4",visual_disposition="NEEDS_FRAMING",
                      candidate=dict(candidate,score=.9))
    req = ClipControl(mode="EXACT",clips=1)

    assert rolling.select([draft,diagnostic],req)==[draft]


@pytest.mark.parametrize("diagnostics_only",[False,True])
def test_sections_in_source_time_and_prefetch(tmp_path,monkeypatch,diagnostics_only):
    assert list(rolling.windows(0,80,30,5))==[(0,30),(25,55),(50,80)]
    cmd = section_args(["yt-dlp","--max-filesize","20","--",URL],1000,901234)
    assert "*1.000-901.234" in cmd and "--max-filesize" not in cmd
    store=Store(tmp_path)
    jid="a"*32
    store.folder(jid).mkdir(parents=True)
    second=Event()
    fetched=[]
    def download(source,dest,*args,section):
        dest.write_text(str(section))
        fetched.append(section)
        if section[0]>=600000:
            second.set()
    monkeypatch.setattr(rolling.youtube,"download",download)
    def verify(path,**kwargs):
        a,b = json.loads(path.read_text().replace("(","[").replace(")","]"))
        return dict(duration_ms=b-a,streams=[dict(codec_type="video",height=720)])
    def assemble(parts,dest,reserve):
        assert all(path.exists() for path,_ in parts)
        dest.write_text("[0,600000]")
    monkeypatch.setattr(rolling,"verify_local",verify)
    monkeypatch.setattr(rolling,"join",assemble)
    wanted=[]
    def process(media,*args,**kwargs):
        assert second.wait(5)
        assert media.exists()
        wanted.append(kwargs["requirements"].clips)
        if diagnostics_only:
            clips=[dict(preview=f"diagnostic-{i}",visual_disposition="NEEDS_FRAMING",
                        candidate=dict(start_ms=1000+i*10000,end_ms=9000+i*10000,
                                       anchor_ms=3000+i*10000,score=80)) for i in range(3)]
        else:
            # Older manifests did not include a visual disposition.
            clips=[dict(preview="done",candidate=dict(start_ms=1000,end_ms=9000,
                                                      anchor_ms=3000,score=80))]
        return dict(job_id="test",candidate_count=len(clips),clips=clips)
    monkeypatch.setattr(rolling,"process",process)
    req=ClipControl(mode="EXACT",clips=4 if diagnostics_only else 2)
    cfg=dict(source=URL,section_minutes=10,context_minutes=1,rights_ref="test")
    monkeypatch.setattr(rolling.youtube,"duration",lambda *a:1140000)
    result,path=rolling.run(store,jid,cfg,req,EvolutionConfig(),None,lambda *a,**kw:None)
    saved=json.loads(path.read_text(encoding="utf-8"))
    count=saved["count_result"]
    assert count==result["count_result"]
    assert store.status(jid)["produced"]==count["produced"]
    store.update(jid,manifest=str(path))
    studio=store.clips(jid)
    assert studio["count_result"]==count
    assert len(studio["clips"])==count["produced"]
    if diagnostics_only:
        assert result["clips"]==[]
        assert (count["requested"],count["produced"],count["shortfall"])==(4,0,4)
        assert count["framing_diagnostics"]==6
        assert [r["candidate"]["start_ms"] for r in saved["framing_diagnostics"]]==[
            1000,11000,21000,541000,551000,561000]
        assert wanted==[3,4]  # Diagnostics do not consume the next section's quota.
    else:
        assert [r["candidate"]["start_ms"] for r in result["clips"]]==[1000,541000]
        assert (count["produced"],count["shortfall"],count["framing_diagnostics"])==(2,0,0)
    assert fetched==[(0,540000),(540000,600000),(600000,1140000)]
    assert not list(store.folder(jid).glob("section*"))
    assert not list(store.folder(jid).glob("carry-*"))


def test_payoff_sound_only_on_evidence(tmp_path):
    req=ClipControl(mode="STORY",cue="auto")
    record={"boundary":{"citations":[["F0",0],["T1",2000],["F4",3500],["F9",11000]],"mood":"off"}}
    assert not effects(tmp_path,record,req,0,11500)
    record["boundary"]["mood"]="surprise"
    cue,=effects(tmp_path,record,req,0,11500)
    assert cue.at_ms==3500 and cue.gain_db<0
    with wave.open(cue.path) as f:
        assert f.getnframes()>1000

