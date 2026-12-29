import base64
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
from time import monotonic

import pytest

from chomp.batch_director import direct
from chomp.batch_vision import sheet
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.story_provider import LocalDirector
from chomp.visual_evidence import trial_options


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    path = tmp_path_factory.mktemp("evidence") / "vfr.mkv"
    with av.open(str(path), "w") as output:
        stream = output.add_stream("ffv1", rate=10)
        stream.width, stream.height, stream.pix_fmt = 640, 360, "bgr0"
        for i in range(80):
            if i == 2:  # VFR gap from 100 ms to 300 ms
                continue
            pixels = np.zeros((360, 640, 3), np.uint8)
            pixels[64:96:2, 64:128] = 255  # 16 one-pixel lines
            if i == 79:
                pixels[:, 320:] = 255
            frame = av.VideoFrame.from_ndarray(pixels, format="bgr24")
            frame.time_base, frame.pts = Fraction(1, 10), 50+i
            output.mux(stream.encode(frame))
        output.mux(stream.encode(None))
    return path


@pytest.mark.parametrize("individual", [True, False])
def test_actual_pts_collision_unmatched_and_gaps(video, individual):
    frames, images = sheet(video, [0, 125, 275, 450, 7999], 8000, individual=individual)
    assert frames == {"F0": [0, 1], "F1": [300, 301], "F2": [500, 501]}
    assert json.loads(json.dumps(frames)) == dict(frames)  # no trace in the prompt
    trace = frames.trace
    row = trace["frames"]["F1"]
    assert trace["origin_us"] == 5_000_000
    assert row["pts"] == 5300 and row["time_base"] == [1, 1000]
    assert row["requested_ms"] == [125, 275]
    assert trace["unmatched_ms"] == [7999]
    assert trace["unobserved_ms"] == [[1, 300], [301, 500], [501, 8000]]
    assert [img["sha256"] for img in trace["images"]] == [sha256(i).hexdigest() for i in images]
    if not individual:
        assert row["image_index"] == 0 and row["image_xywh"] == [288, 0, 288, 162]


def test_matched_budget_uses_actual_collisions_and_preserves_bursts(video, monkeypatch):
    import cv2
    import numpy as np
    req = ClipControl(mode="STORY", protected_hud_roi=(64,64,64,32))
    bursts = {850, 1100, 1350, 5950, 6200, 6450}
    requests = set(range(0,8000,1000)) | bursts | {125,275}
    monkeypatch.delenv("CHOMP_TRIAL_VISUAL", raising=False)
    assert trial_options(req, [1100], bursts) == {}
    stock, images = sheet(video, requests, 8000, individual=True)
    monkeypatch.setenv("CHOMP_TRIAL_VISUAL", "1")
    trial, sent = sheet(video, requests, 8000, individual=True, **trial_options(req, [1100], bursts))
    trace = trial.trace
    assert len(sent) == len(images) == trace["stock_images"] == 14
    assert [i["size"] for i in trace["images"]] == [i["size"] for i in stock.trace["images"]]
    assert bursts.isdisjoint(trace["displaced_ms"])
    assert {900,1100,1400,6000,6200,6500} <= {a for a,_ in trial.values()}
    assert max(b-a for a,b in trace["unobserved_ms"]) <= max(b-a for a,b in stock.trace["unobserved_ms"])
    assert [7900,7901] in trial.values() and [7900,7901] not in stock.values()
    detail = trace["detail"]
    assert trial[detail["frame"]] == [1100,1101]
    def gray(index):
        return cv2.imdecode(np.frombuffer(sent[index], np.uint8), cv2.IMREAD_GRAYSCALE)
    # Count visible white-to-black transitions down a known column of the HUD.
    def lines(column):
        return int(np.count_nonzero(np.diff((column > 180).astype(int)) == -1))
    assert lines(gray(detail["image_index"])[:,168]) == 16
    assert lines(gray(detail["image_index"]-1)[:,50]) < 16
    assert gray(-1)[90,250] > 245


def test_no_detail_when_all_samples_protected_or_region_invalid(video, monkeypatch):
    monkeypatch.setenv("CHOMP_TRIAL_VISUAL","1")
    requests = [0, 1000, 1100, 2000]
    for bursts, box in [(requests, (64,64,64,32)), ([1100], (630,0,64,32))]:
        req = ClipControl(mode="STORY", facecam_roi=box)
        frames, images = sheet(video, requests, 2200, individual=True, **trial_options(req, [1100], bursts))
        assert "detail" not in frames.trace and len(images) == 4


