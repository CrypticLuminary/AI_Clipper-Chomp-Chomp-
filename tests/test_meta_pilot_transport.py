import json
from dataclasses import replace
from hashlib import sha256

import pytest

from chomp.director import meta_pilot_transport as m
from chomp.director.provider_pilot import Observation, plan_review


def plans():
    return tuple(plan_review(m.MODEL,(Observation("T1",0,10,f"Synthetic example {i}"),),
                             start_ms=0,end_ms=10,anchor_id="T1") for i in range(4))


def response():
    return json.dumps({"model":m.MODEL,"usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150},
                       "choices":[{"finish_reason":"stop","message":{"content":'{}'}}]}).encode()


@pytest.fixture(autouse=True)
def mocked_key(monkeypatch):
    monkeypatch.setattr(m,"_load_key",lambda:"dummy-secret-never-log")


def transport(tmp_path,ps,cap=m.INITIAL_CAP_NUSD):
    return m.MetaPilotTransport([p.request_sha256 for p in ps],tmp_path/"ledger.json",cap_nusd=cap)


def test_cost_reservation_released_only_after_valid_usage(tmp_path,monkeypatch):
    p=plans(); t=transport(tmp_path,p)
    calls=[]
    def fake(plan,key):
        ledger=json.loads(t.ledger.read_text(encoding="utf8"))
        assert ledger["attempts"][-1]["status"]=="pending"
        assert ledger["attempts"][-1]["charge_nusd"]==m.RESERVE_NUSD
        assert key=="dummy-secret-never-log"
        calls.append(plan.request_sha256)
        return response()
    monkeypatch.setattr(m,"_network",fake)
    for request in p: assert t(request)==response()
    assert len(calls)==4
    s=t.summary(); assert s["charged_or_reserved_nusd"]==4*(100*m.INPUT_NUSD+50*m.OUTPUT_NUSD)
    assert "dummy-secret" not in t.ledger.read_text(encoding="utf8")
    with pytest.raises(m.MetaPilotError,match="duplicate_request_blocked"): t(p[0])
    assert len(calls)==4


def test_invalid_packet_and_low_cap_never_send(tmp_path,monkeypatch):
    p=plans(); t=transport(tmp_path,p[:1],m.RESERVE_NUSD-1)
    monkeypatch.setattr(m,"_network",lambda *a:pytest.fail("Unexpected external call"))
    for plan in (p[1],replace(p[0],endpoint="https://evil.invalid"),replace(p[0],body=b"{}"),replace(p[0],packet_sha256="dummy-secret-never-log")):
        with pytest.raises(m.MetaPilotError):t(plan)
    with pytest.raises(m.MetaPilotError,match="budget_exhausted"):t(p[0])
    assert t.summary()["attempts"]==[]
    with pytest.raises(m.MetaPilotError,match="invalid_budget"):transport(tmp_path,p,m.AUTHORIZED_MAX_NUSD+1)


@pytest.mark.parametrize("failure",["network","usage","duplicate_usage"])
def test_uncertain_attempt_reserves_and_halts_across_processes(tmp_path,monkeypatch,failure):
    p=plans(); t=transport(tmp_path,p)
    def fake(*_):
        if failure=="network":raise m.MetaPilotError("timeout_uncertain")
        if failure=="usage":return b'{}'
        return b'{"model":"muse-ember-1.1","usage":{"prompt_tokens":1,"prompt_tokens":0,"completion_tokens":1,"total_tokens":1}}'
    monkeypatch.setattr(m,"_network",fake)
    with pytest.raises(m.MetaPilotError):t(p[0])
    s=t.summary(); assert s["charged_or_reserved_nusd"]==m.RESERVE_NUSD and s["attempts"][0]["status"]=="unknown"
    restarted=transport(tmp_path,p,m.AUTHORIZED_MAX_NUSD)
    monkeypatch.setattr(m,"_network",lambda *a:pytest.fail("No retry after uncertainty"))
    with pytest.raises(m.MetaPilotError,match="prior_charge_uncertain"):restarted(p[1])


def test_interrupted_pending_ledger_halts_without_send(tmp_path,monkeypatch):
    p=plans();t=transport(tmp_path,p)
    t.ledger.write_text(json.dumps({"version":1,"attempts":[{"request_sha256":p[0].request_sha256,"status":"pending","charge_nusd":m.RESERVE_NUSD}]}),encoding="utf8")
    monkeypatch.setattr(m,"_network",lambda *a:pytest.fail("No replay permitted"))
    with pytest.raises(m.MetaPilotError,match="prior_charge_uncertain"):t(p[1])


