"""Bounded evidence-menu construction, never semantic selection or approval.

Shadow-only. Inputs are source-bound observed point/span records from
EvidenceIndex. A seed is a retrieval cue, not a verified payoff. All menu
boundaries have an explicit source-scope or observation reference. ASR
boundaries remain estimated, and gaps are never interpreted as silence.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import ceil, floor
import json

from .artifacts import artifact_key
from .evidence_index import EvidenceIndex, EvidenceObservation

LANES = ("speech", "visual", "audio")
TEMPLATES = (
    ("backward_setup", 16000, 4000),
    ("forward_qualification", 9000, 12000),
    ("compact_context", 7000, 5000),
    ("wide_context", 27000, 9000),
)
MAX_EDGES = 12
EDGE_TOL_MS = 4000
MAX_FALLBACK_STARTS = 256


@dataclass(frozen=True)
class AnchorSeed:
    anchor_id: str
    route: str
    required_groups: tuple[tuple[str, ...], ...] = ()
    optional_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Edge:
    ms: int
    ref: str | None
    kind: str  # scope_start/end, point_start/end, interval_start/end
    seam_status: str = "not_inside_known_asr_estimate"
    crossing_count: int = 0


@dataclass(frozen=True)
class Candidate:
    id: str
    source_id: str
    anchor_id: str
    route: str
    template: str
    start_ms: int
    end_ms: int
    start_edge: Edge
    end_edge: Edge
    required_groups: tuple[tuple[str, ...], ...]
    contained_group_ids: tuple[tuple[str, ...], ...]
    optional_contained_ids: tuple[str, ...]
    optional_outside_ids: tuple[str, ...]
    optional_unknown_ids: tuple[str, ...]
    context_before_ids: tuple[str, ...]
    context_after_ids: tuple[str, ...]
    closure: str = "unknown"
    disposition: str = "geometry_only"
    seam_status: str = "not_inside_known_asr_estimate"


@dataclass(frozen=True)
class SearchReceipt:
    template_options: int = 0
    fallback_start_edges: int = 0
    fallback_start_probes: int = 0
    fallback_end_edges: int = 0
    fallback_exhaustive: bool | None = None
    fallback_status: str = "not_needed"


@dataclass(frozen=True)
class SeedResult:
    seed: AnchorSeed
    status: str
    candidates: tuple[Candidate, ...]
    search: SearchReceipt = SearchReceipt()


@dataclass(frozen=True)
class CandidatePlan:
    source_id: str
    scope_ms: tuple[int, int]
    source_index_sha256: str
    seeds: tuple[SeedResult, ...]
    coverage_json: str
    status: str = "geometry_only"

    def as_dict(self):
        return {
            "schema": "chomp-evidence-constructor/2",
            "source_id": self.source_id,
            "scope_ms": list(self.scope_ms),
            "source_index_sha256": self.source_index_sha256,
            "status": self.status,
            "seeds": [
                {"seed": asdict(row.seed), "status": row.status,
                 "candidates": [asdict(c) for c in row.candidates], "search": asdict(row.search)}
                for row in self.seeds
            ],
            "coverage": json.loads(self.coverage_json),
            "limitations": ["No semantic action, payoff, silence, or clip approval inferred",
                            "Only contained evidence geometry; ASR alignment estimated",
                            "ASR seam estimates are a soft risk, not proven speech continuity",
                            "Bounded alternatives, not exhaustive feasible-menu oracle"],
        }


def _inside(obs: EvidenceObservation, start: int, end: int) -> bool:
    if obs.point:
        return start <= obs.start < end
    return start <= obs.start and obs.end <= end


def _spread(rows, count):
    """Deterministic equal-count temporal coverage, not salience ranking."""
    if count <= 0 or not rows:
        return ()
    k = min(count, len(rows))
    return tuple(rows[((2 * i + 1) * len(rows)) // (2 * k)] for i in range(k))


def _anchor_eligible(o):
    return ((o.modality == "visual" and o.kind == "sample_point" and o.point)
            or (o.modality == "speech" and o.kind == "reported_utterance" and not o.point)
            or (o.modality == "audio" and o.kind == "acoustic_cue"))


def _auto_seeds(rows, scope, cap):
    rows = tuple(o for o in rows if _anchor_eligible(o))
    # Reserve a uniform source-time route when possible. No-speech does not
    # establish silence; visual samples are scout pointers, never action.
    lanes = {lane: tuple(o for o in rows if o.modality == lane) for lane in LANES}
    active = [lane for lane in LANES if lanes[lane]]
    if not active:
        return ()
    reserved = max(1, cap // 4) if cap > 1 else 0
    lane_budget = cap - reserved
    quota = {lane: 0 for lane in active}
    for i in range(lane_budget):
        lane = active[i % len(active)]
        quota[lane] += 1
    selected, used = [], set()
    for lane in active:
        for obs in _spread(lanes[lane], quota[lane]):
            selected.append(AnchorSeed(obs.id, lane + "_cue"))
            used.add(obs.id)
    left, right = scope
    # Uniform targets are acquisition controls, not claim evidence. Each
    # pointer still must map to an actual observation inside its time stratum.
    for i in range(reserved):
        a = Fraction(left) + Fraction((right-left)*i, reserved)
        b = Fraction(left) + Fraction((right-left)*(i+1), reserved)
        pool = [o for o in rows if o.id not in used and a <= o.start < b]
        if pool:
            obs = min(pool, key=lambda o: (abs(o.start - (a+b)/2), o.start, o.id))
            selected.append(AnchorSeed(obs.id, "uniform_coverage"))
            used.add(obs.id)
    return tuple(selected)


def _edge_key(edge):
    # Deterministic preference among equivalent time coordinates, not meaning.
    return (edge.kind.startswith("scope_"), edge.kind, edge.ref or "")


class _Edges:
    def __init__(self, rows, scope, speech_crossings=()):
        self.left, self.right = scope
        # ASR alignment is estimated. Retain boundary alternatives in an
        # utterance envelope as explicitly uncertain; never assert a clean seam.
        speech = sorted([(o.start, o.end) for o in rows if o.modality == "speech" and not o.point]
                        + list(speech_crossings))
        self.speech_starts = sorted(s for s, _ in speech)
        self.speech_ends = sorted(e for _, e in speech)

        self.starts, self.ends = {}, {}
        self._add(self.starts, Edge(self.left, None, "scope_start"))
        self._add(self.ends, Edge(self.right, None, "scope_end"))
        for o in rows:
            self._add(self.starts, Edge(floor(o.start), o.id,
                                        "point_start" if o.point else "interval_start"))
            # Smallest integer strictly beyond a point (half-open containment).
            # This is a legal compiler coordinate, not an observed instant.
            self._add(self.ends, Edge(floor(o.end)+1 if o.point else ceil(o.end),
                                      o.id, "point_end" if o.point else "interval_end"))
        self.start_times = sorted(self.starts)
        self.end_times = sorted(self.ends)
        self.clean_end_times = [t for t in self.end_times if not self.ends[t].crossing_count]
        self.soft_end_times = [t for t in self.end_times if self.ends[t].crossing_count]

    def _add(self, table, edge):
        if not self.left <= edge.ms <= self.right:
            return
        count = bisect_left(self.speech_starts, edge.ms) - bisect_right(self.speech_ends, edge.ms)
        if count:
            edge = Edge(edge.ms, edge.ref, edge.kind, "inside_estimated_speech", count)
        old = table.get(edge.ms)
        if old is None or _edge_key(edge) < _edge_key(old):
            table[edge.ms] = edge

    def nearby(self, target, lo, hi, *, start):
        times, table = (self.start_times, self.starts) if start else (self.end_times, self.ends)
        if lo > hi:
            return ()
        a = bisect_left(times, max(lo, target-EDGE_TOL_MS))
        b = bisect_right(times, min(hi, target+EDGE_TOL_MS))
        # Return bounded nearest endpoints with source provenance.
        near = sorted(times[a:b], key=lambda t: (abs(t-target), t))
        # Keep both uncertainty categories when observed; no hard seam veto.
        chosen = near[:MAX_EDGES]
        if chosen and all(table[t].crossing_count for t in chosen):
            clean = next((t for t in near if not table[t].crossing_count), None)
            if clean is not None: chosen[-1] = clean
        elif chosen and all(not table[t].crossing_count for t in chosen):
            soft = next((t for t in near if table[t].crossing_count), None)
            if soft is not None: chosen[-1] = soft
        return tuple(table[t] for t in chosen)

    @staticmethod
    def _nearest(times, lo, hi, target):
        a, b = bisect_left(times, lo), bisect_right(times, hi)
        if a >= b:
            return None
        i = bisect_left(times, target, a, b)
        choices = [times[k] for k in (i-1, i) if a <= k < b]
        return min(choices, key=lambda t: (abs(t-target), t))

    def fallback(self, anchor, groups, known, min_ms, max_ms, hint_end):
        # For any proposed start, the earliest possible end is the maximum
        # over the minimum legal end of each OR group. Any later end within
        # duration satisfies the same witnesses. This avoids quadratic pairs.
        # Only actual source-bound edges, with a bounded start-probe count.
        left = max(self.left, (floor(anchor.end)+1 if anchor.point else ceil(anchor.end))-max_ms)
        right = min(floor(anchor.start), self.right-min_ms)
        starts = self.start_times[bisect_left(self.start_times,left):bisect_right(self.start_times,right)]
        end_left = floor(anchor.end)+1 if anchor.point else ceil(anchor.end)
        end_right = min(self.right, floor(anchor.start)+max_ms)
        ends_count = max(0,bisect_right(self.end_times,end_right)-bisect_left(self.end_times,end_left))
        if not starts or not ends_count:
            return (), SearchReceipt(fallback_start_edges=len(starts),fallback_end_edges=ends_count,
                                     fallback_exhaustive=True,fallback_status="no_edge_vocabulary")
        exhaustive = len(starts) <= MAX_FALLBACK_STARTS
        probes = starts if exhaustive else [starts[0], *_spread(starts[1:-1],MAX_FALLBACK_STARTS-2), starts[-1]]
        variants = {False: None, True: None}
        for t in probes:
            earliest = t+min_ms
            for group in groups:
                available = [known[x] for x in group if x in known and t <= known[x].start]
                if not available:
                    break
                earliest = max(earliest,min(floor(o.end)+1 if o.point else ceil(o.end) for o in available))
            else:
                upper = min(self.right,t+max_ms)
                if earliest > upper: continue
                for pool in (self.clean_end_times,self.soft_end_times):
                    end = self._nearest(pool,earliest,upper,hint_end)
                    if end is None: continue
                    s,e = self.starts[t], self.ends[end]
                    soft = bool(s.crossing_count or e.crossing_count)
                    key=(abs(e.ms-hint_end),abs(s.ms-anchor.start),s.ms,e.ms)
                    prior=variants[soft]
                    if prior is None or key<prior[0]:
                        variants[soft]=(key,s,e)
        found=tuple((v[1],v[2]) for v in variants.values() if v is not None)
        status=("found" if found else "no_legal_edge_pair" if exhaustive else "bounded_search_miss")
        return found,SearchReceipt(fallback_start_edges=len(starts),fallback_start_probes=len(probes),
                                  fallback_end_edges=ends_count,fallback_exhaustive=exhaustive,
                                  fallback_status=status)


def _near_context(rows, anchor, start, end, required_ids):
    contained = [o for o in rows if o.id not in required_ids and _inside(o, start, end)]
    before, after = [], []
    for lane in LANES:
        # Whole observation before/after cue; overlap offers no order proof.
        b = [o for o in contained if o.modality == lane and o.end <= anchor.start
             and (not o.point or o.start < anchor.start)]
        a = [o for o in contained if o.modality == lane and o.start >= anchor.end
             and (not anchor.point or o.start > anchor.start)]
        if b:
            before.append(max(b, key=lambda o: (o.end, o.start, o.id)).id)
        if a:
            after.append(min(a, key=lambda o: (o.start, o.end, o.id)).id)
    return tuple(before), tuple(after)


def construct_candidates(index: EvidenceIndex, *, seeds=None, scope_ms=None,
                         min_ms=6000, max_ms=45000, max_anchors=8, max_menu=4):
    """Construct bounded menus; force neither quota nor event/closure semantics.

    Required groups are AND across groups, OR within a group. The anchor
    itself is always required. Group containment proves only geometry: a
    referenced observation is not automatically true or sufficient.
    Caller-provided optional IDs never block unrelated required geometry.
    Unknown mandatory IDs fail closed for that seed, not every sibling.
    """
    if not isinstance(index, EvidenceIndex):
        raise TypeError("EvidenceIndex required")
    if (not all(type(v) is int for v in (min_ms, max_ms, max_anchors, max_menu))
            or not 6000 <= min_ms <= max_ms <= 45000
            or not 1 <= max_anchors <= 64 or not 1 <= max_menu <= len(TEMPLATES)):
        raise ValueError("invalid constructor limits")
    scope = tuple(index.scope if scope_ms is None else scope_ms)
    if (len(scope) != 2 or any(type(v) is not int for v in scope)
            or not index.scope[0] <= scope[0] < scope[1] <= index.scope[1]):
        raise ValueError("scope outside index")
    left, right = scope
    all_rows = index.observations
    # Keep edge-intersecting speech spans for seam protection even when not
    # fully contained by the requested scope.
    rows = tuple(o for o in all_rows if _inside(o, left, right) and o.modality in LANES)
    known = {o.id: o for o in rows}
    known_source_ids = {o.id for o in all_rows}
    index_sha = artifact_key(index.as_dict())
    if seeds is None:
        chosen = _auto_seeds(rows, scope, max_anchors)
    else:
        chosen = tuple(seeds)
        if len(chosen) > max_anchors or any(not isinstance(s, AnchorSeed) for s in chosen):
            raise ValueError("invalid or over-budget seeds")
    if len({s.anchor_id for s in chosen}) != len(chosen):
        raise ValueError("duplicate seed anchors")
    coverage_index = json.loads(index.coverage_json)
    crossings = []
    for row in coverage_index.get("speech", {}).get("boundary_crossings", []):
        s, e = row["start_ms"], row["end_ms"]
        if (type(s) is not int or type(e) is not int or not 0 <= s < e
                or not (s < index.scope[0] < e or s < index.scope[1] < e)):
            raise ValueError("invalid speech boundary crossing")
        crossings.append((Fraction(s), Fraction(e)))
    edges = _Edges(all_rows, scope, crossings)
    results = []
    for seed in chosen:
        if (not isinstance(seed.anchor_id, str) or not seed.anchor_id
                or not isinstance(seed.route, str) or not seed.route
                or not isinstance(seed.required_groups, tuple)
                or not isinstance(seed.optional_ids, tuple)
                or any(not isinstance(g, tuple) or not g
                       or any(not isinstance(x, str) or not x for x in g)
                       or len(set(g)) != len(g) for g in seed.required_groups)
                or any(not isinstance(x, str) or not x for x in seed.optional_ids)
                or len(set(seed.optional_ids)) != len(seed.optional_ids)):
            raise ValueError("malformed seed")
        anchor = known.get(seed.anchor_id)
        groups = ((seed.anchor_id,),) + seed.required_groups
        required_ids = {x for g in groups for x in g}
        if anchor is None or any(not any(x in known for x in g) for g in groups):
            results.append(SeedResult(seed, "unavailable_required_reference", ()))
            continue
        if not _anchor_eligible(anchor):
            results.append(SeedResult(seed, "unsupported_anchor_kind", ()))
            continue
        # Never silently discard invalid alternatives: retain the declared groups.
        # An OR group can nevertheless be satisfied by its valid alternative.
        pivot = anchor.end
        # A bounded witness hint widens the search toward declared necessary
        # context. It is not a proof choice: every pair checks all alternatives.
        preferred = tuple(min((known[x] for x in g if x in known),
                              key=lambda o: (max(o.start-pivot, pivot-o.end, 0),
                                             o.end-o.start, o.start, o.id)) for g in groups)
        hint_start = min(floor(o.start) for o in preferred)
        hint_end = max(floor(o.end)+1 if o.point else ceil(o.end) for o in preferred)
        options, used, soft_variants = [], set(), []

        def add_option(name, s, e, satisfied):
            s_ms,e_ms=s.ms,e.ms
            optional = tuple(x for x in seed.optional_ids if x in known and _inside(known[x], s_ms, e_ms))
            outside = tuple(x for x in seed.optional_ids if x not in optional and x in known_source_ids)
            unknown = tuple(x for x in seed.optional_ids if x not in known_source_ids)
            before, after = _near_context(rows, anchor, s_ms, e_ms, required_ids)
            ident = artifact_key(["candidate/2", index.source_id, index_sha, list(scope), seed.anchor_id,
                                  seed.route, groups, seed.optional_ids, name, asdict(s), asdict(e)])
            seam = "inside_estimated_speech" if s.crossing_count or e.crossing_count else "not_inside_known_asr_estimate"
            options.append(Candidate(ident,index.source_id,seed.anchor_id,seed.route,name,
                                     s_ms,e_ms,s,e,groups,satisfied,optional,outside,unknown,before,after,
                                     seam_status=seam))
            used.add((s_ms,e_ms))
        for name, backward, forward in TEMPLATES:
            target_s = min(hint_start, floor(pivot)-backward)
            target_e = max(hint_end, ceil(pivot)+forward)
            target_s = max(left, target_s)
            target_e = min(right, target_e)
            starts = edges.nearby(target_s, left, floor(anchor.start), start=True)
            ends = edges.nearby(target_e, floor(anchor.end)+1 if anchor.point else ceil(anchor.end),
                                right, start=False)
            feasible = []
            for s in starts:
                for e in ends:
                    if not min_ms <= e.ms-s.ms <= max_ms or (s.ms, e.ms) in used:
                        continue
                    satisfied = tuple(tuple(x for x in g if x in known and _inside(known[x], s.ms, e.ms))
                                      for g in groups)
                    if not all(satisfied):
                        continue
                    feasible.append((bool(s.crossing_count or e.crossing_count),
                                     abs(s.ms-target_s)+abs(e.ms-target_e), s.ms,e.ms,s,e,satisfied))
            if not feasible:
                continue
            _,_,_,_,s,e,satisfied = min(feasible,key=lambda x:x[:4])
            if len(options)<max_menu:
                add_option(name,s,e,satisfied)
            soft=min((x for x in feasible if x[0]),key=lambda x:x[:4],default=None)
            if soft is not None:
                soft_variants.append((name,soft))
        # Preserve a soft estimated-ASR alternative when one was found and
        # the menu can afford it. This is a coverage variant, not a preference.
        if max_menu>=2 and not any(c.seam_status=="inside_estimated_speech" for c in options):
            choices=[(name,x) for name,x in soft_variants if (x[2],x[3]) not in used]
            if choices:
                name,x=min(choices,key=lambda q:q[1][:4])
                if len(options)==max_menu:
                    old=options.pop(); used.discard((old.start_ms,old.end_ms))
                add_option(name,x[4],x[5],x[6])
        search=SearchReceipt(template_options=len(options))
        if not options:
            if right-left<min_ms:
                search=SearchReceipt(fallback_exhaustive=True,fallback_status="scope_too_short")
            else:
                pairs,search=edges.fallback(anchor,groups,known,min_ms,max_ms,hint_end)
                for s,e in pairs[:max_menu]:
                    satisfied=tuple(tuple(x for x in g if x in known and _inside(known[x],s.ms,e.ms)) for g in groups)
                    if not all(satisfied):
                        raise AssertionError("fallback containment invariant")
                    add_option("bounded_feasible_edge_fallback",s,e,satisfied)
        results.append(SeedResult(seed,"geometry_only" if options else search.fallback_status,tuple(options),search))
    coverage = {
        "index": coverage_index,
        "scope_observations": {lane: sum(o.modality == lane for o in rows) for lane in LANES},
        "selected_routes": {route: sum(seed.route == route for seed in chosen)
                            for route in sorted({seed.route for seed in chosen})},
        "missing_or_unsampled_is_unknown": True,
        "quietness": "unknown",
        "generated_candidates": sum(len(r.candidates) for r in results),
        "soft_asr_seam_candidates": sum(c.seam_status=="inside_estimated_speech" for r in results for c in r.candidates),
        "fallback_candidates": sum(c.template=="bounded_feasible_edge_fallback" for r in results for c in r.candidates),
        "distinct_intervals": len({(c.start_ms, c.end_ms) for r in results for c in r.candidates}),
    }
    return CandidatePlan(index.source_id, scope, index_sha, tuple(results),
                         json.dumps(coverage, sort_keys=True, ensure_ascii=False, allow_nan=False),
                         "geometry_only")




