from copy import deepcopy

from chomp.studio.campaign_import import extract,apply_video_settings
from chomp.studio.video_review import annotate,receipt


def test_priority_subtitles_and_short_opening_do_not_override_duration():
    result=extract("""Episode Clips (priority format)
    Hook within the first 2 seconds. Fast-moving, subtitled, social-first.
    Meme Style
    Use a relatable reaction.
    3. Titles and hooks
    Start your clip with a slight build up in 3-5 secs.
    Make sure the creator name is first with your on screen title.
    Every clip must have an onscreen title.
    """)
    req=apply_video_settings(result, {"min_ms":12000,"max_ms":40000})
    assert req["captions"] and req["onscreen_title"]
    assert req["min_ms"]==12000 and req["max_ms"]==40000
    assert result["creator_first"] and result["selected_format"]=="Episode Clips"
    assert "3 to 5 seconds" in req["instructions"]
    assert not apply_video_settings(extract("Optional subtitled examples"),{}).get("captions")
    assert not apply_video_settings(extract("Episode Clips (priority format)\nMeme Style\nSubtitled"),{}).get("captions")
    assert "captions" in extract("Episode Clips (priority format)\nSubtitled.\nNo subtitles.")["conflicts"]


def draft(i,start):
    return dict(index=i,start_ms=start,end_ms=start+11000,width=1080,height=1920,has_video=True,
                onscreen_title="Alex wins again!",closing_cta="Watch the show",captions=True,
                warnings=[],audio_mean_dbfs=-19.5)


def test_check_actual_edited_rows_and_distinguish_seen_from_rendered(tmp_path):
    profile=extract("Every clip must have an onscreen title.\nCreator name first with your on screen title.\n"
                    "Use CTA in every clip including on screen.\n9:16 vertical format.")["profile"]
    a,b=draft(1,5000),draft(2,0)
    b.update(cast_card={"name":"Alex"},overlay_check={"title":{"matched":True},"cta":{"matched":False}})
    annotate([a,b],profile,{})
    assert a["video_review"]["checks"]["title"]=="rendered"
    assert a["video_review"]["checks"]["creator"]=="verify name"
    # Naming Alex in the title is not itself proof of creator identity.
    assert b["video_review"]["checks"]["creator"]=="verify name"
    assert b["campaign_readiness"]["state"]=="blocked"
    assert b["video_review"]["checks"]["title"]=="seen"
    assert b["video_review"]["checks"]["cta"]=="check text"
    blocker = "Campaign blocked: Creator name and handle are not verified"
    assert set(b["video_review"]["notes"])=={
        "Repeated closing line","Repeated title","Overlaps another cut",blocker}
    assert receipt(tmp_path,"hash",b)!=receipt(tmp_path,"other",b)
    revised=deepcopy(b)
    revised.update(onscreen_title="New title",closing_cta="Other ending",start_ms=16000,end_ms=27000)
    assert receipt(tmp_path,"hash",b)!=receipt(tmp_path,"hash",revised)
    annotate([a,revised],profile,{})
    assert revised["video_review"]["notes"]==[blocker]
    revised.update(cast_card={"name":"Alex","handle":"@alex","frames_ms":[16000,17000]})
    annotate([a,revised],profile,{})
    assert revised["video_review"]["checks"]["creator"]=="verify name"
    assert revised["campaign_readiness"]["blocking_reasons"][0]["code"]=="creator_first_title_missing"
    revised["onscreen_title"]="Alex tries another approach"
    annotate([a,revised],profile,{})
    assert revised["video_review"]["checks"]["creator"]=="matched"
    assert revised["campaign_readiness"]["state"]=="manual_review_required"
    assert not revised["video_review"]["notes"]


def test_missing_render_and_scoped_rules_do_not_pass():
    row=draft(1,0)
    row.update(has_video=False,onscreen_title=None,captions=False,closing_cta="",audio_mean_dbfs=None)
    profile=extract("Every clip must have an onscreen title.\nSubtitles required.")["profile"]
    annotate([row],profile,{})
    checks=row["video_review"]["checks"]
    assert checks["title"]==checks["frame"]==checks["captions"]=="missing"
    assert checks["audio"]=="review"
    for rule in profile["rules"]:
        rule["scope"]={"destination":"other"}
    annotate([row],profile,{})
    assert row["video_review"]["checks"]["captions"]=="off"