class FakeSocket:
    def fileno(self): return 1
    def settimeout(self,timeout): assert 0<timeout<=30


class FakeResponse:
    def __init__(self,body,status=200,headers=None):
        self.body=body;self.status=status;self.headers=headers or {"Content-Type":"application/json","Content-Length":str(len(body))}
    def getheader(self,key,fallback=None):return self.headers.get(key,fallback)
    def read1(self,n):
        value,self.body=self.body[:n],self.body[n:]
        return value
    def close(self):pass


def fake_connection(monkeypatch,reply,seen):
    class Conn:
        def __init__(self,host,port,context,timeout):
            assert host=="api.meta.ai" and port==443
            assert context.check_hostname and context.verify_mode==m.ssl.CERT_REQUIRED
            self.sock=FakeSocket()
        def set_debuglevel(self,n):assert n==0
        def connect(self):pass
        def request(self,method,path,body,headers):
            assert (method,path)==("POST","/v1/chat/completions")
            assert headers["Authorization"]=="Bearer dummy-secret-never-log"
            assert headers["Accept-Encoding"]=="identity"
            assert b"dummy-secret" not in body
            seen.append(path)
        def getresponse(self):return reply
        def close(self):pass
    monkeypatch.setattr(m.http.client,"HTTPSConnection",Conn)


def test_fixed_tls_endpoint_auth_header_only(monkeypatch):
    seen=[]; fake_connection(monkeypatch,FakeResponse(response()),seen)
    assert m._network(plans()[0],"dummy-secret-never-log")==response()
    assert seen==["/v1/chat/completions"]


@pytest.mark.parametrize("reply,code",[
    (FakeResponse(b"dummy-secret-never-log",302,{"Location":"https://evil.invalid"}),"http_status"),
    (FakeResponse(b"",401),"http_status"),
    (FakeResponse(b"{}",200,{"Content-Type":"application/json","Content-Length":"999999"}),"response_too_large"),
    (FakeResponse(b"x"*(m.MAX_RESPONSE_BYTES+1),200,{"Content-Type":"application/json"}),"response_too_large"),
    (FakeResponse(b"{}",200,{"Content-Type":"application/json","Content-Encoding":"gzip"}),"unsupported_response_encoding"),
    (FakeResponse(b"{}",200,{"Content-Type":"text/html"}),"invalid_response_type"),
])
def test_sanitized_transport_errors_never_follow_redirect_or_retry(monkeypatch,reply,code):
    seen=[];fake_connection(monkeypatch,reply,seen)
    with pytest.raises(m.MetaPilotError,match=code) as failure:
        m._network(plans()[0],"dummy-secret-never-log")
    assert "dummy-secret" not in str(failure.value) and seen==["/v1/chat/completions"]


def test_resume_only_known_billed_length_prefix():
    from copy import deepcopy
    from types import SimpleNamespace
    from tools.run_meta_pilot import _known_length, _resume_prefix
    p=plans(); cases=[SimpleNamespace(case_id=f"case-{i}") for i in range(len(p))]
    row={"case_id":cases[0].case_id,"request_sha256":p[0].request_sha256,"packet_sha256":p[0].packet_sha256,
         "status":"incomplete_response","finish_reason":"length"}
    results={"status":"halted","cases":[row]}
    accounting={"attempts":[{"request_sha256":p[0].request_sha256,"status":"complete","http_status":200,
                              "usage":{"prompt_tokens":100,"completion_tokens":512,"total_tokens":612}}]}
    assert _known_length(row,accounting)
    assert _resume_prefix(results,cases,p,accounting)==1
    for bad_status in ("pending","unknown"):
        bad=deepcopy(accounting);bad["attempts"][0]["status"]=bad_status
        assert not _known_length(row,bad)
        with pytest.raises(ValueError,match="charge uncertain"):_resume_prefix(results,cases,p,bad)
    changed=deepcopy(results);changed["cases"][0]["request_sha256"]="0"*64
    with pytest.raises(ValueError,match="digest mismatch"):_resume_prefix(changed,cases,p,accounting)
    invalid=deepcopy(results);invalid["cases"][0]["status"]="invalid_response"
    with pytest.raises(ValueError):_resume_prefix(invalid,cases,p,accounting)

