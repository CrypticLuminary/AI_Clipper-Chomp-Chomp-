import json
from pathlib import Path
import pytest

from chomp import batch_vision
from chomp.batch import plan
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.evolution import EvolutionConfig
from chomp.models import TranscriptSegment
from chomp.story import SPOTS, EDITS, review_times
from chomp.story_provider import ReviewFolder, LocalDirector

SPOT = dict(turn="T1", change="The answer reverses the prediction", interest=5)
EDIT = dict(event="E0", decision="complete", setup="T0", turn="T1", payoff="T2", end="T3",
            quality=4, story="The bet, the surprising result and the reaction.")
WORDS = [TranscriptSegment(a,b,t) for a,b,t in [
    (78000,83000,"Are you sure you can do it?"), (85500,88000,"No chance."),
    (90500,93000,"I did it!"), (94100,96800,"Oh wow."), (99000,105000,"Next topic.")]]


class Director:
    fingerprint = {"provider":"test"}

    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests = []

    def complete_structured_frames(self, prompt, contract, images, *, timeout):
        assert timeout > 0
        self.requests.append((contract, json.loads(prompt[prompt.index('{"central"'):])))
        reply = next(self.replies)
        return Response(reply) if isinstance(reply, str) else Response("response_received", decision=reply)


def run(monkeypatch, provider, **settings):
    monkeypatch.setattr(batch_vision, "scan", lambda *a: {"frames": [], "sampling":"test", "detector":None})
    req = ClipControl(mode="STORY", clips=100, reasoning_calls=settings.pop("reasoning_calls",2), **settings)
    return plan(source=Path("test"), source_id="test", duration=115000, cache=None,
                transcript=WORDS, observations=[], requirements=req, config=EvolutionConfig(),
                provider=provider, tick=lambda *a, **kw: None)


def test_revisit_crosses_scene_without_filler(monkeypatch):
    director = Director({"events":[SPOT]}, {"edits":[EDIT]})
    records, selected, report = run(monkeypatch, director)
    assert [r[0] for r in director.requests] == [SPOTS, EDITS]
    assert director.requests[1][1]["events"]["E0"]["at"] == 85500
    assert "T3" in director.requests[1][1]["speech"]
    assert not {"interest","change"}.intersection(director.requests[1][1]["events"]["E0"])
    assert [(c.start_ms,c.end_ms,c.missing_context) for c in selected] == [(78000,96800,False)]
    assert len(records[0][1]["boundary"]["citations"]) == 4
    assert report["pool_size"] == 1 and report["reasoning"]["calls"] == 2
    assert ClipControl(mode="STORY", clips=100).export_summary(1)["shortfall"] == 99


@pytest.mark.parametrize("change",[
    {"payoff":"T99"}, {"payoff":"T0"}, {"end":"T0"}, {"turn":"T2"},
    {"decision":"incomplete"}, {"decision":"reject"}, {"quality":True},
    {"quality":2}, {"story":""}, {"event":"E9"}, {"extra":"not allowed"}
])
def test_bad_beat_never_becomes_a_cut(monkeypatch, change):
    assert not run(monkeypatch, Director({"events":[SPOT]}, {"edits":[{**EDIT,**change}]}))[1]


def test_no_fallback_and_no_forced_padding_or_truncation(monkeypatch):
    with pytest.raises(ValueError,match="Director"):
        run(monkeypatch, None)
    for replies in [("provider_unavailable",), ({"events":[]},), ({"events":[SPOT]}, "timeout"),
                    ({"events":[SPOT]}, {"edits":[EDIT,EDIT]}), ({"events":[{**SPOT,"turn":"T2"}]},),
                    ({"events":[{**SPOT,"interest":1}]},)]:
        assert not run(monkeypatch,Director(*replies))[1]
    for req in ({"min_ms":25000},{"campaign_max_ms":15000},{"excluded_topics":["bet","wow"]}):
        assert not run(monkeypatch, Director({"events":[SPOT]}, {"edits":[EDIT]}), **req)[1]


