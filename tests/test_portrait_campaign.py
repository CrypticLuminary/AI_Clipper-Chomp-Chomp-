import json
import shutil
import subprocess
from pathlib import Path

import pytest

from chomp.batch import Cut, dialogue_risk, dialogue_score, schedule
from chomp.captions import build_captions, _portrait_phrase
from chomp.finishing import portrait_ass
from chomp.models import TimedWord, TranscriptSegment
from chomp.story import SPOTS
from chomp.story_provider import LocalDirector


def test_safe_portrait_captions():
    assert _portrait_phrase("So during the challenge,") == "So during the challenge,"
    assert _portrait_phrase("We were waiting, then she ran.") == "We were waiting,\nthen she ran."
    srt = "1\n00:00:00,010 --> 00:00:02,990\nHello\n{\\pos(0,0)}\n"
    for location, y in [("lower",1171), ("upper",509), ("middle",931)]:
        script = portrait_ass(srt,1080,1920,"minimal",location)
        assert "0:00:00.01,0:00:02.99" in script
        assert rf"\pos(497,{y})\b700\fs71" in script
        assert script.count(r"\pos") == 1
        assert r"Hello\N(" in script and "&H00FFFFFF" in script


def test_deduplicate_only_exact_opening_caption_fully_covered_by_title():
    srt = "1\n00:00:00,000 --> 00:00:01,200\nDid you see that?\n\n2\n00:00:02,000 --> 00:00:03,000\nI did!\n"
    def count(text, title):
        return portrait_ass(text,1080,1920,"minimal","lower",opening=title).count("Dialogue:")
    assert count(srt, "Did you see that?") == 1
    assert count(srt, "Did you see?") == 2
    assert count(srt.replace("01,200","01,700"),"Did you see that?") == 2


def test_portrait_balances_speed_at_real_word_boundaries():
    text = "This is our chance, we have to make the most of it"
    words = tuple(TimedWord(i * 190, (i + 1) * 190, token)
                  for i, token in enumerate(text.split()))
    end = words[-1].end_ms
    segment = TranscriptSegment(0, end, text, words=words)
    result = build_captions([segment], 0, end, end, portrait=True)
    assert result.count == 2 and not result.warnings
    cues = [cue.splitlines() for cue in result.text.strip().split("\n\n")]
    assert " ".join(line for cue in cues for line in cue[2:]) == text
    assert [cue[1] for cue in cues] == [
        "00:00:00,000 --> 00:00:01,140", "00:00:01,140 --> 00:00:02,280"]


def test_portrait_preserves_unavoidably_fast_final_phrase():
    segment = TranscriptSegment(0, 260, "Let's do it.")
    result = build_captions([segment], 0, 260, 260, portrait=True)
    assert "00:00:00,000 --> 00:00:00,260\nLet's do it." in result.text
    assert any("reading-speed" in warning for warning in result.warnings)


def test_silence_only_for_hold():
    spans = [(1000,1200,"Run!"), (1350,1550,"Wait!"), (2000,2200,"Stop!")]
    segments = [TranscriptSegment(a,b,t,words=(TimedWord(a,b,t),)) for a,b,t in spans]
    result = build_captions(segments,1000,2300,3000,portrait=True)
    assert result.count == 3
    assert [line for line in result.text.splitlines() if "-->" in line] == [
        "00:00:00,000 --> 00:00:00,350", "00:00:00,350 --> 00:00:00,850",
        "00:00:01,000 --> 00:00:01,300"]


def test_timing_reads_only_original_verified_srt(tmp_path):
    from hashlib import sha256
    from chomp.studio.video_review import caption_review
    path = tmp_path/"export.srt"
    data = b"1\r\n00:00:00,000 --> 00:00:02,000\r\nHi.\r\n\r\n2\r\n00:00:02,010 --> 00:00:02,210\r\nWait a minute!"
    path.write_bytes(data)
    row = dict(captions_srt=str(path),artifact_sha256={"captions_srt":sha256(data).hexdigest()})
    timing = caption_review(tmp_path,row)
    assert timing["at_ms"] == 2010 and timing["count"] == 2 and timing["flagged"] == 1
    path.write_bytes(data+b"changed")
    assert caption_review(tmp_path,row) is None