def test_local_scout_and_review_match_actual_wire_images(video, monkeypatch):
    monkeypatch.setenv("CHOMP_TRIAL_VISUAL","1")
    provider = LocalDirector()
    sent = []
    def request(path, timeout, payload=None):
        if path == "/v1/models":
            return {"data":[{"id":"test-local"}]}
        parts = payload["messages"][0]["content"]
        sent.append([sha256(base64.b64decode(p["image_url"]["url"].split(",")[1])).hexdigest()
                     for p in parts if p["type"] == "image_url"])
        text = "".join(p["text"] for p in parts if p["type"] == "text")
        assert "HUD crop, same instant" in text and "sha256" not in text
        turn = next(p["text"].split()[0] for p in parts if "at 1100ms" in p.get("text",""))
        decision = ({"events":[dict(turn=turn, change="Check the panel", interest=4)]} if len(sent) == 1
                    else {"edits":[dict(event="E0", decision="incomplete", story="Unclear outcome",
                                        setup="", turn="", payoff="", end="", quality=1)]})
        return {"choices":[{"finish_reason":"stop", "message":{"content":json.dumps(decision)}}]}
    monkeypatch.setattr(provider,"request",request)
    result = direct(provider, video, (0,8000), [], {"frames":[[1100,50,0,[]], [6100,40,0,[]]]},
                    ClipControl(mode="STORY", reasoning_calls=2, protected_hud_roi=(64,64,64,32)),
                    [], lambda *a,**k: None, lambda cut: pytest.fail("unconfirmed edit"))
    assert result["calls"] == len(sent) == 2 and not result["errors"]
    packet, = result["packets"]
    for key, hashes in zip(("visual","review_visual"), sent):
        trace = packet[key]
        assert hashes == [i["sha256"] for i in trace["images"]]
        assert len(hashes) == trace["stock_images"]
        assert trace["frames"][trace["detail"]["frame"]]["pts"] == 6100
    assert packet["outcomes"]["E0"]["status"] == "incomplete"


@pytest.mark.parametrize("nomination", ["F0", "T1"])
def test_missing_visual_or_overlapping_speech_cannot_substitute_for_turn(nomination, monkeypatch):
    from chomp import story
    class Reviewer:
        def complete_structured_frames(self, *args, **kwargs):
            row = dict(event="E0", decision="complete", setup="T0", turn="T2", payoff="T3",
                       end="T3", story="The result changed", quality=4)
            return Response("response_received", decision={"edits":[row]})
    monkeypatch.setattr(story, "sheet", lambda *args: ({"F0":[3100,3101]}, [b"other"]))
    packet = {"range":[0,8000], "events":{"E0":{"at":3000, "turn_id":nomination, "interest":4}}}
    data = {"central":[0,8000], "speech":{"T0":[0,2000,"ready",None], "T1":[3000,3900,"a",None],
                                          "T2":[2900,3800,"b",None], "T3":[6000,7700,"done",None]}}
    story.review(Reviewer(), None, data, {"frames":True}, [], ClipControl(mode="STORY"), packet,
                 {"calls":0,"errors":[],"accepted":0}, monotonic()+10, lambda *a,**k:None,
                 lambda cut: pytest.fail("accepted a different turn"))
    assert packet["outcomes"]["E0"]["status"] == "changed_event"


@pytest.mark.skipif(os.getenv("CHOMP_REPLAY_GTA") != "1", reason="local GTA fixture and archived scan required")
def test_archived_scout_replay(monkeypatch):
    """Developer diagnostic only. No model inference, rendering or new labels."""
    root = Path(__file__).resolve().parents[1]
    folder = root / "outputs/story/visual"
    source = root.parent.parent / "r02-1-checkpoint/fixture.mp4"
    vision = json.loads(next(folder.rglob("batch-vision/*.json")).read_text(encoding="utf-8"))
    runs = (json.loads(f.read_text(encoding="utf-8"))["reasoning"]
            for f in folder.rglob("evolution_evidence.json"))
    archive = next(r for r in runs if r["provider"]["provider"] == "llama.cpp"
                   and "9B" in r["provider"]["model"] and r["packets"][0]["range"] == [142000,165000])
    expected = [v[0] for k,v in archive["packets"][0]["evidence"].items() if k.startswith("F")]

    class Probe:
        timeline = True
        fingerprint = {"provider":"cpu-wire-stub"}

        def complete_structured_frames(self, prompt, contract, images, *, timeout):
            self.hashes = [sha256(i).hexdigest() for i in images]
            return Response("response_received", decision={"events":[]})

    # Explicit development crop around the vehicle area in the cached detector output.
    req = ClipControl(mode="STORY", clips=1, reasoning_calls=2, use_yolox=True,
                      gameplay_roi=(640,430,720,460))
    results = []
    for flag in ("0","1"):
        monkeypatch.setenv("CHOMP_TRIAL_VISUAL", flag)
        probe = Probe()
        start = monotonic()
        report = direct(probe, source, (142000,165000), [], vision, req, [],
                        lambda *a,**kw: None, lambda cut: None)
        assert report["calls"] == 1 and not report["errors"]
        trace = report["packets"][0]["visual"]
        stamps = [row["at_ms"] for row in trace["frames"].values()]
        assert probe.hashes == [i["sha256"] for i in trace["images"]]
        assert {153757,154007} <= set(stamps)  # docs/story-evaluation.md
        if flag == "0":
            assert stamps == expected
        else:
            assert trace["frames"][trace["detail"]["frame"]]["at_ms"] == 154007
        metrics = dict(images=len(trace["images"]), pixels=sum(w*h for w,h in (i["size"] for i in trace["images"])),
                       decoded=trace["decoded_frames"], worst_gap=max(b-a for a,b in trace["unobserved_ms"]))
        print(trace["policy"], metrics, "seconds", round(monotonic()-start, 3))
        results.append(metrics)
    assert results[0] == results[1]
