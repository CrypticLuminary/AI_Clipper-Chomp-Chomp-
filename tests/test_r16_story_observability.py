from copy import deepcopy

import pytest

from chomp.clipcontrol import ClipControl
from chomp.models import TranscriptSegment
from tools.r16_story_observability import (
    attempts, audit_attempt, projection, speech_for, spoken_edges, visual_edges,
)


def fixture():
    req = ClipControl(mode="STORY", clips=2, min_ms=6000, max_ms=45000)
    segments = [TranscriptSegment(1000, 4000, "What happened?"),
                TranscriptSegment(4500, 7500, "One event occurred."),
                TranscriptSegment(8000, 11000, "Then there was the outcome.")]
    spans = {k: v[:2] for k, v in speech_for(segments, (0, 12000)).items()}
    packet = {"range": [0, 12000], "central": [0, 12000], "status": "response_received",
              "evidence": spans, "model": "4b",
              "events": {"E0": {"at": 4500, "turn_id": "T1", "interest": 4, "change": "Event"}},
              "review_evidence": spans, "review_status": "response_received",
              "outcomes": {"E0": {"status": "complete", "reason": "An event.", "quality": 4,
                                    "interval": [1000, 11000],
                                    "citations": [["T0",1000,4000], ["T1",4500,7500],
                                                  ["T2",8000,11000], ["T2",8000,11000]]}}}
    return req, segments, packet


def test_attempt_reconstructs_menu_without_semantic_ids():
    req, segments, packet = fixture()
    row = audit_attempt(packet, 0, (), (0,12000), segments, 12000, req, True)
    event, = row["events"]
    assert row["scout_transcript_exact"] and row["review_transcript_exact"]
    assert event["ref"] == {"packet_index": 0, "attempt_path": [], "event_id": "E0"}
    assert event["menu"]["kind"] == "possible_edges"
    assert event["menu"]["provenance"] == "reconstructed_current_rule"
    assert event["menu"]["pairs"] == [["T0","T2"], ["T1","T2"]]
    assert "candidate_id" not in event
    assert row["unobserved_earlier_raw_nominations"] is None


def test_missing_review_is_unknown_not_negative():
    req, segments, packet = fixture()
    packet.pop("review_evidence")
    packet.pop("outcomes")
    row = audit_attempt(packet, 0, (), (0,12000), segments, 12000, req, True)
    event, = row["events"]
    assert event["outcome_state"] == "unobserved"
    assert event["menu"]["provenance"] == "unavailable"


def test_retry_occurrences_are_distinct_paths_not_same_id():
    _, _, packet = fixture()
    current = deepcopy(packet)
    current["first_attempt"] = deepcopy(packet)
    current["dialogue_retry"] = deepcopy(packet)
    assert [path for path, _ in attempts(current)] == [("first_attempt",), (), ("dialogue_retry",)]


def test_wrong_citation_rejected():
    req, segments, packet = fixture()
    packet["outcomes"]["E0"]["citations"][2][1] = 8001
    with pytest.raises(ValueError, match="citation"):
        audit_attempt(packet, 0, (), (0,12000), segments, 12000, req, True)


def test_wrong_nomination_rejected():
    req, segments, packet = fixture()
    packet["events"]["E0"]["at"] = 4502
    with pytest.raises(ValueError, match="Nomination"):
        audit_attempt(packet, 0, (), (0,12000), segments, 12000, req, True)


def test_visual_edges_and_empty_evidence():
    req, _, _ = fixture()
    frames = {"F0":[100,101],"F1":[3000,3001],"F2":[6500,6501],"F3":[9800,9801]}
    assert visual_edges(frames, 3500, req)
    assert all(frames[l][0] < 3500 < frames[r][0] for l,r in visual_edges(frames,3500,req))
    assert visual_edges({}, 3500, req) == []


def test_projection_is_admitted_only_and_missing_candidate_id_not_fabricated():
    m = {"source_id":"source","source":"x.mp4","job_id":"job","duration_ms":12000}
    rows = [
        {"interval":[1,7000],"schedule_status":"not_scheduled","matching_outcome_refs":[{"event_id":"E0"}],
         "export_candidate_id":None},
        {"interval":[2000,11000],"schedule_status":"selected","matching_outcome_refs":[{"event_id":"E1"}],
         "export_candidate_id":"real_selected_id"},
    ]
    out = projection(m, rows)
    assert out["raw_proposal_recall_valid"] is False
    assert out["measurement_stage"] == "admitted_option_inventory_only"
    assert "candidate_id" not in out["candidates"][0]
    assert out["candidates"][1]["candidate_id"] == "real_selected_id"
    assert out["analysis_status"] == "partial"


def test_transcript_mismatch_prevents_menu_reconstruction():
    req, segments, packet = fixture()
    packet["review_evidence"] = {"T0":[1000,4000],"T1":[4500,7500],"T2":[8000,11000],"T99":[11500,11900]}
    row = audit_attempt(packet, 0, (), (0,12000), segments, 12000, req, True)
    assert not row["review_transcript_exact"]
    assert row["events"][0]["menu"]["provenance"] == "unavailable"




@pytest.mark.parametrize("mode", ["spoken", "visual"])
def test_reconstructed_menu_matches_actual_current_review_prompt(monkeypatch, mode):
    import json
    from time import monotonic
    from types import SimpleNamespace
    from chomp import story

    req, segments, packet = fixture()
    speech = speech_for(segments, (0,12000))
    frames = {"F0":[100,101],"F1":[3000,3001],"F2":[6500,6501],"F3":[9800,9801]}
    packet.pop("outcomes")
    if mode == "visual":
        packet["events"] = {"E0":{"at":3000,"turn_id":"F1","interest":4,"change":"Visual"}}
        monkeypatch.setattr(story, "sheet", lambda *args,**kwargs: (frames, []))
    data = {"central": [0,12000], "speech":speech, "frames":frames if mode=="visual" else {}}
    seen = {}
    class FakeProvider:
        timeline=True
        def complete_structured_frames(self,prompt,schema,images,timeout):
            seen.update(json.loads(prompt[prompt.index('{"central":'):]))
            return SimpleNamespace(status="test_stub_no_inference", usage={})
    story.review(FakeProvider(), None, data, {"frames":[1] if mode=="visual" else []},
                 segments, req, packet, {"accepted":0,"calls":0,"errors":[]},
                 monotonic()+5, lambda *a,**kw: None, lambda c: pytest.fail("No inference authorized"))
    if mode == "spoken":
        assert seen["events"]["E0"]["possible_edges"] == spoken_edges(speech,4500,req,(0,12000))
    else:
        assert seen["events"]["E0"]["context_options"] == visual_edges(frames,3000,req)