def test_spark_explicit_model_reserve_and_shared_legacy_ledger(tmp_path,monkeypatch):
    ember=plans()[0]
    spark=plan_review(m.SPARK_MODEL,(Observation("T1",0,10,"Synthetic example 0"),),
                      start_ms=0,end_ms=10,anchor_id="T1")
    assert spark.packet_sha256==ember.packet_sha256 and spark.request_sha256!=ember.request_sha256
    # Emulate the historical Ember row, which had no explicit model field.
    ledger=tmp_path/"ledger.json"
    ledger.write_text(json.dumps({"version":1,"attempts":[{"request_sha256":ember.request_sha256,
        "status":"complete","charge_nusd":100*m.INPUT_NUSD+50*m.OUTPUT_NUSD,
        "usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150}}]}),encoding="utf8")
    default=m.MetaPilotTransport([spark.request_sha256],ledger,cap_nusd=m.AUTHORIZED_MAX_NUSD)
    with pytest.raises(m.MetaPilotError,match="unapproved_endpoint_or_model"):default(spark)
    low=m.MetaPilotTransport([spark.request_sha256],ledger,cap_nusd=m.INITIAL_CAP_NUSD,model=m.SPARK_MODEL)
    monkeypatch.setattr(m,"_network",lambda *a:pytest.fail("Spark reserve exceeds low cap"))
    with pytest.raises(m.MetaPilotError,match="budget_exhausted"):low(spark)
    live=m.MetaPilotTransport([spark.request_sha256],ledger,cap_nusd=m.AUTHORIZED_MAX_NUSD,model=m.SPARK_MODEL)
    assert live.reserve_nusd==1_312_896_000
    def network(plan,key):
        state=json.loads(ledger.read_text(encoding="utf8"))
        pending=state["attempts"][-1]
        assert pending["model"]==m.SPARK_MODEL and pending["charge_nusd"]==1_312_896_000
        assert sum(r["charge_nusd"] for r in state["attempts"])<=m.AUTHORIZED_MAX_NUSD
        body=json.loads(response());body["model"]=m.SPARK_MODEL
        return json.dumps(body).encode()
    monkeypatch.setattr(m,"_network",network)
    live(spark)
    summary=live.summary()
    assert summary["charged_or_reserved_nusd"]==100*m.INPUT_NUSD+50*m.OUTPUT_NUSD+100*1250+50*4250
    assert summary["attempts"][-1]["status"]=="complete"


def test_explicit_cap1024_keeps_default_512_and_id_gate(tmp_path,monkeypatch):
    from tools.run_meta_cap_diagnostic import extend_cap,check_reply
    old=plans()[0];plan=extend_cap(old)
    assert old.packet_sha256==plan.packet_sha256 and old.request_sha256!=plan.request_sha256
    a,b=json.loads(old.body),json.loads(plan.body)
    assert b=={**a,"max_completion_tokens":1024}
    ledger=tmp_path/"ledger.json"
    default=m.MetaPilotTransport([plan.request_sha256],ledger)
    with pytest.raises(m.MetaPilotError,match="unapproved_request_shape"):default(plan)
    with pytest.raises(m.MetaPilotError,match="unapproved_completion_cap"):
        m.MetaPilotTransport([plan.request_sha256],ledger,model=m.SPARK_MODEL,completion_cap=1024)
    explicit=m.MetaPilotTransport([plan.request_sha256],ledger,completion_cap=1024)
    assert explicit.reserve_nusd==73_758_720
    d=dict(verdict="abstain",setup="",turn="",payoff="",end="",reason="Insufficient evidence")
    raw=json.dumps({"model":m.MODEL,"usage":{"prompt_tokens":100,"completion_tokens":700,"total_tokens":800},
                    "choices":[{"finish_reason":"stop","message":{"content":json.dumps(d)}}]}).encode()
    monkeypatch.setattr(m,"_network",lambda *a:raw)
    assert explicit(plan)==raw
    assert explicit.summary()["charged_or_reserved_nusd"]==100*m.INPUT_NUSD+700*m.OUTPUT_NUSD
    obs=(Observation("T1",0,10,"Synthetic example 0"),)
    assert check_reply(raw,obs,"T1")[1]==d
    with pytest.raises(m.MetaPilotError,match="usage_or_model_uncertain"):m._usage(raw)
    bad=json.loads(raw);bad["choices"][0]["message"]["content"]=json.dumps({**d,"turn":"F99"})
    with pytest.raises(ValueError):check_reply(json.dumps(bad).encode(),obs,"T1")