def test_allow_shared_context_never_duplicates_payoff(monkeypatch):
    director = Director({"events":[SPOT,{**SPOT, "turn":"T0"}]},
                        {"edits":[EDIT,{**EDIT, "event":"E1","turn":"T0","end":"T2"}]})
    assert len(run(monkeypatch,director,allow_overlap=True)[1]) == 1


def test_dense_visual_second_look(monkeypatch):
    from chomp import batch_director, story
    monkeypatch.setattr(batch_director, "sheet", lambda *a: ({"F0":[85550,85551]},[b"first"]))
    def dense(source, times, end):
        assert {85300,85550,85800} <= set(times)
        return {"F1":[85550,85551],"F2":[90500,90501],"F3":[95000,95001]},[b"fresh"]
    monkeypatch.setattr(story,"sheet",dense)
    accepted = []
    director = Director({"events":[{**SPOT,"turn":"F0"}]},
                        {"edits":[{**EDIT,"turn":"F1","payoff":"F2","end":"F3"}]})
    batch_director.direct(director,None,(0,115000),WORDS,{"frames":[[85000,2,0,[]]]},
                          ClipControl(mode="STORY",reasoning_calls=2),[],lambda *a,**k:None,accepted.append)
    assert accepted[0].end == 96800
    times = review_times(0,210000,{i:{"at":i*25000} for i in range(6)})
    assert len(times)<=120 and 0 <= min(times) <= max(times)<210000


def test_offline_review_bound_to_evidence(tmp_path):
    folder = ReviewFolder(tmp_path)
    call = lambda: folder.complete_structured_frames("test",SPOTS,[b"image"],timeout=1)
    assert call().status == "pending_review"
    dest = folder.pending[0]
    assert (dest/"sheet-0.png").read_bytes() == b"image"
    answer = dest/"answer.json"
    answer.write_text('{"packet":"wrong"}')
    with pytest.raises(ValueError, match="Wrong review"):
        call()
    answer.write_text(json.dumps({"packet":dest.name,"decision":{"events":[SPOT]}}))
    assert call().decision == {"events":[SPOT]}
    assert folder.complete_structured_frames("test",SPOTS,[b"different"],timeout=1).status == "pending_review"


def test_local_director_uses_model_response(monkeypatch):
    provider = LocalDirector()
    def request(path, timeout, payload=None):
        if path == "/v1/models":
            return {"data":[{"id":"vision"}]}
        assert payload["model"] == "vision"
        assert len(payload["messages"][0]["content"]) == 2
        return {"choices":[{"finish_reason":"stop","message":{"content":'{"events":[]}'}}]}
    monkeypatch.setattr(provider,"request",request)
    assert provider.complete_structured_frames("test",SPOTS,[b"img"],timeout=2).decision == {"events":[]}



def test_copied_labels_from_small_model_are_not_a_description(monkeypatch):
    director = Director({"events":[{**SPOT, "change":"F12"}]})
    _, cuts, report = run(monkeypatch,director)
    assert not cuts and len(director.requests)==1
    assert report["reasoning"]["errors"] == ["invalid_nomination"]


def test_revisit_original_turn_and_reject_unchanged_or_tampered(tmp_path, monkeypatch):
    from chomp import story
    from chomp.artifacts import source_identity, digest_file, write_json
    from dataclasses import asdict
    media, transcript = tmp_path/"vod",tmp_path/"speech.json"
    media.write_bytes(b"vod")
    write_json(transcript,{"segments":[asdict(s) for s in WORDS]})
    monkeypatch.setattr(story, "sheet",lambda *a: ({},[]))
    plan = dict(source_duration_ms=115000,source=str(media),source_id=source_identity(media),
                source_start_ms=85500,source_end_ms=93000,transcript_path=str(transcript),
                transcript_sha256=digest_file(transcript))
    original = dict(anchor_ms=85500,rationale="The bet was won")
    def recut(provider):
        return story.revisit(plan, original, ClipControl(mode="STORY"), provider,
                             "Include the original bet.", lambda *a,**kw:None)
    provider = Director({"edits":[EDIT]})
    cut = recut(provider)
    assert (cut.start,cut.end) == (78000,96800)
    assert provider.requests[0][1]["requested_revision"] == "Include the original bet."
    with pytest.raises(ValueError,match="Original retained"):
        recut(Director({"edits":[{**EDIT,"setup":"T1","end":"T2"}]}))
    media.write_bytes(b"other source")
    with pytest.raises(ValueError,match="Original clip retained"):
        recut(Director())


