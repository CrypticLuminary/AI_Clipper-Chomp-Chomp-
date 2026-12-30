"""Pure exact relation and generated-grammar-subset controls.
The regex reader is an independent test oracle for this finite, acyclic GBNF
subset; it is NOT llama.cpp's native validator or an ML proof.
"""
import json
import re
from fractions import Fraction

import pytest

from chomp.evidence_boundary_pairs import (
    boundary_legend, build_boundary_vocabulary, compile_boundary_proposals,
    direct_pair_grammar, parse_boundary_response,
)

SOURCE="sha256:"+"a"*64


def vocab(refs=None,**kw):
    return build_boundary_vocabulary(refs if refs is not None else {
        "F01":(Fraction(1,3),Fraction(1,3),True),
        "F02":(20000,20000,True),
        "F03":(45000,45000,True),
        "T001":(5000,12000,False),
        "T002":(51000,60000,False),
    },SOURCE,**kw)


def _regex(grammar,root="root"):
    # Read emitted literals via independent JSON decoder and translate the
    # actual grammar text of the limited acyclic subset into a regex.
    # Unrecognized syntax, duplicate rules and recursion fail the test.
    rules={}
    for line in grammar.splitlines():
        key,text=line.split(" ::= ",1)
        assert key not in rules and re.fullmatch("[a-z][a-z0-9-]*",key)
        rules[key]=text
    memo={};active=set()
    def rule(key):
        if key in memo:return memo[key]
        assert key in rules and key not in active
        active.add(key); text=rules[key]; pos=0
        def skip():
            nonlocal pos
            while pos<len(text) and text[pos].isspace():pos+=1
        def seq():
            nonlocal pos
            items=[]
            while True:
                skip()
                if pos==len(text) or text[pos] in "|)":break
                ch=text[pos]
                if ch=='"':
                    literal,end=json.JSONDecoder().raw_decode(text,pos);pos=end; atom=re.escape(literal)
                elif ch=="[":
                    a=pos;pos+=1
                    while pos<len(text) and text[pos]!="]":
                        pos+=2 if text[pos]=="\\" else 1
                    assert pos<len(text);pos+=1;atom=text[a:pos]
                elif ch=="(":
                    pos+=1;atom=alt();skip();assert text[pos]==")";pos+=1
                else:
                    match=re.match("[a-z][a-z0-9-]*",text[pos:]);assert match,(key,text[pos:])
                    pos+=len(match[0]);atom=rule(match[0])
                skip()
                if pos<len(text) and text[pos] in "*+?":
                    atom="(?:"+atom+")"+text[pos];pos+=1
                elif pos<len(text) and text[pos]=="{":
                    repetition=re.match(r"\{\d+(?:,\d*)?\}",text[pos:]);assert repetition
                    atom="(?:"+atom+")"+repetition[0];pos+=len(repetition[0])
                items.append(atom)
            return "".join(items)
        def alt():
            nonlocal pos
            pieces=[seq()];skip()
            while pos<len(text) and text[pos]=="|":
                pos+=1;pieces.append(seq());skip()
            return "(?:"+"|".join(pieces)+")"
        expression=alt();skip();assert pos==len(text),(key,text[pos:])
        active.remove(key);memo[key]=expression;return expression
    return re.compile(rule(root))


def row(pair,setup=None,payoff=None,decision="complete"):
    return {"boundary_pair":pair,"anchor_id":"","setup_refs":setup or ["F01"],
            "payoff_refs":payoff or ["F02"],"story":"Observed report, not proof.", "decision":decision}


def test_factorized_grammar_matches_full_exact_relation():
    v=vocab()
    g=direct_pair_grammar(v)
    assert g==direct_pair_grammar(v) and len(g.encode())<96*1024
    rx=_regex(g,"pair-value")
    hits=0
    for s in v.starts:
        for e in v.ends:
            expected=6000<=e.ms-s.ms<=45000
            accepted=bool(rx.fullmatch(json.dumps(s.id+":"+e.id)))
            assert accepted==expected,(s,e)
            hits+=accepted
    assert hits==v.pair_count
    assert rx.fullmatch('"NONE"')
    for invalid in ('"E_F02:S_F01"','"S_BOGUS:E_F02"','"S_SCOPE:E_SCOPE"','"S_SCOPE:E_F03"'):
        assert not rx.fullmatch(invalid)


