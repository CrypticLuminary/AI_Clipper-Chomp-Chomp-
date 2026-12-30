"""Source-bound temporal linkage of ranked retrieval witnesses (not event proof).

Ordered/unordered two/three-phase joins operate on actual points and reported
spans. Same-event identity is never inferred from temporal proximity alone.
No media, model, vector reranking, or production routing in this module.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from fractions import Fraction
from itertools import product
from math import floor, ceil, isfinite

from .semantic_retrieval import WitnessIndex, VectorBank, digest, rat

ROLES = ("before","core","after")
LANES = ("lexical","text_dense","image_dense")
MAX_PHASES=3
MAX_PHASE_HITS=10
MAX_CLIP_START_PROBES=256


@dataclass(frozen=True)
class PhaseSpec:
    query_id: str
    query: str
    role: str


@dataclass(frozen=True)
class PhaseHit:
    witness_id: str
    lane_ranks: tuple[tuple[str,int],...]
    declared_event_key: str | None = None

    @property
    def rank(self):
        return min(r for _,r in self.lane_ranks)


@dataclass(frozen=True)
class BoundPhase:
    spec: PhaseSpec
    source_id: str
    index_key: str
    scope_ms: tuple[int,int]
    hits: tuple[PhaseHit,...]
    lane_statuses: tuple[tuple[str,str],...]


@dataclass(frozen=True)
class PointBracket:
    witness_id: str
    previous_id: str | None
    previous_ms: tuple[int,int] | None
    next_id: str | None
    next_ms: tuple[int,int] | None
    status: str = "adjacent_sample_times_only_not_action_duration"


@dataclass(frozen=True)
class ClipEdge:
    ms: int
    witness_id: str | None
    role: str
    asr_estimate_crossings: int


@dataclass(frozen=True)
class ClipOption:
    start_ms: int
    end_ms: int
    start_edge: ClipEdge
    end_edge: ClipEdge
    required_witness_ids: tuple[str,...]
    status: str = "geometry_only"


@dataclass(frozen=True)
class TemporalHypothesis:
    id: str
    occurrence_hypothesis_id: str
    source_id: str
    phase_witnesses: tuple[tuple[str,str,str],...]
    evidence_union_ids: tuple[str,...]
    span_ms: tuple[int,int]
    exact_envelope_start_ms: tuple[int,int]
    exact_envelope_end_ms: tuple[int,int]
    point_brackets: tuple[PointBracket,...]
    same_event_status: str
    declared_event_key: str | None
    order_status: str
    gap_ms: tuple[tuple[int,int],...]
    clip_status: str
    clip_options: tuple[ClipOption,...]
    closure: str = "unknown"
    disposition: str = "temporal_hypothesis_not_semantic_proof"


@dataclass(frozen=True)
class TemporalResult:
    source_id: str
    index_key: str
    scope_ms: tuple[int,int]
    relation: str
    status: str
    hypotheses: tuple[TemporalHypothesis,...]
    phase_counts: tuple[tuple[str,int,int],...]
    rejections: tuple[tuple[str,int],...]
    searched_combinations: int
    candidate_groups: int

    def as_dict(self):
        return {"schema":"chomp-semantic-temporal/1",**asdict(self),
                "limitations":["Temporal envelope only, not action duration",
                               "No inferred cause, event identity, or editorial approval",
                               "Reported speech times are estimates; absent evidence remains unknown",
                               "Rank order within query only; no raw audio/cross-lane score fusion",
                               "Bounded search may miss combinations"]}


def _scope(index,scope):
    result=tuple(index.scope if scope is None else scope)
    if len(result)!=2 or any(type(x) is not int for x in result) or not index.scope[0]<=result[0]<result[1]<=index.scope[1]:
        raise ValueError("invalid scope")
    return result


def _phase_spec(spec):
    if (not isinstance(spec,PhaseSpec) or not isinstance(spec.query_id,str) or not spec.query_id
            or not isinstance(spec.query,str) or not spec.query.strip() or spec.role not in (*ROLES,"member")):
        raise ValueError("invalid explicit phase")


def bind_phase_hits(index: WitnessIndex, spec: PhaseSpec, results, *, banks=(), event_links=None, scope_ms=None):
    """Bind actual retrieval results to their exact index and query.
    Dense route must provide its original VectorBank, lexical uses index_key.
    event_links is explicit caller-declared witness→event occurrence identity (not category label),
    not created from proximity; same key does not certify semantic truth.
    """
    _phase_spec(spec);scope=_scope(index,scope_ms);allowed=index.allowed(scope)
    bank_map={b.key:b for b in banks if isinstance(b,VectorBank)}
    event_links={} if event_links is None else event_links
    if not isinstance(event_links,dict) or any(i not in allowed or not isinstance(k,str) or not k.strip()
                                               for i,k in event_links.items()):
        raise ValueError("invalid declared event linkage")
    found={};statuses=[];seen_lanes=set()
    for result in results:
        if not isinstance(result,dict) or result.get("lane") not in LANES:
            raise ValueError("unsupported retrieval lane")
        lane=result["lane"];status=result.get("status");hits=result.get("hits")
        if lane in seen_lanes or not isinstance(status,str) or not isinstance(hits,list) or len(hits)>100:
            raise ValueError("invalid/duplicate retrieval lane")
        seen_lanes.add(lane);statuses.append((lane,status))
        # Empty unsupported lexical result has no source/query metadata in
        # existing API, cannot yield any observation or hit.
        if status=="unsupported_query" and lane=="lexical" and not hits:
            continue
        if result.get("query")!=spec.query or tuple(result.get("scope_ms",()))!=scope or result.get("found") is not None:
            raise ValueError("phase query or scope mismatch")
        if lane=="lexical":
            if result.get("index_key")!=index.key or status not in ("lexical_matches","no_lexical_match"):
                raise ValueError("lexical index mismatch")
        else:
            bank=bank_map.get(result.get("bank_key"))
            if bank is None or bank.source_key!=index.key or bank.lane!=lane or status not in ("ranked_unverified","no_indexed_witness"):
                raise ValueError("dense source bank mismatch")
        if bool(hits)!=(status in ("lexical_matches","ranked_unverified")):
            raise ValueError("retrieval status mismatch")
        local_ids=set()
        for position,h in enumerate(hits,1):
            if not isinstance(h,dict) or type(h.get("rank")) is not int or h["rank"]!=position:
                raise ValueError("invalid rank")
            score=h.get("score")
            if type(score) not in (int,float) or not isfinite(score):
                raise ValueError("invalid score receipt")
            expected_score="fts5_bm25_lower_better" if lane=="lexical" else "cosine"
            if h.get("score_kind")!=expected_score:
                raise ValueError("retrieval score-space mismatch")
            record=h.get("witness")
            w=allowed.get(record.get("id")) if isinstance(record,dict) else None
            if w is None or w.record()!=record or w.id in local_ids:
                raise ValueError("unknown, altered, or duplicate witness")
            if w.modality!=("visual" if lane=="image_dense" else "speech"):
                raise ValueError("invalid witness modality")
            if lane!="lexical" and w.id not in bank.ids:
                raise ValueError("witness not in dense bank")
            local_ids.add(w.id);found.setdefault(w.id,[]).append((lane,position))
    hits=tuple(sorted((PhaseHit(i,tuple(sorted(r)),event_links.get(i)) for i,r in found.items()),
                      key=lambda h:(h.rank,allowed[h.witness_id].start,h.witness_id)))
    return BoundPhase(spec,index.source_id,index.key,scope,hits,tuple(sorted(statuses)))


def _ordered(a,b):
    # Adjacent complete spans may meet. A point exactly sharing an endpoint
    # is not strictly before/after another observation at that instant.
    return a.end<b.start or (a.end==b.start and a.start!=a.end and b.start!=b.end)


def _gaps(rows):
    ordered=sorted(rows,key=lambda w:(w.start,w.end,w.id))
    end=ordered[0].end;gaps=[]
    for row in ordered[1:]:
        gaps.append(max(Fraction(0),row.start-end))
        end=max(end,row.end)
    return tuple(gaps)


def _point_brackets(rows,all_rows):
    points=[w for w in all_rows if w.modality=="visual"]
    times=[w.start for w in points]
    out=[]
    for w in rows:
        if w.modality!="visual":continue
        at_left=bisect_left(times,w.start)-1
        at_right=bisect_right(times,w.start)
        prev=points[at_left] if at_left>=0 else None
        nxt=points[at_right] if at_right<len(points) else None
        out.append(PointBracket(w.id,prev.id if prev else None,tuple(rat(prev.start)) if prev else None,
                                 nxt.id if nxt else None,tuple(rat(nxt.start)) if nxt else None))
    return tuple(out)


def _clip_options(witnesses, rows, scope, min_ms, max_ms, max_options):
    start=floor(min(w.start for w in witnesses))
    end=max(floor(w.end)+1 if w.start==w.end else ceil(w.end) for w in witnesses)
    if end-start>max_ms:return "support_envelope_exceeds_clip_limit",()
    if scope[1]-scope[0]<min_ms:return "scope_shorter_than_clip_minimum",()
    # All edges from actual observations or explicit scope, no arbitrary
    # padding/timestamp fabrication. Known ASR interiors are soft estimates.
    starts={scope[0]:None};ends={scope[1]:None}
    for w in rows:
        if w.modality not in ("visual","speech"):continue
        a=floor(w.start); b=floor(w.end)+1 if w.start==w.end else ceil(w.end)
        if scope[0]<=a<=start and a not in starts:starts[a]=w.id
        if end<=b<=scope[1] and b not in ends:ends[b]=w.id
    start_times=sorted(t for t in starts if end-max_ms<=t<=start)
    end_times=sorted(t for t in ends if end<=t<=min(scope[1],start+max_ms))
    if not start_times or not end_times:return "no_boundary_vocabulary",()
    exhaustive=len(start_times)<=MAX_CLIP_START_PROBES
    if not exhaustive:
        n=len(start_times)
        start_times=[start_times[(i*(n-1))//(MAX_CLIP_START_PROBES-1)] for i in range(MAX_CLIP_START_PROBES)]
    speech_starts=sorted(w.start for w in rows if w.modality=="speech")
    speech_ends=sorted(w.end for w in rows if w.modality=="speech")
    def crossings(t):
        return bisect_left(speech_starts,t)-bisect_right(speech_ends,t)
    pairs={}
    required=tuple(sorted(w.id for w in witnesses))
    for s in start_times:
        lo=bisect_left(end_times,max(end,s+min_ms));hi=bisect_right(end_times,min(scope[1],s+max_ms))
        if lo>=hi:continue
        # Shortest legal and optional later boundary per sampled start.
        for e in {end_times[lo],end_times[hi-1]}:
            assert all(s<=w.start<e if w.start==w.end else s<=w.start<w.end<=e for w in witnesses)
            pairs[s,e]=ClipOption(s,e,ClipEdge(s,starts[s],"start",crossings(s)),
                                    ClipEdge(e,ends[e],"end",crossings(e)),required)
    if not pairs:return ("no_legal_edge_pair" if exhaustive else "bounded_clip_search_miss"),()
    values=list(pairs.values())
    values.sort(key=lambda c:(c.start_edge.asr_estimate_crossings+c.end_edge.asr_estimate_crossings,
                              (start-c.start_ms)+(c.end_ms-end),c.start_ms,c.end_ms))
    choices=[values[0]]
    # Geometry variants: earlier context, later qualification; no inferred payoff.
    for key in (lambda c:(c.start_ms,c.end_ms),lambda c:(-c.end_ms,c.start_ms)):
        if len(choices)>=max_options:break
        pick=min(values,key=key)
        if pick not in choices:choices.append(pick)
    for c in values:
        if len(choices)>=max_options:break
        if c not in choices:choices.append(c)
    return "geometry_only",tuple(choices)


def link_phases(index:WitnessIndex, phases, *, relation="ordered",scope_ms=None,
                max_gap_ms=12000,max_event_ms=120000,max_hits_per_phase=MAX_PHASE_HITS,
                max_hypotheses=8,max_variants_per_occurrence=2,require_declared_event=False,
                min_clip_ms=6000,max_clip_ms=45000,max_clip_options=4):
    """Bounded join with exact evidence envelopes. Required phases are explicit.
    Returns temporal hypotheses; no same-event assertion from proximity.
    Query result can exceed clip duration; legal clip alternatives separate.
    """
    phases=tuple(phases);scope=_scope(index,scope_ms);allowed=index.allowed(scope)
    if (len(phases) not in (2,3) or relation not in ("ordered","unordered")
        or any(not isinstance(p,BoundPhase) for p in phases)
        or type(require_declared_event) is not bool
        or any(type(v) is not int for v in (max_gap_ms,max_event_ms,max_hits_per_phase,max_hypotheses,max_variants_per_occurrence,min_clip_ms,max_clip_ms,max_clip_options))
        or not 0<=max_gap_ms<=max_event_ms<=3600000 or max_event_ms==0
        or not 1<=max_hits_per_phase<=MAX_PHASE_HITS or not 1<=max_hypotheses<=32
        or not 1<=max_variants_per_occurrence<=4 or not 6000<=min_clip_ms<=max_clip_ms<=45000
        or not 1<=max_clip_options<=4):
        raise ValueError("invalid temporal join configuration")
    for p in phases:_phase_spec(p.spec)
    if len({p.spec.query_id for p in phases})!=len(phases):
        raise ValueError("duplicate phase query IDs")
    if relation=="ordered":
        if any(p.spec.role not in ROLES for p in phases) or len({p.spec.role for p in phases})!=len(phases):
            raise ValueError("ordered phases need unique before/core/after roles")
        phases=tuple(sorted(phases,key=lambda p:ROLES.index(p.spec.role)))
    pools=[];counts=[]
    for p in phases:
        if p.source_id!=index.source_id or p.index_key!=index.key or not scope[0]<=p.scope_ms[0]<p.scope_ms[1]<=scope[1]:
            raise ValueError("mixed source/index/scope")
        seen=set()
        for h in p.hits:
            if not isinstance(h,PhaseHit) or h.witness_id in seen or h.witness_id not in allowed or not h.lane_ranks:
                raise ValueError("invalid phase witness")
            w=allowed[h.witness_id]
            if not p.scope_ms[0]<=w.start<p.scope_ms[1] or w.end>p.scope_ms[1]:
                raise ValueError("phase witness outside bound search scope")
            if any(l not in LANES or type(r) is not int or r<1 for l,r in h.lane_ranks):
                raise ValueError("invalid lane ranks")
            seen.add(h.witness_id)
        pool=tuple(sorted(p.hits,key=lambda h:(h.rank,allowed[h.witness_id].start,h.witness_id)))[:max_hits_per_phase]
        counts.append((p.spec.query_id,len(p.hits),len(pool)));pools.append(pool)
    if any(not pool for pool in pools):
        return TemporalResult(index.source_id,index.key,scope,relation,"missing_phase_witness_unknown",(),tuple(counts),(),0,0)
    reject={};groups={};searched=0
    def fail(reason):reject[reason]=reject.get(reason,0)+1
    for combination in product(*pools):
        searched+=1
        ids=[h.witness_id for h in combination]
        if len(ids)!=len(set(ids)):
            fail("same_witness_not_independent_phase_evidence");continue
        keys={h.declared_event_key for h in combination if h.declared_event_key is not None}
        if len(keys)>1:
            fail("conflicting_declared_event_keys");continue
        common=next(iter(keys)) if len(keys)==1 and all(h.declared_event_key for h in combination) else None
        if require_declared_event and common is None:
            fail("same_event_binding_unknown");continue
        witnesses=tuple(allowed[i] for i in ids)
        if relation=="ordered" and any(not _ordered(a,b) for a,b in zip(witnesses,witnesses[1:])):
            fail("ordered_envelopes_not_established");continue
        gaps=_gaps(witnesses)
        if any(g>max_gap_ms for g in gaps):
            fail("maximum_gap_exceeded");continue
        earliest=min(w.start for w in witnesses);latest=max(w.end for w in witnesses)
        if latest-earliest>max_event_ms:
            fail("maximum_event_envelope_exceeded");continue
        # Keep distinct exact core occurrences. A shared explicit event key
        # groups variants, but even that is a caller hypothesis, not proof.
        core=next((h.witness_id for p,h in zip(phases,combination) if p.spec.role=="core"),None)
        occurrence=("declared",common) if common else ("core",core) if core else ("exact_witness_tuple",tuple(sorted(ids)))
        order=(sum(h.rank for h in combination),sum(gaps),earliest,latest,tuple(ids))
        groups.setdefault(occurrence,[]).append((order,combination,witnesses,gaps,common,earliest,latest))
    if not groups:
        return TemporalResult(index.source_id,index.key,scope,relation,"no_bounded_phase_link_unknown",(),tuple(counts),
                              tuple(sorted(reject.items())),searched,0)
    group_list=sorted(((key,sorted(items,key=lambda x:x[0])[:max_variants_per_occurrence])
                       for key,items in groups.items()),key=lambda x:x[1][0][0])
    # Round-robin distinct exact core occurrences before variants.
    chosen=[]
    for depth in range(max_variants_per_occurrence):
        for key,items in group_list:
            if depth<len(items):chosen.append((key,items[depth]))
            if len(chosen)>=max_hypotheses:break
        if len(chosen)>=max_hypotheses:break
    all_rows=tuple(allowed.values());outputs=[]
    for key,(_,combination,witnesses,gaps,common,earliest,latest) in chosen:
        roles=tuple((p.spec.query_id,p.spec.role,h.witness_id) for p,h in zip(phases,combination))
        union=tuple(sorted(w.id for w in witnesses))
        start=floor(earliest);end=max(floor(w.end)+1 if w.start==w.end else ceil(w.end) for w in witnesses)
        clip_status,clips=_clip_options(witnesses,all_rows,scope,min_clip_ms,max_clip_ms,max_clip_options)
        oid=digest(["temporal-occurrence/1",index.key,scope,[asdict(p.spec) for p in phases],key])
        ident=digest(["temporal-hypothesis/1",oid,roles])
        outputs.append(TemporalHypothesis(ident,oid,index.source_id,roles,union,(start,end),tuple(rat(earliest)),tuple(rat(latest)),
                                          _point_brackets(witnesses,all_rows),
                                          "caller_declared_common_event_unverified" if common else "same_event_unknown",
                                          common,"ordered_evidence_envelopes_only" if relation=="ordered" else "unordered_no_causal_claim",
                                          tuple(tuple(rat(g)) for g in gaps),clip_status,clips))
    return TemporalResult(index.source_id,index.key,scope,relation,"temporal_hypotheses_only",tuple(outputs),tuple(counts),
                          tuple(sorted(reject.items())),searched,len(groups))