def test_full_seven_hour_review_requires_explicit_budget():
    req = ClipControl(mode="STORY", clips=100, reasoning_calls=560, reasoning_seconds=28800)
    assert req.calls == 560
    assert ClipControl(mode="STORY",clips=100).calls == 404
    with pytest.raises(ValueError):
        ClipControl(mode="EXACT", reasoning_calls=560)



def test_dialogue_training_and_suggestions(tmp_path):
    import numpy as np
    from types import SimpleNamespace
    from chomp.story_ranker import DialogueRanker, train_shorts
    model = DialogueRanker.__new__(DialogueRanker)
    def encode(texts):
        return np.eye(384)[[sum(text.encode()) % 384 for text in texts]]
    model.encoder = SimpleNamespace(np=np, encode=encode)
    sentences = [s.text for s in WORDS]
    assert train_shorts(model, [sentences]) == 8
    path = tmp_path/"weights.json"
    model.save(path)
    full, ending = model.load(path).scores([sentences, sentences[2:]])
    assert full > ending
    speech = {f"T{i}":[s.start_ms,s.end_ms,s.text] for i,s in enumerate(WORDS)}
    choices = model.alternatives(speech, {"E0":{"at":85500},"E1":{"at":55000}},(6000,20000))
    assert set(choices)=={"E0"} and len(choices["E0"])==2
    for a,b in choices["E0"]:
        assert speech[a][0] <= 85500 < speech[b][1]
        assert 6000 <= speech[b][1]-speech[a][0] <= 20000
    model.load(Path(__file__).parents[1]/"chomp/assets/story-dialogue-v1.json")
    assert model.weights.shape == (1152,)


def test_verified_offline_install_never_replaces_invalid_files(tmp_path,monkeypatch):
    import io
    from hashlib import sha256
    from tools import local_story
    expected = sha256(b"test").hexdigest()
    monkeypatch.setattr(local_story,"FILES",{"test.gguf":expected})
    monkeypatch.setattr(local_story.shutil,"disk_usage",lambda path:type("Disk",(),{"free":10**10}))
    monkeypatch.setattr(local_story,"urlopen",lambda *a,**k:io.BytesIO(b"test"))
    path, = local_story.prepare(tmp_path,True)
    assert local_story.prepare(tmp_path,False) == [path]
    path.write_bytes(b"other")
    with pytest.raises(ValueError,match="mismatch"):
        local_story.prepare(tmp_path,True)
    assert path.read_bytes()==b"other"


@pytest.mark.parametrize("calls,first",[(2,None),(4,{"events":[]}), (4,"provider_unavailable")])
def test_auto_uses_stronger_model_without_padding(monkeypatch,calls,first):
    class Auto(Director):
        history = []
        size = "4b"
        def promote(self,reason):
            if self.size=="9b":
                return False
            self.history.append(reason)
            self.size="9b"
            return True
    provider=Auto(*([first] if first else []), {"events":[SPOT]}, {"edits":[EDIT]})
    _, selected, report=run(monkeypatch,provider,reasoning_calls=calls)
    assert len(selected)==1
    detail=report["reasoning"]
    assert len(detail["switches"])==1 and detail["editor_model"]=="9b"
    assert detail["calls"]<=calls


