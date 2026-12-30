import json

import pytest

from chomp.director import provider_pilot as base
from chomp.director import provider_pilot_r04 as r04

OBS=(base.Observation("T1",0,1000,"Question"),
     base.Observation("T2",2000,3000,"Nomination clue"),
     base.Observation("T3",3250,3600,"Actual response"),
     base.Observation("T4",4000,4600,"Closure"),
     base.Observation("T5",7000,8000,"Unrelated trailing context"))
ARGS=dict(start_ms=0,end_ms=9000,anchor_id="T2")
DECISION=dict(verdict="complete",setup="T1",turn="T3",payoff="T4",end="T4",
              reason="T2 is the nomination and T3 resolves the same exchange; T4 closes it.")


def response(d=DECISION,finish="stop"):
    return json.dumps({"model":r04.MODEL,"choices":[{"finish_reason":finish,"message":{"content":json.dumps(d)}}],
                       "usage":{"prompt_tokens":20,"completion_tokens":30,"total_tokens":50}}).encode()


def review(raw):
    return r04.R04PilotSession(lambda p:raw,allow_external=True).review(OBS,**ARGS,authorized_fixture=True)


def test_variant_hashes_and_exact_evidence_unchanged():
    old=base.plan_review(r04.MODEL,OBS,**ARGS); new=r04.plan_review_r04(OBS,**ARGS)
    assert old.packet_sha256==new.packet_sha256 and old.request_sha256!=new.request_sha256
    a,b=json.loads(old.body),json.loads(new.body)
    assert a["messages"][1]["content"][:-1]==b["messages"][1]["content"][:-1]
    assert a["max_completion_tokens"]==b["max_completion_tokens"]==512
    assert b["response_format"]["json_schema"]["schema"]["properties"]["turn"]["enum"]==["T1","T2","T3",""]
    assert "T4" not in r04.nearby_ids(OBS,"T2",0,9000)  # exact half-open +2s boundary


def test_new_alternate_turn_allowed_but_default_unchanged():
    status=base.PilotSession(r04.MODEL,transport=lambda p:response(),allow_external=True).review(OBS,**ARGS,authorized_fixture=True).status
    assert status=="invalid_response"
    result=review(response())
    assert result.status=="response_received" and result.decision==DECISION
    assert result.decision["end"]=="T4"  # unrelated trailing T5 omitted


@pytest.mark.parametrize("d",[
    {**DECISION,"turn":"T4","reason":"T2 and T4 same event"},  # outside half-open radius
    {**DECISION,"setup":"T3"},  # anchor before cut
    {**DECISION,"turn":"T1","payoff":"T1","end":"T1","reason":"T2 and T1"},  # anchor after cut
    {**DECISION,"reason":"A complete exchange"},
    {**DECISION,"reason":"T20 and T3"},  # exact ID required
    {**DECISION,"reason":"T2 and T30"},
    {**DECISION,"turn":"T999"},
    {**DECISION,"end":"T1"},
    {**DECISION,"verdict":"incomplete"},
])
def test_variant_rejects_invalid_link_order_anchor_or_turn(d):
    assert review(response(d)).status=="invalid_response"


def test_abstain_and_truncation():
    d=dict(verdict="abstain",setup="",turn="",payoff="",end="",reason="Evidence weak")
    assert review(response(d)).decision==d
    assert review(response(finish="length")).status=="incomplete_response"


def test_opt_in_and_no_retry():
    calls=[]
    def failed(p):calls.append(p.request_sha256);raise RuntimeError("hidden credential")
    disabled=r04.R04PilotSession(failed)
    with pytest.raises(PermissionError):disabled.review(OBS,**ARGS,authorized_fixture=True)
    active=r04.R04PilotSession(failed,allow_external=True)
    with pytest.raises(PermissionError):active.review(OBS,**ARGS)
    result=active.review(OBS,**ARGS,authorized_fixture=True)
    assert result.status=="provider_error" and "credential" not in repr(result)
    with pytest.raises(RuntimeError):active.review(OBS,**ARGS,authorized_fixture=True)
    assert len(calls)==1
