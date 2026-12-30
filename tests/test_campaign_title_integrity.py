"""Trace campaign title abstentions without manufacturing eligible content."""
import json
from pathlib import Path

import pytest

from chomp.cast import campaign_title, campaign_title_resolution
from chomp.clipcontrol import ClipControl
from chomp.framing import FramingPlan
from chomp.models import TimedWord, TranscriptSegment
from chomp.studio.campaign import campaign_readiness
from chomp.studio.video_review import annotate


def test_campaign_selector_traces_rejections_without_restoring_bad_model_quote():
    low=TranscriptSegment(0,1500,"Did you win?",
        words=(TimedWord(0,500,"Did",.9),TimedWord(500,1000,"you",.1),
               TimedWord(1000,1500,"win?",.9)))
    dirty=TranscriptSegment(1600,3000,"A fucking great idea.")
    incomplete=TranscriptSegment(3100,4500,"I think the one who")
    safe=TranscriptSegment(4600,6000,"We had another chance!")
    unsafe=[low,dirty,incomplete]
    decision=campaign_title_resolution(unsafe,0,6000,None,"Did you win?")
    assert decision["title"] is None and decision["reason"]=="no_safe_complete_quote"
    assert decision["rejections"]=={"incomplete_sentence":1,"low_confidence":1,"profanity":1}
    assert decision["suggestion_status"]=="no_safe_match" and decision["safe_candidates"]==0
    recovered=campaign_title_resolution([*unsafe,safe],0,6000,None,"Did you win?")
    assert recovered["title"]=="We had another chance!"
    assert recovered["safe_candidates"]==1 and recovered["suggestion_status"]=="not_selected"
    assert campaign_title([*unsafe,safe],0,6000,None,"Did you win?")==recovered["title"]
    assert campaign_title_resolution([safe],0,1000,None,None)["reason"]=="no_contained_speech"


@pytest.mark.parametrize("quote,present",[("We had another chance!",True),("I think the one who",False)])
def test_title_request_resolution_render_and_reviewable_draft(tmp_path,monkeypatch,quote,present):
    from chomp import cast,clipwork
    monkeypatch.setattr(cast,"identify_card",lambda *a:None)
    hooks=[]
    def render(source,path,*a,**kw):
        hooks.append(kw["hook"]);path.write_bytes(b"mock encoded output")
        return {"inspection":{"duration_ms":8000,"mean_dbfs":-20,
                              "loudness":{"true_peak_dbtp":-2}}}
    monkeypatch.setattr(clipwork,"render_preview",render)
    req=ClipControl(mode="STORY",onscreen_title=True,cast_directory=("Alice - @alice",),
                    captions=False,layout="fit")
    row=clipwork.create_clip(tmp_path,tmp_path,"draft",source=tmp_path/"source.mp4",
        source_id="fixture",rights_ref="test",start_ms=0,end_ms=8000,duration_ms=9000,
        transcript=[TranscriptSegment(1000,4000,quote)],transcript_path=None,transcript_sha256=None,
        framing=FramingPlan("fit",None),render=True,title=quote,title_source="cited_dialogue",
        requirements=req)
    trace=row["title_resolution"]
    assert trace["requested"] and trace["input_title_present"] and not trace["creator_card_confirmed"]
    assert trace["resolver"]=="campaign_complete_quote"
    assert trace["resolved"] is present and trace["rendered"] is present
    assert bool(row["onscreen_title"]) is present
    assert hooks==[quote if present else None]
    assert row["preview"] and row["visual_disposition"]=="NEEDS_REVIEW"
    assert json.loads(Path(row["edit_spec"]).read_text())["title_resolution"]==trace
    if not present:
        assert trace["rejections"]["incomplete_sentence"]==1
        assert trace["reason"]=="no_safe_complete_quote"


def profile():
    return {"campaign":{"creators":["Alice"]},"rules":[
        {"target":"text.onscreen_title","operator":"eq","value":True,"state":"confirmed","scope":{}},
        {"target":"text.creator_first","operator":"eq","value":True,"state":"confirmed","scope":{}}
    ]}


def test_campaign_blockers_do_not_change_technical_draft_or_non_campaign_behavior():
    row={"index":1,"start_ms":0,"end_ms":8000,"has_video":True,"captions":False,
         "warnings":[],"width":540,"height":960,"visual_disposition":"NEEDS_REVIEW",
         "onscreen_title":None,"closing_cta":"","cast_card":None,
         "title_resolution":{"requested":True,"resolved":False,"rejections":{"low_confidence":1}}}
    readiness=campaign_readiness(profile(),row)
    assert readiness["state"]=="blocked" and readiness["campaign_ready"] is False
    assert {x["code"] for x in readiness["blocking_reasons"]}=={"required_title_missing","creator_unverified"}
    annotate([row],profile(),{"onscreen_title":True,"aspect":"9:16"})
    assert row["has_video"] and row["visual_disposition"]=="NEEDS_REVIEW"
    assert row["campaign_readiness"]==readiness
    assert any("low confidence" in x for x in row["video_review"]["notes"])
    assert campaign_readiness(None,row) is None
    valid={**row,"onscreen_title":"Alice had another chance",
           "cast_card":{"name":"Alice","handle":"@alice","frames_ms":[100,800]}}
    assert campaign_readiness(profile(),valid)=={
        "state":"manual_review_required","campaign_ready":False,"blocking_reasons":[]}
    wrong={**valid,"onscreen_title":"Another person had a chance"}
    assert [x["code"] for x in campaign_readiness(profile(),wrong)["blocking_reasons"]]==["creator_first_title_missing"]
    malformed={**valid,"cast_card":{"name":"Alice","handle":"@alice","frames_ms":[100,100]}}
    assert campaign_readiness(profile(),malformed)["state"]=="blocked"