def test_music_only_deprioritized_for_dialogue_briefs():
    intro = "The beat dropped and the verse began. Let's welcome the next artist."
    assert dialogue_risk(intro,"Prefer confrontations")
    assert not dialogue_risk(intro,"Prefer confrontations and music")
    assert not dialogue_risk(intro,"")
    assert not dialogue_risk("Why do you always beat me at chess?", "Prefer interactions")


def test_rank_preserves_cuts_and_does_not_drop_requested_count():
    top = Cut(0,15000,5000,100,"story","stage")
    other = Cut(20000,35000,25000,80,"story","dialogue")
    brief = "Prefer arguments"
    lyrics = "music and cadence " * 17
    assert dialogue_score(top,lyrics,"Prefer music") == top
    ranked = dialogue_score(top,lyrics,brief)
    assert schedule([ranked,other],1) == [other]
    assert schedule([ranked,other],2) == [other,ranked]
    intro = dialogue_score(top,"Welcome the next verse on this beat!",brief)
    assert schedule([intro,other],1) == [intro]
    assert (ranked.start,ranked.end,ranked.anchor) == (top.start,top.end,top.anchor)


def test_cache_is_local_to_identical_source_prompt_and_runtime(tmp_path):
    provider = LocalDirector()
    provider.__dict__["fingerprint"] = {"model":"test"}
    provider.dialogue_cache = (tmp_path, "runtime")
    provider.source_id = "video"
    calls = []
    def request(*args):
        calls.append(1)
        content = json.dumps({"events":[{"turn":"T0","change":"reaction","interest":3}]})
        return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
    provider.request = request
    def ask(prompt="hello"):
        assert provider.complete_structured_frames(prompt, SPOTS, [], timeout=10).decision["events"]
    ask()
    ask()
    assert len(calls) == provider.cache_hits == 1
    next(tmp_path.glob("*.json")).write_text("broken")
    ask()
    ask("changed")
    provider.source_id = "new"
    ask()
    provider.dialogue_cache = (tmp_path,"runtime2")
    ask()
    assert len(calls) == 5


@pytest.mark.skipif(not shutil.which("node"), reason="Node required to exercise Studio controls")
def test_studio_video_check_buttons():
    js = (Path(__file__).parents[1]/"chomp/studio/static/studio.js").read_text(encoding="utf8")
    functions = (js[:js.index("async function upload")] +
                 js[js.index("function button("):js.index("function link(")] +
                 js[js.index("function sourceClock("):js.index("async function renderClips(")])
    harness = """
const assert = require("node:assert/strict");
const buttons = [];
class Element {
  constructor(kind) { if (kind==="button") buttons.push(this); }
  addEventListener(name,fn) {this[name]=fn;}
  append() {}
  replaceChildren() {}
  setAttribute() {}
  createTHead() {return this;}
  createTBody() {return this;}
  insertCell() {return this;}
  insertRow() {return this;}
}
const panel = new Element("div");
const document = {createElement:kind=>new Element(kind),getElementById:()=>panel};
const jumps = [];
const clip={index:2, start_ms:10000,end_ms:22000,has_video:true,
  overlay_check:{title:{matched:true,at_ms:800},cta:{matched:true,at_ms:10980}},
  video_review:{checks:{title:"seen",cta:"seen"},timing:{flagged:2,count:5,at_ms:3300},notes:[]}};
showVideoChecks("job",[clip],{},(row,ms)=>jumps.push([row.index,ms]));
(async()=>{
  assert.equal(panel.hidden,false);
  for (const label of ["Title","CTA","2 of 5 fast","Open clip"]) {
    await buttons.find(b=>b.textContent.startsWith(label)).click();
  }
  assert.deepEqual(jumps,[[2,800],[2,10980],[2,3300],[2,0]]);
  showVideoChecks("job",[],{},()=>{});
  assert.equal(panel.hidden,true);
})().catch(err=>{ console.error(err); process.exitCode=1; });
"""
    subprocess.run(["node","-e",functions+harness],check=True,timeout=10)
