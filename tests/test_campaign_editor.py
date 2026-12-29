"""End-to-end document settings and evidence checks without private campaign files."""
from io import BytesIO
from hashlib import sha256
import pytest

from chomp.clipcontrol import ClipControl
from chomp.models import TranscriptSegment
from chomp.studio.campaign_import import extract_documents, extract, apply_video_settings
from chomp.studio.campaign import check
from chomp.story import grounded_headline
from chomp.media import _hook_ass


def pdf_brief():
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=612,height=792)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 40 740 Td (9:16 vertical format.) Tj 0 -20 Td "
                    b"(Every clip must have an onscreen title.) Tj 0 -20 Td "
                    b"(Use CTA in every clip including on screen) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    raw = BytesIO()
    writer.write(raw)
    return raw.getvalue()


def test_real_pdf_and_strategy():
    pdf=pdf_brief()
    result=extract_documents([("rules.pdf",pdf),("strategy.md",b"- Strong reactions, unexpected turns\n"
        b"Hook within the first 2 seconds. Fast-moving, subtitled, social-first.\n"
        b"4. CTAs\n- Watch the full series\n- Watch episode 2 now\n- Download the app")])
    requirements=ClipControl.parse(apply_video_settings(result,{}))
    assert requirements.onscreen_title and requirements.aspect=="9:16"
    assert requirements.closing_cta=="Watch the full series"
    assert requirements.alternate_ctas==["Download the app"]
    assert not requirements.captions
    assert "strong reactions" in requirements.instructions and "2 seconds" in requirements.instructions
    check(result["profile"],requirements,None)
    with pytest.raises(ValueError,match="onscreen"):
        check(result["profile"],ClipControl(),None)
    evidence = result["profile"]["rules"][0]["evidence"][0]
    assert evidence["locator"]=="rules.pdf p. 1" and evidence["sha256"]==sha256(pdf).hexdigest()


def test_no_reversing_negative_rules_or_applying_examples():
    result=extract("No on-screen CTA. Every clip must have an onscreen title. No on-screen titles.")
    assert "title" in result["conflicts"]
    with pytest.raises(ValueError,match="Conflicting"):
        apply_video_settings(result,{})
    result=extract("Title examples: You must have an on-screen title.\nNo on-screen CTA.")
    assert not apply_video_settings(result,{"closing_cta":"Visit the show"})["closing_cta"]


def test_dialogue_only_is_a_strict_mode():
    with pytest.raises(ValueError):
        ClipControl(dialogue_only=True)
    with pytest.raises(ValueError):
        ClipControl(mode="STORY",dialogue_only=True,use_yolox=True)


def test_dialogue_routing_with_semantic_evidence(monkeypatch):
    import numpy as np
    from chomp.batch_director import dialogue_priority
    class Encoder:
        fingerprint={"model":"fixture"}
        def __init__(self,*args):pass
        def encode(self,phrases):
            return np.array([[1.0 if "surprise" in line else 0.0] for line in phrases])
    monkeypatch.setattr("chomp.evolution_memory.MiniLM",Encoder)
    speech=[TranscriptSegment(2000,6000,"This is a routine check of our audio."),
            TranscriptSegment(96000,101000,"The surprise was waiting just behind that door.")]
    config=ClipControl(mode="STORY",instructions="surprise")
    scores,report=dialogue_priority(speech,config,True,0,45000,3)
    assert scores=={2:1} and report["matches"][0]["scene"]==3
    assert dialogue_priority(speech,config,None,0,45000,3)[0]=={}


def test_only_continuous_quotes_in_the_cut():
    cues=[TranscriptSegment(1000,3000,"Why did you leave early?")]
    assert grounded_headline("Why did you leave early?",cues,0,4000)
    assert not grounded_headline("Why did you leave early?",cues,2000,4000)
    assert not grounded_headline("You did leave early",cues,0,4000)
    assert not grounded_headline("Maya left early",cues,0,4000)


def test_closing_clock_and_text_validation():
    assert "0:00:57.20,0:01:00.00" in _hook_ass("Watch this show",540,960,100,60000,closing=True)
    with pytest.raises(ValueError):
        ClipControl(closing_cta="test{tag}")


def test_wrong_interval_and_changed_video_rejected(tmp_path):
    from chomp.artifacts import write_json,digest_file
    from chomp.studio.campaign import verify_export
    plan,video=tmp_path/"edit.json",tmp_path/"draft.mp4"
    write_json(plan,dict(source_id="original",source_start_ms=42000,source_end_ms=51000))
    video.write_bytes(b"draft")
    row={"_edit_spec":str(plan),"_source_id":"original","start_ms":22000,"end_ms":31000,
         "_hashes":{"edit_spec":digest_file(plan),"preview":digest_file(video)}}
    with pytest.raises(ValueError,match="interval"):
        verify_export(tmp_path,row,video)
    row.update(start_ms=52000,end_ms=61000,_offset=10000)
    verify_export(tmp_path,row,video)
    with pytest.raises(ValueError,match="CTA"):
        verify_export(tmp_path,{**row,"closing_cta":"Not in the video"},video)
    with pytest.raises(ValueError,match="cast"):
        verify_export(tmp_path,{**row,"cast_card":{"name":"missing"}},video)
    video.write_bytes(b"wrong")
    with pytest.raises(ValueError,match="changed"):
        verify_export(tmp_path,row,video)


