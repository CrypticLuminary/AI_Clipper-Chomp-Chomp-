"""Bounded extractive search plans. No query is an event fact or clip decision."""
from dataclasses import asdict, dataclass
from fractions import Fraction
from collections import Counter
import json
import re
from .semantic_retrieval import WitnessIndex, VectorBank, digest

MAX_QUERIES = 32
MAX_TEXT = 240
ROUTES = ("speech", "visual", "campaign", "coverage")

@dataclass(frozen=True)
class CampaignQuery:
    text: str
    document_sha256: str
    reference: str

@dataclass(frozen=True)
class SearchIntent:
    query_id: str
    source_id: str
    index_key: str
    scope_ms: tuple[int, int]
    kind: str
    route: str
    origin: str
    query_text: str | None
    image_witness_id: str | None
    image_bank_key: str | None
    seed_time_ms: tuple[int, int] | None
    seed_witness_ids: tuple[str, ...]
    context_witness_ids: tuple[str, ...]
    excluded_self_hit_ids: tuple[str, ...]
    campaign_document_sha256: str | None
    campaign_reference: str | None
    execution_status: str
    unknowns: tuple[str, ...]

@dataclass(frozen=True)
class QueryPlan:
    source_id: str
    index_key: str
    scope_ms: tuple[int, int]
    max_queries: int
    intents: tuple[SearchIntent, ...]
    route_pool_counts: tuple[tuple[str, int], ...]
    route_selected_counts: tuple[tuple[str, int], ...]
    duplicates: tuple[tuple[str, str], ...]
    suppressed_intent_ids: tuple[str, ...]
    unknowns: tuple[str, ...]
    def as_dict(self):
        return {"schema":"chomp-semantic-query-plan/1", **asdict(self)}

def _rational(t):
    return None if t is None else (t.numerator,t.denominator)

def _literal(text):
    # Preserve complete source-present row or complete delimited clause.
    # Never fabricate words, normalize spelling, translate, or cut a long
    # undelimited utterance into a misleading fragment.
    s=text.strip()
    if len(s)<=MAX_TEXT:
        return s or None
    for part in re.split(r"(?<=[.!?。！？])\s+",s):
        if 0<len(part)<=MAX_TEXT:
            return part
    return None

def _text_key(text):
    return " ".join(text.casefold().split())

def _tokens(text):
    return set(re.findall(r"\w+",text.casefold(),re.UNICODE))

def _distance(t, selected, scope):
    if t is None:
        return Fraction(0)
    if not selected:
        return min(t-scope[0],scope[1]-t)
    return min(abs(t-u) for u in selected)

