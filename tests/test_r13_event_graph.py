"""Synthetic R13 boundary graph mechanics; no model quality claims."""
import copy
import json
import pytest

from tools.r13_event_graph import EventGraph, Index, Node, digest, replay_source, verified


def leaf(oid, st, en, mod, text="", strength=.2, source="s"):
    return {"id": oid, "source_id": source, "start_ms": st, "end_ms": en,
            "modality": mod, "text": text, "strength": strength}


def graph(*nodes, duration=50_000):
    return EventGraph({"duration_ms": duration, "source_id": "s",
                       "observations": list(nodes), "availability": {"utterance": {"state": "available"}}})


def conversation():
    return [leaf("prev", 1000, 3300, "utterance", "Different."),
            leaf("setup", 5000, 8500, "utterance", "What about"),
            leaf("anchor", 8800, 10000, "utterance", "this plate"),
            leaf("payoff", 10500, 13000, "utterance", "It is good."),
            leaf("next", 16000, 19000, "utterance", "Another issue.")]


def test_speech_continuity_and_real_boundary_ids():
    g = graph(*conversation())
    r = g.propose("anchor")
    assert r["status"] == "structural_hypotheses"
    c = r["menu"][0]
    assert (c["start_ms"], c["end_ms"]) == (5000, 13000)
    assert c["continuity_ids"] == ["setup", "anchor", "payoff"]
    assert c["start_evidence"]["ids"] == ["prev", "setup"]
    assert c["end_evidence"]["ids"] == ["payoff", "next"]
    assert "ASR_gap_is_not_silence" in r["unknown_flags"]


def test_edge_abstains_incomplete_context():
    g = graph(leaf("anchor", 0, 10000, "utterance", "Missing context."), *conversation()[3:])
    assert g.propose("anchor")["menu"] == []


def test_first_and_last_utterance_not_closure():
    g = graph(leaf("anchor", 5000, 13000, "utterance", "A sentence."))
    assert g.propose("anchor")["status"] == "abstain"


def test_disjoint_speech_components_not_bridged_to_fill_minimum():
    g = graph(leaf("prev", 100, 1000, "utterance", "Done."),
              leaf("anchor", 5000, 6500, "utterance", "Short."),
              leaf("later", 14000, 23000, "utterance", "Unrelated."))
    assert g.propose("anchor")["status"] == "abstain"


def test_acoustic_only_no_padding():
    g = graph(leaf("a", 8000, 8250, "acoustic_measurement"))
    assert g.propose("a")["status"] == "abstain"


def visual_nodes():
    return [leaf("low0", 2500, 5000, "motion", strength=.03),
            leaf("v0", 5000, 7500, "scene_transition"),
            leaf("v1", 7500, 10000, "motion"),
            leaf("v2", 10000, 12500, "motion"),
            leaf("low1", 12500, 15000, "motion", strength=.04)]


def test_visual_flanks_are_observed_and_contiguous():
    g = graph(*visual_nodes(), leaf("a", 8000, 8250, "acoustic_measurement"))
    c = g.propose("a")["menu"][0]
    assert (c["start_ms"], c["end_ms"]) == (5000, 12500)
    assert c["start_evidence"]["ids"] == ["low0", "v0"]
    assert c["end_evidence"]["ids"] == ["v2", "low1"]
    assert c["route"] == "visual"
    assert c["certainty"] == "structural_only"


def test_visual_gap_and_unknown_low_strength_abstain():
    nodes = visual_nodes()
    del nodes[2]
    assert graph(*nodes).propose("v0")["menu"] == []
    nodes = visual_nodes()
    nodes[-1]["modality"] = "scene_transition"
    assert graph(*nodes).propose("v0")["menu"] == []
    nodes = visual_nodes()
    nodes[-1]["strength"] = .1
    assert graph(*nodes).propose("v0")["menu"] == []


def test_visual_cannot_cut_through_speech():
    nodes = visual_nodes()
    nodes.append(leaf("speaking", 4000, 6000, "utterance", "Talking"))
    assert graph(*nodes).propose("v1")["menu"] == []


def test_no_source_edge_candidate_even_if_flanked_would_fit():
    g = graph(*visual_nodes(), duration=15000)
    assert g.propose("v1")["menu"]  # actual clip end 12500 is inside source
    assert not g.propose("low1")["menu"]  # anchor at edge censored


def test_cross_source_duplicate_invalid_strength_rejected():
    with pytest.raises(ValueError, match="source mismatch"):
        graph(leaf("a", 8000, 8250, "acoustic_measurement", source="other"))
    with pytest.raises(ValueError, match="duplicate observation"):
        graph(*[leaf("a", 8000, 8250, "acoustic_measurement")]*2)
    with pytest.raises(ValueError, match="invalid visual strength"):
        graph(leaf("a", 8000, 8250, "motion", strength=float("nan")))


def test_node_cap_never_silently_truncates():
    nodes = [leaf("a"+str(i), 5000+i*200, 5100+i*200, "utterance", "a.")
             for i in range(70)]
    r = graph(*nodes).propose("a35")
    assert not r["menu"]
    assert "speech_local_node_cap" in r["reason"]


def test_index_interval_strict_endpoint():
    i = Index([Node("x", 0, 10000, "utterance", .2, ""), Node("y", 2000, 4000, "utterance", .2, "")])
    assert i.intersects_interior(9000)
    assert not i.intersects_interior(10000)
    assert not i.intersects_interior(0)


def test_menu_bounded_deterministic_and_distinct():
    nodes = [leaf("a"+str(i), 3000+i*2400, 5000+i*2400, "utterance", "A.")
             for i in range(15)]
    g = graph(*nodes)
    r = g.propose("a7")
    assert r == graph(*reversed(nodes)).propose("a7")
    assert 1 <= len(r["menu"]) <= 4
    ids = [(c["start_ms"], c["end_ms"]) for c in r["menu"]]
    assert len(ids) == len(set(ids))
    assert all(6000 <= y-x <= 45000 and x <= nodes[7]["start_ms"] < nodes[7]["end_ms"] <= y for x,y in ids)
    assert r["candidate_count_before_cap"] <= 18


def test_tamper_digest(tmp_path):
    p = tmp_path/"metadata.json"
    p.write_text('{"value": 1}')
    h = digest(p)
    assert verified(p,h)["value"] == 1
    p.write_text('{"value": 2}')
    with pytest.raises(ValueError, match="digest mismatch"):
        verified(p,h)


def test_stock_replay_does_not_mutate_rank_or_menu():
    nodes = conversation()
    e = {"duration_ms": 50000, "source_id": "s", "observations": nodes}
    ids = ["p"+str(i) for i in range(8)]
    m = {"source": {"source_id":"s", "duration_ms":50000}, "stock":ids,
         "slots": {k: {"event_anchor_id":"anchor","event_anchor_span_ms":[8800,10000],
                       "start_ms":7000,"end_ms":12000,"global_rank":i+1,
                       "menu":[{"start_ms":7000,"end_ms":12000}]}
                   for i,k in enumerate(ids)}}
    old = copy.deepcopy(m)
    entry = {"source_id":"s", "stock_nomination_ids":ids, "key":"x"}
    r = replay_source(m,e,entry)
    assert m == old
    assert [x["candidate_id"] for x in r["rows"]] == ids
    assert [x["stock_global_rank"] for x in r["rows"]] == list(range(1,9))
    assert all(x["preferred_span_ms"] == [5000,13000] for x in r["rows"])
    with pytest.raises(ValueError,match="nomination mismatch"):
        replay_source(m,e,{**entry,"stock_nomination_ids":list(reversed(ids))})

