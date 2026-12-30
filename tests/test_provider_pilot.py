import base64
import json

import pytest

from chomp.director import provider_pilot as p

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aB1sAAAAASUVORK5CYII=")
OBS = (p.Observation("T1",0,1000,"What is inside the box?"),
       p.Observation("F1",1000,1100,image=PNG),
       p.Observation("T2",1100,2000,"A red ball!"),
       p.Observation("T3",2000,3000,"Mystery solved."))
ARGS = dict(start_ms=0,end_ms=3000,anchor_id="F1")
DECISION = dict(verdict="complete",setup="T1",turn="F1",payoff="T2",end="T3",reason="Question, reveal, answer, closure.")
ABSTAIN = dict(verdict="abstain",setup="",turn="",payoff="",end="",reason="Insufficient evidence.")


def response(decision=DECISION, *, model="muse-ember-1.1", finish="stop", usage=None, **message_extra):
    return json.dumps({"model":model,"choices":[{"finish_reason":finish,"message":{
        "content":json.dumps(decision), **message_extra}}],
        "usage":usage if usage is not None else {"prompt_tokens":20,"completion_tokens":40,"total_tokens":60}}).encode()


def review(raw, observations=OBS, **kwargs):
    session = p.PilotSession("muse-ember-1.1", transport=lambda plan:raw, allow_external=True)
    return session.review(observations, **ARGS, authorized_fixture=True, **kwargs)