def plan_queries(index: WitnessIndex, *, campaign_queries=(), visual_bank=None,
                 scope_ms=None, max_queries=8, near_duplicate_ms=12000,
                 adjacent_context_ms=5000):
    """Generate at most max_queries independent requests; no query embeddings.

    Speech phrases are exact substrings of ASR, not actual verified speech.
    A question marker is a scouting priority, never speaker/answer evidence.
    Visual intents are actual points; no image-to-image executor is asserted.
    Reserve is observed-time coverage, never silence/low-motion inference.
    Campaign text is independently supplied, never an observed event.
    """
    if not isinstance(index,WitnessIndex):
        raise ValueError("index required")
    scope=index.scope if scope_ms is None else tuple(scope_ms)
    if len(scope)!=2 or any(type(t) is not int for t in scope) or not index.scope[0]<=scope[0]<scope[1]<=index.scope[1]:
        raise ValueError("invalid scope")
    if (type(max_queries) is not int or not 0<=max_queries<=MAX_QUERIES
        or type(near_duplicate_ms) is not int or not 0<=near_duplicate_ms<=60000
        or type(adjacent_context_ms) is not int or not 0<=adjacent_context_ms<=30000):
        raise ValueError("invalid query budget")
    rows=index.allowed(scope)
    full=index.allowed()
    bank_ids=set()
    if visual_bank is not None:
        if (not isinstance(visual_bank,VectorBank) or visual_bank.source_key!=index.key
            or visual_bank.lane!="image_dense" or any(k not in full or full[k].modality!="visual" for k in visual_bank.ids)):
            raise ValueError("invalid visual bank identity")
        bank_ids=set(visual_bank.ids)
    if not isinstance(campaign_queries,(tuple,list)) or len(campaign_queries)>MAX_QUERIES:
        raise ValueError("invalid campaign queries")
    idxkey=index.key; pools={r:[] for r in ROUTES}
    duplicates=[]
    # Candidate records include route-local score but never expose score as
    # evidence or compare scores across routes.
    def add(route,kind,origin,w=None,query=None,ctx=(),excluded=(),campaign=None,quality=(),unknowns=(),image=None,status="query_intent_only"):
        t=None if w is None else w.start
        seed=() if w is None else (w.id,)
        data=dict(source_id=index.source_id,index_key=idxkey,scope_ms=scope,kind=kind,route=route,origin=origin,
                  query_text=query,image_witness_id=image,image_bank_key=visual_bank.key if image in bank_ids else None,
                  seed_time_ms=_rational(t),seed_witness_ids=seed,context_witness_ids=tuple(ctx),
                  excluded_self_hit_ids=tuple(excluded),campaign_document_sha256=None if campaign is None else campaign.document_sha256,
                  campaign_reference=None if campaign is None else campaign.reference,execution_status=status,unknowns=tuple(unknowns))
        intent=SearchIntent("Q-"+digest(data)[:24],**data)
        pools[route].append((quality,t,intent))
    speech=[w for w in rows.values() if w.modality=="speech"]
    texts=[_literal(json.loads(w.payload_json)["text"]) for w in speech]
    token_sets=[_tokens(t) if t else set() for t in texts]
    freq=Counter(tok for tokens in token_sets for tok in tokens)
    # Dedup only exact case/whitespace-normalized source phrase within
    # fixed proximity of first representative; distant repeats retained.
    last={}; groups={}; representatives=[]
    for i,(w,t) in enumerate(zip(speech,texts)):
        if not t: continue
        key=_text_key(t)
        prev=last.get(key)
        if prev is not None and w.start-speech[prev].start<=near_duplicate_ms:
            groups[prev].append(w.id); duplicates.append((w.id,speech[prev].id))
        else:
            last[key]=i; groups[i]=[w.id]; representatives.append(i)
    for i in representatives:
        w,t=speech[i],texts[i]
        # Adjacent nonoverlapping reported segment, not a diarized turn.
        ctx=[]
        if i>0 and 0<=w.start-speech[i-1].end<=adjacent_context_ms:
            ctx.append(speech[i-1].id)
        if i+1<len(speech) and 0<=speech[i+1].start-w.end<=adjacent_context_ms:
            ctx.append(speech[i+1].id)
        tokens=token_sets[i]
        rare=sum((Fraction(1,freq[token]) for token in tokens),Fraction(0))/max(1,len(tokens))
        # Exact punctuation cue, not a language-dependent guess.
        question=t.endswith(("?","？"))
        quality=(int(question),rare)
        add("speech","extractive_text","observed_seed",w,t,ctx,tuple(dict.fromkeys(groups[i]+ctx)),quality=quality,
            unknowns=("estimated_asr_not_verified_quote","speaker_unknown","question_answer_relation_unknown","highlight_value_unknown"),
            status="text_query_intent")
    visual=[w for w in rows.values() if w.modality=="visual"]
    for w in visual:
        if visual_bank is not None and w.id not in bank_ids:
            continue
        add("visual","image_witness","observed_seed",w,excluded=(w.id,),image=w.id,
            unknowns=("visual_point_not_action_duration","image_similarity_not_event_identity","highlight_value_unknown","image_query_executor_not_verified"),
            status="image_query_intent_unexecuted")
    seen_campaign=set()
    for c in campaign_queries:
        if (not isinstance(c,CampaignQuery) or not isinstance(c.text,str) or not 0<len(c.text.strip())<=MAX_TEXT
            or not isinstance(c.document_sha256,str) or not re.fullmatch(r"[0-9a-f]{64}",c.document_sha256)
            or not isinstance(c.reference,str) or not c.reference.strip()):
            raise ValueError("unbound campaign query")
        key=(c.document_sha256,c.reference,c.text)
        if key in seen_campaign: continue
        seen_campaign.add(key)
        add("campaign","campaign_literal","campaign_requirement",query=c.text,campaign=c,
            unknowns=("campaign_request_not_observed_event","highlight_value_unknown"),status="text_query_intent")
    # Coverage from actual witnesses only. Do not infer quiet from lack of
    # speech or use unsupported acoustic records as events.
    for w in rows.values():
        if w.modality not in ("speech","visual"): continue
        add("coverage","time_neighborhood","bounded_exploration",w,excluded=(w.id,),
            unknowns=("quiet_status_unknown","event_unknown","highlight_value_unknown"),status="geometry_intent_only")
    counts=tuple((r,len(pools[r])) for r in ROUTES)
    chosen=[];times=[];selected_ids=set()
    # Reserve one opportunity for each available route when capacity permits.
    # Round robin rather than imposing quotas or forcing selection.
    for _ in range(max_queries):
        progressed=False
        for route in ROUTES:
            if len(chosen)>=max_queries: break
            candidates=[p for p in pools[route] if p[2].query_id not in selected_ids
                         and (route!="coverage" or not set(p[2].seed_witness_ids).intersection(
                            i for q in chosen for i in q.seed_witness_ids))]
            if not candidates: continue
            # Prefer uncovered time over within-route cue priority. Speech
            # cue priorities are kept separate from visual/campaign/coverage.
            pick=max(candidates,key=lambda p:(_distance(p[1],times,scope),p[0],
                   -(p[1] or Fraction(0)),p[2].query_id))
            _,t,q=pick;chosen.append(q);selected_ids.add(q.query_id)
            if t is not None: times.append(t)
            progressed=True
        if not progressed: break
    suppressed=tuple(q.query_id for route in ROUTES for _,_,q in pools[route] if q.query_id not in selected_ids)
    selected_counts=tuple((route,sum(q.route==route for q in chosen)) for route in ROUTES)
    return QueryPlan(index.source_id,idxkey,scope,max_queries,tuple(chosen),counts,selected_counts,tuple(duplicates),suppressed,
                     ("query_plan_only_no_retrieval","no_event_or_closure_claim","exclude_seed_and_already_supplied_context_from_incremental_retrieval_gain","quiet_not_measured"))