def test_full_grammar_exact_fields_max_counts_and_json_escape():
    v=vocab();rx=_regex(direct_pair_grammar(v))
    encode=lambda x:json.dumps(x,ensure_ascii=False,separators=(",",":"))
    valid=row("S_F01:E_F02")
    valid["story"]='Visible "quote", newline\n and unicode é'
    assert rx.fullmatch('{"proposals":[]}')
    assert rx.fullmatch(encode({"proposals":[valid]}))
    assert rx.fullmatch(encode({"proposals":[valid,valid]}))
    assert not rx.fullmatch(encode({"proposals":[valid]*3}))
    bad={**valid,"setup_refs":[]}
    assert not rx.fullmatch(encode({"proposals":[bad]}))
    bad={**valid,"payoff_refs":["F01"]*9}
    assert not rx.fullmatch(encode({"proposals":[bad]}))
    bad={**valid,"extra":1}
    assert not rx.fullmatch(encode({"proposals":[bad]}))
    bad={**valid,"decision":"unknown"}
    assert not rx.fullmatch(encode({"proposals":[bad]}))
    assert rx.fullmatch(encode({"proposals":[row("NONE",decision="conditional")]}))


def test_exact_fractional_point_boundaries_and_compiler():
    v=vocab()
    assert next(b.ms for b in v.starts if b.id=="S_F01")==0
    assert next(b.ms for b in v.ends if b.id=="E_F01")==1
    assert next(b.ms for b in v.ends if b.id=="E_F02")==20001
    compiled,audit=compile_boundary_proposals({"proposals":[row("S_F01:E_F02")]},v)
    assert compiled["proposals"][0]["start_ms"]==0
    assert compiled["proposals"][0]["end_ms"]==20001
    assert "boundary_pair" not in compiled["proposals"][0]
    assert audit[0]["status"]=="geometry_only"
    assert audit[0]["vocabulary_sha256"]==v.sha256


def test_numeric_conversion_cannot_repair_outside_mandatory_evidence():
    v=vocab()
    for bad,issue in [(row("S_F01:E_F02",payoff=["T002"]),"missing_or_outside_support"),
                      (row("S_F01:E_F02",payoff=["made_up"]),"missing_or_outside_support"),
                      (row("S_SCOPE:E_SCOPE"),"duration_or_scope"),
                      (row("E_F01:S_F02"),"invalid_role_or_edge_id"),
                      (row("NONE"),"none_marked_complete"),
                      ({**row("S_F01:E_F02"),"anchor_id":"F01"},"unexpected_mandatory_anchor")]:
        result,audit=compile_boundary_proposals({"proposals":[bad]},v)
        assert result=={"proposals":[]} and issue in audit[0]["issues"]
        assert audit[0]["proposal"]==bad
    result,audit=compile_boundary_proposals({"proposals":[row("NONE",decision="reject")]},v)
    assert result=={"proposals":[]} and audit[0]["status"]=="explicit_none"


def test_sparse_scope_with_no_legal_pairs_allows_empty_and_none():
    v=vocab({},scope_ms=(0,5000))
    assert v.pair_count==0
    rx=_regex(direct_pair_grammar(v))
    assert rx.fullmatch('{"proposals":[]}')
    assert rx.fullmatch(json.dumps({"proposals":[row("NONE",decision="reject")]},separators=(",",":")))
    assert not rx.fullmatch(json.dumps({"proposals":[row("S_SCOPE:E_SCOPE")]},separators=(",",":")))


def test_identity_and_legend_are_bound_and_compact():
    v=vocab()
    inverse=build_boundary_vocabulary({r.id:(r.start,r.end,r.point) for r in reversed(v.refs)},SOURCE)
    assert v.sha256==inverse.sha256 and v.as_dict()==inverse.as_dict()
    other=build_boundary_vocabulary({r.id:(r.start,r.end,r.point) for r in v.refs},"sha256:"+"b"*64)
    assert v.sha256!=other.sha256
    assert "S_SCOPE=0" in boundary_legend(v)
    assert "E_SCOPE=150000" in boundary_legend(v)
    assert "S_<observed ID>:E_<observed ID>" in boundary_legend(v)
    assert len(boundary_legend(v))<1000


def test_duplicate_json_keys_and_nonfinite_reject():
    for raw in ['{"proposals":[],"proposals":[]}', '{"proposals":NaN}', '{"proposals":[]}{}']:
        with pytest.raises(ValueError):parse_boundary_response(raw)
    assert parse_boundary_response('{"proposals":[]}')=={"proposals":[]}


@pytest.mark.parametrize("refs", [
    {"F01":(0.1,0.1,True)},{"F01":(0,1,True)},{"F01":(0,0,False)},
    {"F01":(-1,-1,True)},{"F01":(150000,150000,True)},
    {"BAD:INJECT":(0,0,True)},{"F01":(0,0,1)},
    {f"F{i}":(i,i,True) for i in range(257)},
])
def test_bad_evidence_records_reject_no_truncation(refs):
    with pytest.raises(ValueError):vocab(refs)