@pytest.mark.parametrize("calls,expected",[(2,0),(4,1)])
def test_visual_rejection_can_recover_spoken_turn_with_spare_budget(monkeypatch,calls,expected):
    from chomp import batch_director,story
    def sheets(*args,**kwargs):
        return {"F0":[86000,87000]},[b"frame"]
    monkeypatch.setattr(batch_director,"sheet",sheets)
    monkeypatch.setattr(story,"sheet",sheets)
    director=Director({"events":[{**SPOT,"turn":"F0"}]},
                      {"edits":[{**EDIT,"decision":"reject"}]},
                      {"events":[SPOT]},{"edits":[EDIT]})
    director.timeline=True
    req=ClipControl(mode="STORY",clips=1,reasoning_calls=calls)
    report=batch_director.direct(director,Path("test"),(76000,106000),WORDS,
        {"frames":[(86000,1,1,None)]},req,[],lambda *a,**kw:None,lambda cut:True)
    assert report["calls"]==calls
    assert report["accepted"]==expected
    if expected:
        assert director.requests[2][1]["frames"]=={}
        assert "F0" not in report["packets"][0]["dialogue_retry"]["evidence"]


@pytest.mark.parametrize("verdict", ["grounded","wrong_payoff","unknown","abstain","duplicate","reject"])
def test_dialogue_window_contract(verdict):
    from time import monotonic
    from chomp.story import review
    packet = {"range":[76000,106000],"events":{"E0":{"at":85500,"turn_id":"T1","interest":5,"change":"hidden"}}}
    source = {"central":[76000,106000],"speech":{f"T{i}":[w.start_ms,w.end_ms,w.text,None] for i,w in enumerate(WORDS)}}
    report = {"calls":0,"errors":[],"accepted":0}
    class WindowDirector:
        def complete_structured_frames(self,prompt,schema,images,*,timeout):
            assert schema["properties"]["choices"]["maxItems"]==1
            assert not images and "hidden" not in prompt
            menu = json.loads(prompt[prompt.index('{"central"'):])["windows"]
            key = next(k for k,v in menu.items() if v==["E0","T0","T1","T3"])
            choice = dict(window="W999" if verdict=="unknown" else key,
                          payoff="T4" if verdict=="wrong_payoff" else "T2",
                          story="A bet ends in a surprise.",quality=4,headline="Are you sure you can do it?")
            if verdict=="reject":
                choice.update(window="reject",quality=1,story="No standalone exchange.")
            count = {"duplicate":2,"abstain":0}.get(verdict,1)
            return Response("response_received",decision={"choices":[choice]*count})
    req = ClipControl(mode="STORY",clips=1,dialogue_only=True,onscreen_title=True,preferred_ms=19000)
    accepted = []
    def run_review():
        review(WindowDirector(),None,source,{"frames":[]},WORDS,req,packet,report,monotonic()+20,
               lambda *a,**kw:None,lambda c:accepted.append(c) or True)
    if verdict=="duplicate":
        with pytest.raises(ValueError,match="Multiple verdicts"):
            run_review()
    else:
        run_review()
    if verdict=="reject":
        assert packet["rejection"]=="No standalone exchange."
    assert bool(accepted)==(verdict=="grounded")
    if accepted:
        assert (accepted[0].start,accepted[0].end,accepted[0].anchor)==(78000,96800,85500)
        assert packet["choices"][0]["window"] in packet["windows"]


@pytest.mark.parametrize("condition",["adjacent","unoffered","changed_turn","gap","intervening",
                                           "overlapping_intervening","overlapping_intervening_reordered",
                                           "overlap_within_original","selected_turn_overlap",
                                           "selected_turn_overlap_reordered","zero_gap",
                                           "simultaneous_other","simultaneous_other_reordered"])