def test_documents_provider_request_shape_and_identical_evidence():
    meta = p.plan_review("muse-ember-1.1", OBS, **ARGS)
    spark = p.plan_review("muse-spark-1.3", OBS, **ARGS)
    deep = p.plan_review("deepseek-flash", OBS, **ARGS)
    assert meta.packet_sha256 == spark.packet_sha256 == deep.packet_sha256
    assert len({meta.request_sha256,spark.request_sha256,deep.request_sha256}) == 3
    m, d = json.loads(meta.body),json.loads(deep.body)
    assert meta.endpoint == spark.endpoint == "https://api.meta.ai/v1/chat/completions"
    assert deep.endpoint == "https://api.deepseek.com/chat/completions"
    assert m["messages"] == d["messages"]
    assert m["response_format"]["json_schema"]["strict"] is True
    assert m["max_completion_tokens"] == p.MAX_COMPLETION_TOKENS and m["store"] is False
    assert d["response_format"] == {"type":"json_object"}
    assert d["max_tokens"] == p.MAX_COMPLETION_TOKENS and d["thinking"] == {"type":"disabled"}
    assert "tools" not in m and "tools" not in d
    for payload in (m,d):
        images = [part for part in payload["messages"][1]["content"] if part["type"] == "image_url"]
        assert len(images) == 1 and images[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "What is inside" not in repr(meta) and "What is inside" not in repr(OBS)


@pytest.mark.parametrize("model", ["deepseek-9b", "unknown", "https://example.org", None])
def test_no_model_or_endpoint_override(model):
    with pytest.raises(ValueError):
        p.plan_review(model, OBS, **ARGS)


@pytest.mark.parametrize("observations, args", [
    ((), ARGS),
    ((OBS[0], OBS[0]), ARGS),
    ((OBS[0], p.Observation("T4",100,1000,"x" * (p.MAX_TEXT_BYTES+1))), ARGS),
    ((OBS[0],p.Observation("F1",1000,1100,image=b"https://example.org")), ARGS),
    ((OBS[0],p.Observation("F1",1000,1100,image=PNG+b"x"*p.MAX_FRAME_BYTES)), ARGS),
    ((OBS[1], OBS[0]), ARGS),
    (OBS, {**ARGS,"anchor_id":"F9"}),
    (OBS, {**ARGS,"end_ms":45001}),
    (OBS, {**ARGS,"timeout_seconds":31}),
    (OBS, {**ARGS,"timeout_seconds":float("nan")}),
    (tuple(p.Observation(f"F{i}",i,i+1,image=PNG) for i in range(5)),{**ARGS,"anchor_id":"F0"}),
])
def test_bounds_rejected_without_transport(observations,args):
    called=[]
    session=p.PilotSession("muse-ember-1.1",transport=lambda plan:called.append(plan),allow_external=True)
    with pytest.raises(ValueError):
        session.review(observations, authorized_fixture=True, **args)
    assert not called and session.calls == 0


def test_double_opt_in_and_budget_no_automatic_fallback_or_retry():
    calls=[]
    def transport(plan):
        calls.append(plan.model)
        raise RuntimeError("DO NOT expose example secret")
    disabled=p.PilotSession("muse-ember-1.1",transport=transport)
    with pytest.raises(PermissionError):
        disabled.review(OBS,**ARGS,authorized_fixture=True)
    session=p.PilotSession("muse-ember-1.1",transport=transport,allow_external=True)
    with pytest.raises(PermissionError):
        session.review(OBS,**ARGS)
    assert calls == []
    result=session.review(OBS,**ARGS,authorized_fixture=True)
    assert result.status == "provider_error" and "secret" not in repr(result)
    with pytest.raises(RuntimeError):
        session.review(OBS,**ARGS,authorized_fixture=True)
    assert calls == ["muse-ember-1.1"] and session.calls == 1


def test_valid_result_is_grounded_and_abstain_allowed():
    result=review(response())
    assert result.status == "response_received" and result.decision == DECISION
    assert result.usage == {"prompt_tokens":20,"completion_tokens":40,"total_tokens":60}
    assert result.elapsed_ms >= 0 and len(result.request_sha256) == 64
    assert DECISION["reason"] not in repr(result)
    assert review(response(ABSTAIN)).decision == ABSTAIN


@pytest.mark.parametrize("raw,status", [
    (b"not JSON","invalid_response"),
    (b"x" * (p.MAX_RESPONSE_BYTES+1),"invalid_response"),
    (response(finish="length"),"incomplete_response"),
    (response(model="muse-spark-1.3"),"model_mismatch"),
    (response({**DECISION,"turn":"F999"}),"invalid_response"),
    (response({**DECISION,"turn":"T2"}),"invalid_response"),
    (response({**DECISION,"setup":"T3"}),"invalid_response"),
    (response({**DECISION,"end":3000}),"invalid_response"),
    (response({**DECISION,"extra":"unsupported"}),"invalid_response"),
    (response({**ABSTAIN,"end":"T3"}),"invalid_response"),
    (response({**DECISION,"reason":"x"*513}),"invalid_response"),
    (response(usage={"completion_tokens":p.MAX_COMPLETION_TOKENS+1}),"budget_exceeded"),
    (response(tool_calls=[{}]),"invalid_response"),
    (response(refusal="cannot"),"invalid_response"),
])
def test_rejects_incomplete_invalid_unsafe_or_overbudget_output(raw,status):
    result=review(raw)
    assert result.status == status and result.decision is None


def test_duplicate_json_field_and_blank_json_rejected():
    for content in ('{"verdict":"abstain","verdict":"complete"}', "   "):
        raw=json.dumps({"model":"muse-ember-1.1","choices":[{"finish_reason":"stop","message":{"content":content}}]}).encode()
        assert review(raw).status == "invalid_response"


def test_deepseek_mock_response_path_and_timeout():
    session=p.PilotSession("deepseek-flash",transport=lambda plan:response(model=plan.model),allow_external=True)
    assert session.review(OBS,**ARGS,authorized_fixture=True).decision==DECISION
    def timeout(_):
        raise TimeoutError("ignored detail")
    late=p.PilotSession("muse-ember-1.1",transport=timeout,allow_external=True)
    assert late.review(OBS,**ARGS,authorized_fixture=True).status == "timeout"


def test_late_response_cannot_be_accepted(monkeypatch):
    ticks=iter((0,31,31))
    monkeypatch.setattr(p,"monotonic",lambda:next(ticks))
    assert review(response()).status == "timeout"