def test_printed_handle_requires_repeated_unambiguous_name():
    from chomp.cast import match_labels, campaign_title
    profile = extract("Cast Handles\nAlice — @alice_42\nElla — @ellab\nTag the show on each platform: @show")["profile"]
    directory = profile["campaign"]["creators"]
    assert len(directory)==2 and not any(r["target"]=="post.mentions" for r in profile["rules"])
    labels = {500:"ALICE @alice-42",1250:"Alice @alice_42"}
    card = match_labels(directory,labels)
    assert card == dict(name="Alice",handle="@alice_42",frames_ms=[500,1250])
    assert not match_labels(directory,{500:labels[500]})
    assert not match_labels(directory,{**labels,2900:"Ella @ellab"})
    assert not match_labels(directory,{500:"ALICE",1250:"@alice_42"})
    lines=[TranscriptSegment(1000,2500,"That was a second try!")]
    assert campaign_title(lines,0,3000,card,"invented claim")=="Alice — That was a second try!"
    assert campaign_title(lines,2500,3000,card,"invented claim") is None


def test_short_cast_card_retry_preserves_independent_evidence(monkeypatch):
    from chomp import cast
    directory = ["Alex - @alex_live", "Jordan - @jordan_tv"]
    first = {1850: "ALEX @alex live"}
    enhanced = {1400: "ALEX @alex-live", 1850: "Alex @alex_live"}

    def read(source, times, *, high_contrast=False):
        assert all(1000 <= t < 2200 for t in times)
        labels = enhanced if high_contrast else first
        return {t: labels[t] for t in times if t in labels}

    monkeypatch.setattr(cast, "read_labels", read)
    assert cast.identify_card(directory, "movie", 1000, 2200) == {
        "name": "Alex", "handle": "@alex_live", "frames_ms": [1400, 1850]}
    first[1850] = "Jordan @jordan_tv"
    assert cast.identify_card(directory, "movie", 1000, 2200) is None
    first[1850] = "ALEX @alex_live"
    enhanced.pop(1400)
    assert cast.identify_card(directory, "movie", 1000, 2200) is None
    assert cast.match_labels(directory, {100: "Alex", 200: "Alex"},
                             {100: "@alex_live", 200: "@alex_live"}) is None


def test_automatic_dialogue_windows_avoid_dangling_edges():
    from chomp.dialogue import windows,edge_warnings
    cue = [(0,1500,"During the show,"),(1500,3000,"a new challenge began."),
           (3500,5400,"She had one last chance."),(5500,6800,"She stopped"),
           (6800,8000,"when time ran out."),(8200,9200,"Wait, I won!")]
    lines = {f"T{i}":v for i,v in enumerate(cue)}
    options = windows(lines,{"E0":{"turn_id":"T3"}},(5000,10000),8000)
    assert options and all(first!="T1" and last!="T3" for _,first,_,last in options.values())
    data = [TranscriptSegment(*v) for v in cue]
    assert len(edge_warnings(data,1500,6800))==2
    assert not edge_warnings(data,0,9200)
    assert not windows(lines,{"E0":{"turn_id":"T3"}},(10000,11000),10000)


def test_distant_answer_is_not_paired_to_opening_question():
    from chomp.dialogue import windows,edge_warnings
    cue = [(0,1300,"You took it?"),(1400,9100,"I was waiting for my turn."),
           (9200,10500,"Are you leaving?"),(10900,11900,"Yes, yes.")]
    assert not windows({f"T{i}":v for i,v in enumerate(cue)},{"E0":{"turn_id":"T0"}},(10500,12000),11800)
    assert "later question" in edge_warnings([TranscriptSegment(*v) for v in cue],0,11900)[0]


def test_caption_token_joining():
    from chomp.captions import _word_text
    from types import SimpleNamespace
    words = [SimpleNamespace(text=w) for w in ("y","'all","re","-record","that")]
    assert _word_text(words) == "y'all re-record that"


def test_audit_separates_coverage_selection_and_export():
    from tools.audit_story import audit
    reference = dict(source_id="vod",events=[dict(label="goal",times_ms=[900,1000,1800,2800,3000])])
    packet = dict(central=[0,4000],review_status="response_received",
                  windows={"W0":["E0","A","B","C"]},review_evidence={"A":[900,1200],"C":[2700,2900]},
                  outcomes={"E0":{"status":"complete","interval":[900,2500]}})
    report = dict(packets=[packet],calls=2,scenes=1)
    manifest = dict(source_id="vod",duration_ms=5000,clips=[dict(candidate=dict(start_ms=900,end_ms=2500))])
    result = audit(manifest,report,reference)["targets"][0]
    assert result == dict(label="goal",reviewed=True,available=True,chosen=False,exported=False)
    with pytest.raises(ValueError,match="another recording"):
        audit(manifest,report,dict(reference,source_id="different"))


def test_resume_transcription_after_interruption(tmp_path,monkeypatch):
    from chomp.asr import LocalTranscriber
    transcriber = LocalTranscriber()
    transcriber.__dict__["fingerprint"] = {"model":"test"}
    calls = []
    updates = []
    def transcribe(media,start,end,track,*,words):
        calls.append(start)
        if len(calls)==2:
            raise InterruptedError
        return [dict(start_ms=start+3000,end_ms=start+4000,text="Speech")]
    monkeypatch.setattr(transcriber,"transcribe",transcribe)
    def run():
        return transcriber.cached(tmp_path,tmp_path/"test.mp4","source",600000,0,words=True,
                                  progress=lambda done,total: updates.append((done,total)))[0]
    with pytest.raises(InterruptedError):
        run()
    assert updates == [(240000,600000)]
    updates.clear()
    assert [s.start_ms for s in run()]==[3000,241000,481000]
    assert updates == [(240000,600000),(480000,600000),(600000,600000)]
    updates.clear()
    assert len(run())==3 and calls==[0,238000,238000,478000] and transcriber.last_cache_hit
    assert updates == []