def test_only_reconcile_a_cited_adjacent_payoff(monkeypatch,condition):
    from time import monotonic
    from chomp.story import review
    speech = {f"T{i}":[w.start_ms,w.end_ms,w.text,None] for i,w in enumerate(WORDS)}
    if condition=="gap":
        speech["T3"][0]+=1500
    if condition=="zero_gap":
        speech["T3"][0]=speech["T2"][1]
    if condition.startswith("selected_turn_overlap"):
        speech["T1"][1]=93100
    if condition.removesuffix("_reordered") in (
            "intervening","overlapping_intervening","overlap_within_original","simultaneous_other"):
        start,end = {
            "intervening":(93100,93800),
            "overlapping_intervening":(92900,93800),
            "overlap_within_original":(92900,93000),
            "simultaneous_other":(94100,95000),
        }[condition.removesuffix("_reordered")]
        speech = dict(list(speech.items())[:3]+[("extra",[start,end,"New topic.","other"])]
                      +list(speech.items())[3:])
    segments = [TranscriptSegment(*v) for v in sorted(speech.values(),key=lambda v:v[0])]
    if condition.endswith("_reordered"):
        if "extra" in speech:
            extra=speech.pop("extra")
            speech=dict(list(speech.items())[:4]+[("extra",extra)]+list(speech.items())[4:])
        else:
            speech=dict(reversed(list(speech.items())))
    menu={"W0":["E0","T0","T1","T2"]}
    if condition!="unoffered":
        menu["W1"]=["E0","T0","T2" if condition=="changed_turn" else "T1","T3"]
    monkeypatch.setattr("chomp.dialogue.windows",lambda *a:menu)
    provider=Director({"choices":[{"story":"The bet and the reaction.","window":"W0","payoff":"T3","quality":4}]})
    req=ClipControl(mode="STORY",dialogue_only=True,clips=1)
    packet={"range":[76000,106000],"events":{"E0":{"at":85500,"turn_id":"T1","interest":5}}}
    cuts=[]
    report={"calls":0,"accepted":0,"errors":[]}
    review(provider,None,{"central":[76000,106000],"speech":speech},{"frames":[]},segments,req,packet,
           report,monotonic()+20,lambda *a,**kw:None,lambda c:cuts.append(c) or True)
    assert bool(cuts)==(condition in ("adjacent","overlap_within_original","selected_turn_overlap",
                                     "selected_turn_overlap_reordered","zero_gap"))
    if not cuts:
        assert "edge_extension" not in packet
        assert "invalid_cut" in report["errors"]
    if cuts:
        assert cuts[0].end==96800 and packet["edge_extension"]["to"]=="W1"
        assert packet["choices"][0]["window"]=="W0"


@pytest.mark.parametrize("budget,confirmed",[(2,False),(3,False),(3,True)])
def test_cross_event_reply_requires_independent_confirmation(monkeypatch,budget,confirmed):
    from chomp.batch_director import direct
    menu = {"W0":["E0","T0","T1","T2"],"W1":["E1","T2","T3","T4"]}
    monkeypatch.setattr("chomp.dialogue.windows",lambda *a:menu)
    choice = dict(story="The second reply follows the new question.",window="W0",payoff="T4",quality=4)
    director = Director({"events":[SPOT,dict(SPOT,turn="T3")]},{"choices":[choice]},
                        {"choices":[dict(choice,window="W0" if confirmed else "reject")]})
    req=ClipControl(dialogue_only=True,mode="STORY",clips=1,reasoning_calls=budget)
    cuts=[]
    report=direct(director,None,(76000,106000),WORDS,{"frames":[]},req,[],lambda *a,**kw:None,
                  lambda cut:cuts.append(cut) or True)
    assert len(director.requests)==report["calls"]==budget
    assert bool(cuts)==confirmed
    if budget==3:
        assert director.requests[-1][1]["windows"]=={"W0":menu["W1"]}
        assert report["packets"][0]["first_attempt"]["errors"]==["invalid_cut"]
    if confirmed:
        assert cuts[0].anchor==WORDS[3].start_ms and cuts[0].end==WORDS[4].end_ms
