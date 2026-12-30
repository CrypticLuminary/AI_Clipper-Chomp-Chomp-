import pytest
from chomp.story import nominate, rows, valid, describes_event, SPOTS
from test_story import Director, SPOT, EDIT, run


def stock_nominate(answer, evidence, central, errors):
    events = {}
    seen = set()
    for row in rows(answer, SPOTS):
        if not valid(row, SPOTS) or row["turn"] not in evidence or not describes_event(row["change"]):
            errors.append("invalid_nomination")
            continue
        stamp = evidence[row["turn"]][0]
        if not central[0] <= stamp < central[1]:
            errors.append("outside_scene")
            continue
        if stamp not in seen and row["interest"] >= 3:
            seen.add(stamp)
            events[f"E{len(events)}"] = {"at": stamp, "turn_id":row["turn"], "change": row["change"], "interest": row["interest"]}
    return events


def test_nomination_stock_parity_and_provenance():
    data = {"events": [dict(SPOT), dict(SPOT), dict(SPOT, turn="T0", interest=2),
                       dict(SPOT, turn="F50"), dict(SPOT, turn="T3"), None]}
    evidence = {"T0": [0, 500], "T1": [500, 1000], "T3": [2000, 2500]}
    legacy_errors, actual_errors, trace = [], [], {}
    assert stock_nominate(data, evidence, (0, 1000), legacy_errors) == nominate(data, evidence, (0, 1000), actual_errors, trace)
    assert legacy_errors == actual_errors
    assert trace["raw_count"] == 6
    assert [r["status"] for r in trace["rows"]] == ["nominated", "duplicate_timestamp", "below_interest", "unknown_evidence", "outside_scene", "invalid_nomination"]
    assert trace["rows"][3]["turn_id"] is None
    assert "change" not in str(trace)


def test_bad_list_shape_preserves_raise():
    for answer in ({"events": [None]*7}, {"events": 1}, {}):
        trace = {}
        with pytest.raises(ValueError):
            nominate(answer, {}, (0, 1000), [], trace)
        assert trace["response_shape"] == "invalid"


def test_actual_prompt_menu_trace_and_cut(monkeypatch):
    provider = Director({"events": [SPOT]}, {"edits": [EDIT]})
    provider.timeline = True
    provider.size = "4b"
    _, selected, report = run(monkeypatch, provider)
    reasoning = report["reasoning"]
    packet = reasoning["packets"][0]
    assert reasoning["mode"] == "STORY"
    assert reasoning["trace_schema"] == "chomp-story-observability/1"
    assert packet["scout_trace"]["raw_count"] == 1
    assert packet["scout_trace"]["model_size"] == "4b"
    assert packet["review_trace"]["advertised_events"] == provider.requests[1][1]["events"]
    assert packet["review_trace"]["speech_ids"] == len(provider.requests[1][1]["speech"])
    assert packet["review_trace"]["image_count"] == 0
    assert [(c.start_ms,c.end_ms) for c in selected] == [(78000,96800)]
    assert report["reasoning"]["calls"] == 2
