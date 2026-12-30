"""Frozen R02 diagnostic only: compare source observation IDs with stock packet IDs.

No candidate generation, scoring, media reads, inference or label-based retrieval.
Labels are opened after the existing raw nominations and eight packet IDs have
been collected; overlapping half-open core intervals are evaluation only.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def counts(rows):
    return dict(sorted(Counter(o["modality"] for o in rows).items()))


def audit(root):
    trace = read(root / "stock-trace.json")
    (ledger_path,) = (root / "stock").glob("*/candidates.json")
    ledger = read(ledger_path)
    evidence = read(ledger_path.with_name("evolution_evidence.json"))
    by_id = {o["id"]: o for o in evidence["observations"]}
    assert len(by_id) == len(evidence["observations"])
    assert trace["identity"]["source_id"] == evidence["source_id"] == ledger["source_id"]
    assert {o["id"] for o in trace["observations"]} == set(by_id)
    for observation in trace["observations"]:
        assert all(by_id[observation["id"]][key] == value for key, value in observation.items())
    raw = trace["raw"]
    shortlisted = {r["candidate_id"]: r for r in raw if r["shortlist_rank"] is not None}
    assert len(shortlisted) == trace["budget"] == len(ledger["candidates"])
    assert set(shortlisted) == {r["candidate_id"] for r in ledger["candidates"]}
    # Explicit saved references only. Semantic-unit children are not expanded
    # into new packet evidence. This is not a counterfactual prompt assembly.
    packets = {}
    for row in ledger["candidates"]:
        inv = row["investigation"]
        core = set(row["proposal"]["core_ids"])
        assert core == set(shortlisted[row["candidate_id"]]["core_ids"])
        local = set(inv["local_context_ids"])
        query = {h["evidence_id"] for q in inv["queries"] for h in q["hits"]}
        ids = core | local | query
        assert ids <= set(by_id)
        packets[row["candidate_id"]] = ids
    freeze = read(root / "label-freeze.json")
    label_bytes = (root / "labels.json").read_bytes()
    assert sha256(label_bytes).hexdigest() == freeze["sha256"]
    reports = []
    for event in json.loads(label_bytes)["events"]:
        if event["label"] != "positive":
            continue
        a, b = event["core_ms"]

        def overlaps(o):
            return o["start_ms"] < b and a < o["end_ms"]

        obs = [o for o in by_id.values() if overlaps(o)]
        ids = {o["id"] for o in obs}
        utterances = [o for o in obs if o["modality"] == "utterance"]
        words = {o["id"]: sum(overlaps(w) for w in o.get("words", ())) for o in utterances}
        raw_refs = [r for r in raw if ids.intersection(r["core_ids"])]
        hits = {
            shortlisted[k]["shortlist_rank"]: counts(o for o in obs if o["id"] in v)
            for k, v in packets.items() if ids.intersection(v)
        }
        reports.append({
            "id": event["id"], "core_ms": [a, b], "source_observation_counts": counts(obs),
            "source_utterance_word_overlap": words,
            "word_count": sum(words.values()),
            "source_cues": [{k: o[k] for k in ("id", "modality", "start_ms", "end_ms",
                                                  "strength", "sample_index") if k in o}
                            for o in obs if o["modality"] in {"motion", "acoustic_measurement", "scene_transition"}],
            "raw_nominations_with_direct_core_refs": len(raw_refs),
            "highest_global_rank_with_direct_core_ref": min((r["global_rank"] for r in raw_refs), default=None),
            "shortlist_packet_hits": dict(sorted(hits.items())),
            "shortlist_packet_count": len(hits),
            "unique_observations_referenced": counts(o for o in obs if any(o["id"] in v for v in packets.values())),
        })
    return {
        "fixture": root.name, "label_sha256": freeze["sha256"],
        "raw_count": len(raw), "packet_count": len(packets),
        "source_counts": counts(by_id.values()), "availability": evidence["availability"],
        "semantic_unit_producers": dict(Counter(o["model_fingerprint"]["producer"]
                                                for o in by_id.values() if o["modality"] == "semantic_unit")),
        "positive_events": reports,
        "stock_provider_investigations": sum(bool(r.get("provider_investigation")) for r in ledger["candidates"]),
        "new_model_calls": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint_parent", type=Path)
    root = parser.parse_args().checkpoint_parent
    print(json.dumps([audit(root / "r02-1-checkpoint"),
                      audit(root / "r02-2-checkpoint" / "irl")], indent=2))
