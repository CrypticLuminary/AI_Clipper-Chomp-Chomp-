"""Research-only complete observed-edge vocabulary and factorized GBNF.

No media or model operation. Boundary constraints enforce geometry and
role-aware identity, not factual entailment or editorial closure.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
from math import floor, ceil
import json
import re

from .artifacts import artifact_key

MAX_REFS = 256
MAX_GRAMMAR_BYTES = 96 * 1024
REF_ID = re.compile(r"(?:F|T)[0-9]{1,8}\Z")
FIELDS = frozenset(("boundary_pair", "anchor_id", "setup_refs", "payoff_refs", "story", "decision"))
DECISIONS = frozenset(("complete", "conditional", "reject"))


@dataclass(frozen=True)
class Boundary:
    id: str
    ref_id: str | None
    role: str
    ms: int


@dataclass(frozen=True)
class EvidenceRef:
    id: str
    start: Fraction
    end: Fraction
    point: bool


@dataclass(frozen=True)
class BoundaryVocabulary:
    source_id: str
    scope_ms: tuple[int, int]
    min_ms: int
    max_ms: int
    refs: tuple[EvidenceRef, ...]
    starts: tuple[Boundary, ...]
    ends: tuple[Boundary, ...]
    # Each start's allowed ends are a contiguous slice in sorted end times.
    ranges: tuple[tuple[int, int], ...]
    sha256: str

    @property
    def pair_count(self):
        return sum(hi-lo for lo,hi in self.ranges)

    def as_dict(self):
        def edge(e):
            return {"id":e.id,"ref_id":e.ref_id,"role":e.role,"ms":e.ms}
        return {"schema":"chomp-boundary-pairs/1","source_id":self.source_id,
                "scope_ms":list(self.scope_ms),"min_ms":self.min_ms,"max_ms":self.max_ms,
                "sha256":self.sha256,"pair_count":self.pair_count,
                "refs":[{"id":r.id,"start":[r.start.numerator,r.start.denominator],
                         "end":[r.end.numerator,r.end.denominator],"point":r.point} for r in self.refs],
                "starts":[edge(e) for e in self.starts],"ends":[edge(e) for e in self.ends],
                "ranges":[list(r) for r in self.ranges],
                "scope_policy":"source-local exact rational input; integer floor start, point floor+1 end, span ceil end",
                "closure":"unknown; geometry only"}


def _exact(value):
    # Reject floats/bools rather than introduce clock ambiguity.
    if type(value) is int or isinstance(value,Fraction):
        return Fraction(value)
    raise ValueError("reference must carry exact integer/rational time")


def build_boundary_vocabulary(refs, source_id, scope_ms=(0,150000), min_ms=6000,max_ms=45000):
    """Include *every* supplied observed start/end and corresponding scope edges.
    Never prune to a ranked shortlist. No raw evidence or timestamps altered.
    """
    if not isinstance(source_id,str) or not re.fullmatch(r"sha256:[0-9a-f]{64}",source_id):
        raise ValueError("invalid source identity")
    if (len(scope_ms)!=2 or any(type(v) is not int for v in scope_ms)
            or not 0<=scope_ms[0]<scope_ms[1]
            or type(min_ms) is not int or type(max_ms) is not int
            or not 6000<=min_ms<=max_ms<=45000):
        raise ValueError("invalid scope/duration")
    scope=tuple(scope_ms); left,right=scope
    if not isinstance(refs,dict) or len(refs)>MAX_REFS:
        raise ValueError("reference vocabulary over full-vocabulary bound; do not truncate")
    leaves=[]; starts=[Boundary("S_SCOPE",None,"start",left)]
    ends=[Boundary("E_SCOPE",None,"end",right)]
    for key,ref in refs.items():
        if not isinstance(key,str) or not REF_ID.fullmatch(key):
            raise ValueError("invalid observed evidence ID")
        if not isinstance(ref,(tuple,list)) or len(ref)!=3 or type(ref[2]) is not bool:
            raise ValueError("invalid reference record")
        s,e,point=_exact(ref[0]),_exact(ref[1]),ref[2]
        if not left<=s<=e<=right or s>=right or point!=(s==e):
            raise ValueError("invalid point/span scope")
        leaves.append(EvidenceRef(key,s,e,point))
        starts.append(Boundary("S_"+key,key,"start",floor(s)))
        ends.append(Boundary("E_"+key,key,"end",floor(e)+1 if point else ceil(e)))
    leaves=tuple(sorted(leaves,key=lambda r:r.id))
    starts=tuple(sorted(starts,key=lambda e:(e.ms,e.id)))
    ends=tuple(sorted(ends,key=lambda e:(e.ms,e.id)))
    values=tuple(e.ms for e in ends)
    ranges=tuple((bisect_left(values,s.ms+min_ms),bisect_right(values,s.ms+max_ms)) for s in starts)
    identity=artifact_key(["boundary-pairs/1",source_id,list(scope),min_ms,max_ms,
                            [[r.id,[r.start.numerator,r.start.denominator],[r.end.numerator,r.end.denominator],r.point] for r in leaves]])
    return BoundaryVocabulary(source_id,scope,min_ms,max_ms,leaves,starts,ends,ranges,identity)


def boundary_legend(vocab):
    """Compact prompt legend; the existing observed F/T rows define all aliases."""
    lo,hi=vocab.scope_ms
    return (f"Choose boundary_pair as S_<observed ID>:E_<observed ID>, or NONE. "
            "Each F or T row defines both its own S_ and E_ aliases; do not mix start/end roles. "
            f"S_SCOPE={lo}, E_SCOPE={hi} local ms are also available. "
            "For F point aliases the compiler uses floor(actual time) as start and the smallest integer "
            "strictly after that point as end; T aliases use its whole reported span's floor start / ceil end. "
            f"Only legal {vocab.min_ms}-{vocab.max_ms}ms pairs of these observed edges can be emitted. "
            "Existing setup_refs/payoff_refs still must be fully within the exact cut. "
            "Return an empty proposals array when no supported complete cut, or NONE with conditional/reject; "
            "no mandatory count. Do not invent times, references, or facts.")


def direct_pair_grammar(vocab: BoundaryVocabulary):
    """Factorize all legal pairs via shared end-range subrules.

    Uses the simple b13099 GBNF syntax (literal, alternative, sequence,
    character class, bounded repetition). It is independently relation-tested;
    this is not native-runtime validation or semantic correctness proof.
    """
    if not isinstance(vocab,BoundaryVocabulary):
        raise TypeError("BoundaryVocabulary required")
    lit=lambda x:json.dumps(x,ensure_ascii=True)
    nodes={}
    range_rules={}
    def node(lo,hi):
        key=(lo,hi)
        if key in nodes:return nodes[key][0]
        name=f"end-node-{lo}-{hi}"
        if hi-lo==1:
            body=lit(vocab.ends[lo].id)
        else:
            mid=(lo+hi)//2
            body=f"{node(lo,mid)} | {node(mid,hi)}"
        nodes[key]=(name,body)
        return name
    def cover(lo,hi,a,b):
        if b<=lo or hi<=a:return ()
        if a<=lo and hi<=b:return (node(lo,hi),)
        mid=(lo+hi)//2
        return cover(lo,mid,a,b)+cover(mid,hi,a,b)
    parts=[]
    for start,(a,b) in zip(vocab.starts,vocab.ranges):
        if a==b:continue
        key=(a,b)
        if key not in range_rules:
            name=f"end-range-{a}-{b}"
            blocks=cover(0,len(vocab.ends),a,b)
            if not blocks:raise AssertionError("missing range decomposition")
            range_rules[key]=(name," | ".join(blocks))
        parts.append(f'{lit(start.id+":")} {range_rules[key][0]}')
    # Use fixed field order like the existing schema converter. Only boundary
    # representation replaced: all narrative/reference fields remain free.
    quote=lit(chr(34))
    pair_body=f'{quote} ("NONE" | pair-starts) {quote} ws' if parts else f'{quote} "NONE" {quote} ws'
    rules=[
      'root ::= ws "{" ws "\\"proposals\\"" ws ":" ws "[" ws (proposal ("," ws proposal)?)? "]" ws "}" ws',
      'proposal ::= "{" ws "\\"boundary_pair\\"" ws ":" ws pair-value "," ws "\\"anchor_id\\"" ws ":" ws string "," ws "\\"setup_refs\\"" ws ":" ws refs "," ws "\\"payoff_refs\\"" ws ":" ws refs "," ws "\\"story\\"" ws ":" ws string "," ws "\\"decision\\"" ws ":" ws decision "}" ws',
      "pair-value ::= "+pair_body,
      'refs ::= "[" ws string ("," ws string){0,7} "]" ws',
      'decision ::= ("\\"complete\\"" | "\\"conditional\\"" | "\\"reject\\"") ws',
      f"string ::= {quote} char* {quote} ws",
      r'char ::= [^"\\\x7F\x00-\x1F] | [\\] (["\\bfnrt] | "u" [0-9a-fA-F]{4})',
      r'ws ::= | " " | "\n" [ \t]{0,20}',
    ]
    if parts:
        rules.append("pair-starts ::= "+" | ".join(parts))
    rules.extend(name+" ::= "+body for name,body in range_rules.values())
    rules.extend(name+" ::= "+body for name,body in nodes.values())
    grammar="\n".join(rules)+"\n"
    if len(grammar.encode("utf-8"))>MAX_GRAMMAR_BYTES:
        raise ValueError("full legal grammar exceeds bound; stop, do not prune")
    return grammar


def parse_boundary_response(raw):
    """Reject malformed/duplicate-key JSON independently of grammar."""
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError("duplicate JSON key")
            result[k]=v
        return result
    def invalid(_):
        raise ValueError("nonfinite JSON")
    if not isinstance(raw,str):raise TypeError("raw response text required")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def _contained(r,s,e):
    return s<=r.start<e if r.point else s<=r.start<r.end<=e


def compile_boundary_proposals(value,vocab:BoundaryVocabulary):
    """Return (old-shape valid proposals, per-raw-row audit).
    Invalid rows are retained verbatim in audit, never silently trimmed/repaired.
    Old shared compiler independently applies nonoverlap and complete decisions.
    """
    if not isinstance(value,dict) or set(value)!={"proposals"}:
        raise ValueError("wrong response fields")
    rows=value["proposals"]
    if not isinstance(rows,list) or len(rows)>2:
        raise ValueError("invalid proposal list")
    starts={s.id:(s,span) for s,span in zip(vocab.starts,vocab.ranges)}
    ends={e.id:(e,index) for index,e in enumerate(vocab.ends)}
    refs={r.id:r for r in vocab.refs}
    compiled=[]; audit=[]
    for i,p in enumerate(rows):
        if (not isinstance(p,dict) or set(p)!=FIELDS
                or any(not isinstance(p[k],str) for k in ("boundary_pair","anchor_id","story","decision"))
                or p["decision"] not in DECISIONS
                or any(not isinstance(p[k],list) or not 1<=len(p[k])<=8
                       or any(not isinstance(x,str) for x in p[k]) for k in ("setup_refs","payoff_refs"))):
            raise ValueError("invalid proposal structure")
        rec={"raw_id":f"C{i+1}","proposal":p,"source_id":vocab.source_id,
             "vocabulary_sha256":vocab.sha256,"issues":[],"status":"rejected"}
        audit.append(rec)
        if p["boundary_pair"]=="NONE":
            if p["decision"]=="complete":rec["issues"].append("none_marked_complete")
            elif p["anchor_id"]:rec["issues"].append("unexpected_mandatory_anchor")
            else:rec["status"]="explicit_none"
            continue
        pair=p["boundary_pair"].split(":")
        if len(pair)!=2 or pair[0] not in starts or pair[1] not in ends:
            rec["issues"].append("invalid_role_or_edge_id");continue
        s,(lo,hi)=starts[pair[0]]; e,idx=ends[pair[1]]
        if not lo<=idx<hi or not vocab.scope_ms[0]<=s.ms<e.ms<=vocab.scope_ms[1] or not vocab.min_ms<=e.ms-s.ms<=vocab.max_ms:
            rec["issues"].append("duration_or_scope");continue
        if p["anchor_id"]:rec["issues"].append("unexpected_mandatory_anchor")
        ids=p["setup_refs"]+p["payoff_refs"]
        if any(r not in refs or not _contained(refs[r],s.ms,e.ms) for r in ids):
            rec["issues"].append("missing_or_outside_support")
        rec["compiled_boundaries_ms"]=[s.ms,e.ms]
        if rec["issues"]:continue
        converted={"start_ms":s.ms,"end_ms":e.ms,**{k:v for k,v in p.items() if k!="boundary_pair"}}
        compiled.append(converted); rec["status"]="geometry_only";rec["compiled_id"]=f"C{len(compiled)}"
    return {"proposals":compiled},tuple(audit)

