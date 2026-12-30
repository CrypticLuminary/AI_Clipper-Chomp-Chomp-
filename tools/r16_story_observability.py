"""R16: read-only replay of archived actual STORY decisions, not Evolution discovery.

A reference (packet index, nested attempt path, E ID) identifies an observation
in a ledger, not an invented semantic event identity. Only exported rows have
original candidate IDs. Never guess raw model responses or absent opinions.
Menus not persisted by STORY may be deterministically reconstructed from
verified transcript timestamps and archived frame spans using today's rules;
they are NOT the original wire prompt, not exhaustive proposed intervals.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from chomp.batch import split_pauses
from chomp.clipcontrol import ClipControl
from chomp.editorial_selection import read_selection
from chomp.signals import contained_speech, read_transcript

SCHEMA = "r16-story-observability/1"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as handle:
        return sha256(handle.read()).hexdigest()


def safe_artifact(manifest, run, field, filename):
    p = Path(manifest[field]).resolve()
    require(p == (run / filename).resolve(), f"Unexpected artifact path for {field}")
    return p


def span(value, duration):
    require(isinstance(value, list) and len(value) == 2 and
            all(type(i) is int for i in value) and 0 <= value[0] < value[1] <= duration,
            f"Invalid span: {value!r}")
    return tuple(value)


def attempts(packet, prefix=()):
    """Traverse archived history without pretending rechecks are new event families."""
    if packet.get("first_attempt") is not None:
        yield from attempts(packet["first_attempt"], prefix + ("first_attempt",))
    yield prefix, packet
    if packet.get("dialogue_retry") is not None:
        yield from attempts(packet["dialogue_retry"], prefix + ("dialogue_retry",))


def speech_for(segments, limits):
    lo, hi = limits
    return {f"T{j}": [s.start_ms, s.end_ms, s.text[:450], s.speaker_id]
            for j, s in enumerate(segments) if lo <= s.start_ms and s.end_ms <= hi}


def spoken_edges(speech, at, req, limits):
    """Mirror current story.review possible_edges (optional, not exhaustive)."""
    lo, hi = limits
    options = []
    for first, a in speech.items():
        if a[0] > at:
            continue
        for last, b in speech.items():
            length = b[1] - a[0]
            if b[0] < at or b[0] <= a[0] or not req.bounds[0] <= length <= req.bounds[1]:
                continue
            if not lo <= a[0] < b[1] <= hi:
                continue
            cost = abs(length - req.preferred) / 1000
            if a[2].strip().endswith("?"):
                cost -= 5
            if b[2].strip().endswith("?"):
                cost += 8
            if not b[2].strip().endswith((".", "!", "?")):
                cost += 4
            options.append((cost, first, last))
    pairs = []
    for _, first, last in sorted(options):
        if not any(pair[0] == first for pair in pairs):
            pairs.append([first, last])
        if len(pairs) == 4:
            break
    return pairs


def visual_edges(frames, at, req):
    """Mirror current story.review context_options from archived F spans only."""
    choices = [(left, right) for left, a in frames.items() for right, b in frames.items()
               if a[0] < at < b[0] and req.bounds[0] <= b[1] - a[0] <= req.bounds[1]]
    if not choices:
        return []
    targets = [(req.bounds[0], .5), (req.bounds[0], .7), (req.preferred, .45),
               (req.preferred, .7), (req.bounds[1], .5)]
    menu = []
    for length, portion in targets:
        start = at - length * portion
        pair = min(choices, key=lambda p: abs(frames[p[0]][0] - start) +
                   abs(frames[p[1]][0] - start - length))
        if list(pair) not in menu:
            menu.append(list(pair))
    return menu


def t_spans(evidence):
    return {key: val for key, val in evidence.items() if key.startswith("T")}


def f_spans(evidence):
    return {key: val for key, val in evidence.items() if key.startswith("F")}


def audit_attempt(packet, index, path, central, segments, duration, req, timeline):
    limits = span(packet["range"], duration)
    local_central = tuple(packet.get("central", central))
    require(local_central == central, "Nested attempt changed scene bounds")
    require(limits[0] <= central[0] < central[1] <= limits[1], "Packet excludes central scene")
    scout = packet.get("evidence", {})
    review = packet.get("review_evidence")
    for observation in [scout, review or {}]:
        for key, value in observation.items():
            require(isinstance(key, str) and key[0] in "TF", "Unknown packet evidence ID")
            a, b = span(value, duration)
            require(limits[0] <= a < b <= limits[1], "Evidence outside packet range")
    speech = speech_for(segments, limits)
    expected = {key: val[:2] for key, val in speech.items()}
    scout_match = t_spans(scout) == expected
    review_match = review is not None and t_spans(review) == expected
    events = packet.get("events", {})
    outcomes = packet.get("outcomes", {})
    require(set(outcomes) <= set(events), "Outcome for an unarchived nomination")
    spoken = timeline and all(e.get("turn_id") in expected for e in events.values())
    result = []
    for eid, event in events.items():
        at = event["at"]
        turn_id = event["turn_id"]
        require(isinstance(eid, str) and turn_id in scout and scout[turn_id][0] == at
                and central[0] <= at < central[1], "Nomination not grounded in archived scout")
        row = {"ref": {"packet_index": index, "attempt_path": list(path), "event_id": eid},
               "nomination": event, "scout_turn_span": scout[turn_id],
               "outcome": outcomes.get(eid), "outcome_state": outcomes.get(eid, {}).get("status", "unobserved"),
               "menu": {"provenance": "unavailable", "reason": "No reconstructable archived review"}}
        if review is not None and scout_match and review_match and timeline:
            if req.dialogue_only:
                # Exact archived menu is packet-level and can supply choices for several E IDs.
                if "windows" in packet:
                    row["menu"] = {"provenance": "archived", "kind": "dialogue_only_windows",
                                   "choices": {k: v for k, v in packet["windows"].items() if v[0] == eid}}
            elif spoken:
                row["menu"] = {"provenance": "reconstructed_current_rule", "kind": "possible_edges",
                               "pairs": spoken_edges(speech, at, req, limits)}
            elif f_spans(review):
                row["menu"] = {"provenance": "reconstructed_current_rule", "kind": "context_options",
                               "pairs": visual_edges(f_spans(review), at, req)}
            else:
                row["menu"] = {"provenance": "unavailable", "reason": "No review frames"}
        out = row["outcome"]
        if out and "interval" in out:
            start, end = span(out["interval"], duration)
            require(limits[0] <= start <= at < end <= limits[1], "Reviewed interval excludes nominated anchor")
            citations = out.get("citations", [])
            require(review is not None and len(citations) == 4, "Missing review citations")
            for cid, a, b in citations:
                require(review.get(cid) == [a, b] and start <= a < b <= end,
                        "Review citation unbound or outside selected interval")
            require(citations[1][1] == at, "Review turn does not match nominated source time")
        result.append(row)
    return {
        "packet_index": index, "attempt_path": list(path), "central": list(central),
        "range": list(limits), "model": packet.get("model"), "scout_status": packet.get("status"),
        "review_status": packet.get("review_status"), "scout_evidence_counts": [len(t_spans(scout)), len(f_spans(scout))],
        "review_evidence_counts": [len(t_spans(review or {})), len(f_spans(review or {}))],
        "scout_transcript_exact": scout_match, "review_transcript_exact": review_match if review is not None else None,
        "events": result, "errors": packet.get("errors"), "unobserved_earlier_raw_nominations": None,
    }


def projection(manifest, option_rows):
    """Shape-compatible admitted-option inventory, NOT a proposal-recall input.

    proposal spans in this projection are structurally admitted candidate
    intervals. Calling benchmark() on it as raw proposal recall is invalid.
    Candidate IDs absent from the trace stay absent. Preserve explicit scope.
    """
    result = {"schema_version": "chomp-candidates/1", "source_id": manifest["source_id"],
              "source": manifest["source"], "job_id": manifest["job_id"],
              "duration_ms": manifest["duration_ms"], "analysis_status": "partial",
              "measurement_stage": "admitted_option_inventory_only", "raw_proposal_recall_valid": False,
              "candidates": []}
    for row in option_rows:
        a, b = row["interval"]
        item = {"proposal": {"start_ms": a, "end_ms": b}, "candidate": {"start_ms": a, "end_ms": b},
                "decision": row["schedule_status"], "provenance": "archived_story_selection_and_options",
                "source_nomination_refs": row["matching_outcome_refs"]}
        if row.get("export_candidate_id"):
            item["candidate_id"] = row["export_candidate_id"]
        result["candidates"].append(item)
    return read_selection(result)


def audit(manifest_path):
    run = manifest_path.parent.resolve()
    manifest = read(manifest_path)
    require(manifest["provenance"]["requirements"]["mode"] == "STORY", "Not strict STORY")
    ledger_path = safe_artifact(manifest, run, "candidate_ledger", "candidates.json")
    evidence_path = safe_artifact(manifest, run, "evolution_evidence", "evolution_evidence.json")
    transcript_path = run / "transcript.json"
    artifacts = {p.name: digest(p) for p in [ledger_path, evidence_path, transcript_path]}
    for filename, actual in artifacts.items():
        require(manifest["evolution_artifact_sha256"].get(filename) == actual, f"Artifact hash changed: {filename}")
    ledger, evidence = read(ledger_path), read(evidence_path)
    duration = manifest["duration_ms"]
    require(ledger["source_id"] == evidence["source_id"] == manifest["source_id"] and
            ledger["job_id"] == manifest["job_id"] and ledger["duration_ms"] == duration,
            "Source/job identity mismatch")
    req = ClipControl.parse(manifest["provenance"]["requirements"])
    scope = req.source_range(duration)
    require(evidence["scope"] == list(scope), "STORY scope mismatch")
    segments = sorted(split_pauses(contained_speech(read_transcript(transcript_path, duration), *scope)),
                      key=lambda s: s.start_ms)
    report = evidence["reasoning"]
    # R12 is local adaptive llama.cpp, timeline=True. Don't infer other providers.
    timeline = report["provider"]["provider"] in ("adaptive-llama.cpp", "llama.cpp")
    width = 45000 if req.dialogue_only and scope[1] - scope[0] > 90000 else 90000
    n, rem = divmod(scope[1] - scope[0], width)
    scene_count = n if n and 0 < rem <= 1000 else n + bool(rem)
    require(scene_count == report["scenes"], "Scene-count mismatch under current code")
    expected_scenes = [(scope[0] + i*width, scope[1] if i == scene_count-1 else scope[0]+(i+1)*width)
                       for i in range(scene_count)]
    seen = set()
    records = []
    for i, parent in enumerate(report["packets"]):
        central = span(parent["central"], duration)
        require(central in expected_scenes and central not in seen, "Unexpected/repeated packet scene")
        seen.add(central)
        for path, packet in attempts(parent):
            records.append(audit_attempt(packet, i, path, central, segments, duration, req, timeline))
    events = [event for record in records for event in record["events"]]
    # Selected row and manifest clip IDs must agree exactly on source interval.
    exported = {}
    for row in ledger["candidates"]:
        if row["decision"] != "selected":
            continue
        c = row["candidate"]
        key = span([c["start_ms"], c["end_ms"]], duration)
        require(key not in exported and row.get("candidate_id"), "Ambiguous exported interval")
        exported[key] = row
    clip_map = {}
    for row in manifest["clips"]:
        c = row["candidate"]
        key = span([c["start_ms"], c["end_ms"]], duration)
        require(key not in clip_map, "Ambiguous manifest interval")
        clip_map[key] = row["candidate_id"]
    require({k:v["candidate_id"] for k,v in exported.items()} == clip_map, "Manifest/ledger export mismatch")
    options = {}
    for a, b, value, method in evidence["options"]:
        key = span([a, b], duration)
        require(key not in options and method == "story", "Malformed/story option duplicate")
        options[key] = value
    rows = []
    seen_options = set()
    for selected in evidence["story_selection"]:
        key = span(selected["interval"], duration)
        require(key in options and key not in seen_options, "Schedule row lacks unique option")
        seen_options.add(key)
        state = selected["status"]
        require(state in ("selected", "not_scheduled", "shared_beat"), "Unknown scheduler state")
        require((state == "selected") == (key in exported), "Schedule/export alignment mismatch")
        matched = []
        for e in events:
            out = e.get("outcome") or {}
            if out.get("status") != "complete" or out.get("interval") != list(key):
                continue
            cites = out["citations"]
            if (cites[1][1], cites[2][1], 10*(e["nomination"]["interest"]+out["quality"])) == (
                    selected["turn_ms"], selected["payoff_ms"], options[key]):
                if key not in exported or cites == exported[key]["boundary"]["citations"]:
                    matched.append(e["ref"])
        require(bool(matched), "Admitted option has no provenance-matching complete outcome")
        rows.append({"interval": list(key), "value": options[key], "schedule_status": state,
                     "turn_ms": selected["turn_ms"], "payoff_ms": selected["payoff_ms"],
                     "archived_payoff_id": selected["payoff_id"], "matching_outcome_refs": matched,
                     "export_candidate_id": exported[key]["candidate_id"] if key in exported else None})
    require(seen_options == set(options), "Option without schedule trace")
    require(len(options) == evidence["pool_size"] == manifest["candidate_count"], "Admitted option count mismatch")
    require(len(exported) == manifest["selected_for_review"], "Export count mismatch")
    summary = {
        "scene_total": scene_count, "scene_packets": len(seen), "unvisited_scenes": len(set(expected_scenes)-seen),
        "attempt_occurrences": len(records), "nomination_occurrences": len(events),
        "outcome_counts": dict(Counter(e["outcome_state"] for e in events)),
        "menu_provenance_counts": dict(Counter(e["menu"]["provenance"] for e in events)),
        "menu_pair_count": sum(len(e["menu"].get("pairs", [])) for e in events),
        "admitted_options": len(rows), "selected_exports": len(exported),
        "ambiguous_option_links": sum(len(row["matching_outcome_refs"]) != 1 for row in rows),
        "candidate_ids_present_only_for_exports": sum(bool(row["export_candidate_id"]) for row in rows),
        "model_calls": report["calls"],
    }
    return {"manifest": str(manifest_path), "manifest_sha256": digest(manifest_path),
            "verified_artifact_sha256": artifacts, "source_id": manifest["source_id"], "job_id": manifest["job_id"],
            "scope": list(scope), "provider_identity": report["provider"], "summary": summary,
            "unvisited_scene_ranges": [list(x) for x in expected_scenes if x not in seen],
            "attempts": records, "admitted_options": rows, "admitted_option_schema_projection": projection(manifest, rows),
            "limits": ["Raw pre-validation model proposals and exact wire prompt are not archived.",
                       "Attempt E IDs are local occurrences, never semantic families.",
                       "Reconstructed menus mirror current deterministic advisory rules; not archived request bytes.",
                       "Unvisited/unobserved/invalid/missing events are not negative human labels.",
                       "The schema projection is admitted-option inventory, not raw discovery recall."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", action="append", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(not args.out.exists(), "Output exists; refuse overwrite")
    runs = [audit(path.resolve()) for path in args.manifest]
    require(len({r["source_id"] for r in runs}) == len(runs), "Repeated source-window")
    root = Path(__file__).resolve().parents[1]
    tools = {name: digest(root / name) for name in ("chomp/story.py", "chomp/batch.py",
            "chomp/batch_director.py", "chomp/editorial_selection.py", "tools/r16_story_observability.py")}
    with args.out.open("x", encoding="utf-8") as f:
        json.dump({"schema_version": SCHEMA, "current_rule_sha256": tools, "runs": runs,
                   "is_raw_proposal_benchmark": False, "is_human_gold": False}, f, ensure_ascii=False, indent=2)
    print(json.dumps([r["summary"] for r in runs], ensure_ascii=True))


if __name__ == "__main__":
    main()

