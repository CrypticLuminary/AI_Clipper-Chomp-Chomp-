"""R13 research-only fixed-anchor boundary graph. No model or media reads."""
import argparse
import bisect
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

HORIZON = 20_000
MAX_NODES = 64
MAX_ENDS = 3
MAX_MENU = 4
MIN_DUR = 6_000
MAX_DUR = 45_000
GAP = 1200
VIS_JITTER = 100
LOW = .08
ACTIVE = .12
TERMINALS = (".", "!", "?", "。", "！", "？", "؟", "।", "॥")
LEAVES = {"utterance", "motion", "scene_transition", "acoustic_measurement"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verified(path, sha):
    require(digest(path) == sha, "digest mismatch: " + str(path))
    return load(path)


def terminal(text):
    return (text or "").rstrip(" \t\r\n\"'”’»)]").endswith(TERMINALS)


@dataclass(frozen=True)
class Node:
    oid: str
    start: int
    end: int
    mod: str
    strength: float
    text: str

    @classmethod
    def from_observation(cls, r):
        return cls(r["id"], r["start_ms"], r["end_ms"], r["modality"],
                   r.get("strength") or 0., r.get("text") or "")


class Index:
    def __init__(self, nodes):
        self.nodes = sorted(nodes, key=lambda n: (n.start, n.end, n.oid))
        self.starts = [n.start for n in self.nodes]
        self.prefix_end = []
        end = -1
        for n in self.nodes:
            end = max(end, n.end)
            self.prefix_end.append(end)

    def intersects_interior(self, t):
        i = bisect.bisect_left(self.starts, t) - 1
        return i >= 0 and self.prefix_end[i] > t

    def local(self, lo, hi):
        # Return nodes touching local limits and one neighbor each side. Prefix
        # maximum catches long/overlapping nodes starting before the local window.
        i = max(0, bisect.bisect_left(self.prefix_end, lo) - 1)
        j = min(len(self.nodes), bisect.bisect_right(self.starts, hi) + 1)
        if j - i > MAX_NODES:
            return None
        return self.nodes[i:j]


def low(n):
    return n.mod == "motion" and n.strength <= LOW


def active(n):
    return n.mod == "scene_transition" or (n.mod == "motion" and n.strength >= ACTIVE)


def justifies(n, adjacent, *, start):
    if adjacent is None:
        return None
    if start:
        delta = n.start - adjacent.end
        marker = terminal(adjacent.text)
        ids = [adjacent.oid, n.oid]
    else:
        delta = adjacent.start - n.end
        marker = terminal(n.text)
        ids = [n.oid, adjacent.oid]
    if delta < 0:  # overlapping speech cannot give a closure boundary
        return None
    if delta >= GAP:
        return {"type": "observed_asr_separation", "ids": ids, "gap_ms": delta}
    if marker:
        return {"type": "asr_terminal_punctuation", "ids": ids}
    return None


class EventGraph:
    def __init__(self, evidence):
        self.duration = evidence["duration_ms"]
        self.identity = evidence["source_id"]
        self.availability = evidence.get("availability", {})
        require(type(self.duration) is int and self.duration > 0, "invalid duration")
        obs = evidence["observations"]
        require(len({r["id"] for r in obs}) == len(obs), "duplicate observation ID")
        leaves = [r for r in obs if r["modality"] in LEAVES]
        for r in leaves:
            require(r["source_id"] == self.identity, "leaf source mismatch")
            require(type(r["start_ms"]) is int and type(r["end_ms"]) is int
                    and 0 <= r["start_ms"] < r["end_ms"] <= self.duration, "invalid leaf bounds")
            if r["modality"] in {"motion", "scene_transition"}:
                require(isinstance(r.get("strength"), (float, int)) and
                        math.isfinite(r["strength"]) and 0 <= r["strength"] <= 1,
                        "invalid visual strength")
        self.leaves = {r["id"]: Node.from_observation(r) for r in leaves}
        self.speech = Index([n for n in self.leaves.values() if n.mod == "utterance"])
        self.visual = Index([n for n in self.leaves.values() if n.mod in {"motion", "scene_transition"}])

    def _valid(self, st, en, a):
        return (0 < st <= a.start < a.end <= en < self.duration
                and a.start - st <= HORIZON and en - a.end <= HORIZON
                and MIN_DUR <= en - st <= MAX_DUR
                and not self.speech.intersects_interior(st)
                and not self.speech.intersects_interior(en))

    def speech_path(self, a):
        nodes = self.speech.local(a.start-HORIZON, a.end+HORIZON)
        if nodes is None:
            return [], "speech_local_node_cap"
        if not nodes:
            return [], "speech_absent"
        components = []
        for i, n in enumerate(nodes):
            if not components or n.start - max(nodes[j].end for j in components[-1]) > GAP:
                components.append([])
            components[-1].append(i)
        results = []
        # Only a single continuous chain that contains the anchor is admissible.
        for component in components:
            starts, ends = [], []
            for i in component:
                n = nodes[i]
                if a.start-HORIZON <= n.start <= a.start:
                    proof = justifies(n, nodes[i-1] if i else None, start=True)
                    if proof and not self.speech.intersects_interior(n.start):
                        starts.append((i, n.start, proof))
                if a.end <= n.end <= a.end+HORIZON:
                    proof = justifies(n, nodes[i+1] if i+1<len(nodes) else None, start=False)
                    if proof and not self.speech.intersects_interior(n.end):
                        ends.append((i, n.end, proof))
            starts = sorted(starts, key=lambda t: (-t[1], t[0]))[:MAX_ENDS]
            ends = sorted(ends, key=lambda t: (t[1], t[0]))[:MAX_ENDS]
            for i, st, sp in starts:
                for j, en, ep in ends:
                    if i <= j and self._valid(st, en, a):
                        support = [n.oid for n in nodes[i:j+1]]
                        results.append({"start_ms": st, "end_ms": en, "route": "speech",
                                        "start_evidence": sp, "end_evidence": ep,
                                        "continuity_ids": support,
                                        "certainty": "structural_only"})
        # At most one enclosing component (disjoint speech components).
        return results, None if results else "speech_closure_not_observed"

    def visual_path(self, a):
        nodes = self.visual.local(a.start-HORIZON, a.end+HORIZON)
        if nodes is None:
            return [], "visual_local_node_cap"
        if not nodes:
            return [], "visual_absent"
        results = []
        contiguous = lambda x, y: abs(y.start-x.end) <= VIS_JITTER
        i = 0
        while i < len(nodes):
            if not active(nodes[i]):
                i += 1
                continue
            j = i
            while j+1<len(nodes) and active(nodes[j+1]) and contiguous(nodes[j], nodes[j+1]):
                j += 1
            if (i > 0 and j+1<len(nodes) and low(nodes[i-1]) and low(nodes[j+1])
                    and contiguous(nodes[i-1], nodes[i]) and contiguous(nodes[j], nodes[j+1])):
                st, en = nodes[i].start, nodes[j].end
                if self._valid(st, en, a):
                    results.append({"start_ms": st, "end_ms": en, "route": "visual",
                                    "start_evidence": {"type": "observed_low_to_active_bin",
                                                       "ids": [nodes[i-1].oid, nodes[i].oid]},
                                    "end_evidence": {"type": "observed_active_to_low_bin",
                                                     "ids": [nodes[j].oid, nodes[j+1].oid]},
                                    "continuity_ids": [n.oid for n in nodes[i:j+1]],
                                    "certainty": "structural_only"})
            i = j+1
        return results, None if results else "flanked_visual_closure_not_observed"

    def propose(self, anchor_id):
        notices = ["no_semantic_setup_or_payoff_verification", "ASR_gap_is_not_silence",
                   "sparse_visual_content_between_samples_unknown",
                   "isolated_acoustic_peaks_not_continuity"]
        for mod in ("utterance", "speaker_turn", "semantic_audio", "semantic_visual"):
            if self.availability.get(mod, {}).get("state") != "available":
                notices.append(mod + "_unavailable")
        a = self.leaves.get(anchor_id)
        if not a:
            return {"status": "abstain", "reason": ["anchor_not_a_supported_leaf"],
                    "unknown_flags": notices, "menu": []}
        if a.start == 0 or a.end == self.duration:
            return {"status": "abstain", "reason": ["source_edge_censored"],
                    "unknown_flags": notices, "menu": []}
        speech, sr = self.speech_path(a)
        visual, vr = self.visual_path(a)
        require(len(speech) <= MAX_ENDS**2 and len(visual) <= MAX_ENDS**2,
                "hypothesis cap exceeded")
        opts = sorted(speech+visual,
                      key=lambda c: (c["end_ms"]-c["start_ms"], c["start_ms"], c["end_ms"], c["route"]))
        unique = {}
        for c in opts:
            k = (c["start_ms"], c["end_ms"])
            if k in unique:
                unique[k]["alternative_route_evidence"].append(c)
            else:
                unique[k] = {**c, "alternative_route_evidence": []}
        # Allocate one slot to each differing modality if possible; keep shortest first.
        menu = list(unique.values())[:MAX_MENU]
        for route in ("speech", "visual"):
            if not any(c["route"] == route or any(z["route"] == route for z in c["alternative_route_evidence"]) for c in menu):
                alt = next((c for c in unique.values() if c["route"] == route), None)
                if alt and len(menu) == MAX_MENU:
                    menu[-1] = alt
        return {"status": "structural_hypotheses" if menu else "abstain",
                "reason": [s for s in (sr, vr) if s],
                "unknown_flags": notices, "menu": menu,
                "candidate_count_before_cap": len(unique)}


def replay_source(m, evidence, manifest_entry):
    require(m["source"]["source_id"] == evidence["source_id"] == manifest_entry["source_id"],
            "source identity mismatch")
    require(m["source"]["duration_ms"] == evidence["duration_ms"], "clock mismatch")
    require(m["stock"] == manifest_entry["stock_nomination_ids"]
            and len(m["stock"]) == len(set(m["stock"])) == 8, "stock nomination mismatch")
    t = perf_counter()
    graph = EventGraph(evidence)
    index_seconds = perf_counter() - t
    rows = []
    t = perf_counter()
    for cid in m["stock"]:
        slot = m["slots"][cid]
        anchor_id = slot["event_anchor_id"]
        a = graph.leaves.get(anchor_id)
        if a:
            require([a.start, a.end] == slot["event_anchor_span_ms"], "anchor span mismatch")
        graph_result = graph.propose(anchor_id)
        stock = [slot["start_ms"], slot["end_ms"]]
        preferred = ([graph_result["menu"][0]["start_ms"], graph_result["menu"][0]["end_ms"]]
                     if graph_result["menu"] else None)
        rows.append({"candidate_id": cid, "stock_global_rank": slot["global_rank"],
                     "anchor_id": anchor_id, "anchor_span_ms": slot["event_anchor_span_ms"],
                     "stock_span_ms": stock, "stock_menu_spans_ms": [[z["start_ms"], z["end_ms"]] for z in slot["menu"]],
                     "preferred_span_ms": preferred, "changed": preferred is not None and preferred != stock,
                     **graph_result})
    return {"key": manifest_entry["key"], "source_id": evidence["source_id"],
            "duration_ms": graph.duration, "index_seconds": index_seconds,
            "proposal_seconds": perf_counter()-t, "rows": rows}


def replay(root):
    freeze = Path(root)/"exploratory-freeze"
    seal = load(freeze/"seal.json")
    manifest = verified(freeze/"nomination-manifest.json", seal["manifest_sha256"])
    require(manifest["mode"] == "exploratory label-blind, no split or ground truth", "unexpected manifest mode")
    results = []
    for source in manifest["sources"]:
        metadata = verified(source["metadata_path"], source["metadata_sha256"])
        ev = verified(metadata["source"]["evidence_path"], metadata["source"]["evidence_sha256"])
        results.append(replay_source(metadata, ev, source))
    counts = Counter(r["status"] for s in results for r in s["rows"])
    counts["changed"] = sum(r["changed"] for s in results for r in s["rows"])
    counts["same"] = counts["structural_hypotheses"] - counts["changed"]
    return {"version": "r13-event-graph/1", "mode": "label_blind_development_only",
            "source_manifest_sha256": seal["manifest_sha256"], "code_sha256": digest(__file__),
            "counts": dict(counts), "max_menu": max(len(r["menu"]) for s in results for r in s["rows"]),
            "index_and_proposal_seconds": sum(s["index_seconds"]+s["proposal_seconds"] for s in results),
            "sources": results}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    result = replay(args.root)
    with Path(args.out).open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, allow_nan=False)
    print(json.dumps({k: v for k,v in result.items() if k != "sources"}, indent=2))


if __name__ == "__main__":
    main()

