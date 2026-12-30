"""Explicit, isolated Meta Ember pilot transport; not a Studio provider.

No credential or packet body in logs/ledger. Fixed host, no redirect/proxy,
no automatic retry, persistent conservative reservation before any POST.
"""
from __future__ import annotations

import hashlib
import http.client
import json
from pathlib import Path
import re
import ssl
import time

from ..artifacts import artifact_lock, write_json
from .provider_pilot import (RequestPlan, MAX_COMPLETION_TOKENS, MAX_REQUEST_BYTES,
                             MAX_RESPONSE_BYTES, MAX_TIMEOUT_SECONDS, _strict_json)

HOST = "api.meta.ai"
PATH = "/v1/chat/completions"
ENDPOINT = "https://" + HOST + PATH
MODEL = "muse-ember-1.1"
SPARK_MODEL = "muse-spark-1.3"
# Official Standard rates on 2026-12-29. Use uncached input rate and full
# published context maximum for the reservation; nanodollars avoid rounding.
CONTEXT_LIMIT = 1_048_576
INPUT_NUSD = 70
OUTPUT_NUSD = 350
RESERVE_NUSD = CONTEXT_LIMIT * INPUT_NUSD + MAX_COMPLETION_TOKENS * OUTPUT_NUSD
MODEL_RATES = {MODEL: (INPUT_NUSD, OUTPUT_NUSD), SPARK_MODEL: (1250, 4250)}
def _reserve_for(model,completion_cap=MAX_COMPLETION_TOKENS):
    input_rate,output_rate=MODEL_RATES[model]
    return CONTEXT_LIMIT*input_rate + completion_cap*output_rate
INITIAL_CAP_NUSD = 100_000_000  # $0.10
AUTHORIZED_MAX_NUSD = 2_000_000_000  # $2 total across the pilot ledger
MAX_LEDGER_CALLS = 32
_HEX = re.compile(r"[a-f0-9]{64}\Z")
_FIELDS = {"model","messages","stream","max_completion_tokens","store","reasoning_effort","response_format"}


class MetaPilotError(RuntimeError):
    """Only sanitized, fixed error code; never raw provider response detail."""
    def __init__(self, code, http_status=None):
        super().__init__(code)
        self.code = code
        self.http_status = http_status


def _load_key():
    # The fixed private gitignored assignment is read inside this process only.
    path = Path(__file__).resolve().parents[2] / ".env.meta-pilot"
    try:
        with path.open("rb") as f:
            raw = f.read(4097)
        if len(raw) > 4096:
            raise ValueError
        matches=[]
        for line in raw.decode("utf-8-sig").splitlines():
            line=line.strip()
            if line.startswith("META_API_KEY="):
                matches.append(line.partition("=")[2].strip())
        if len(matches) != 1:
            raise ValueError
        key=matches[0]
        if len(key)>=2 and key[0]==key[-1] and key[0] in ("'", '"'):
            key=key[1:-1]
        if not 8<=len(key)<=2048 or not key.isascii() or any(c.isspace() or not c.isprintable() for c in key):
            raise ValueError
        return key
    except (OSError,ValueError,UnicodeError):
        raise MetaPilotError("credential_unavailable") from None


def _validate(plan, allowlist, model=MODEL, completion_cap=MAX_COMPLETION_TOKENS):
    if not isinstance(plan,RequestPlan) or plan.model != model or plan.endpoint != ENDPOINT:
        raise MetaPilotError("unapproved_endpoint_or_model")
    if (type(plan.packet_sha256) is not str or not _HEX.fullmatch(plan.packet_sha256)
            or type(plan.request_sha256) is not str or not _HEX.fullmatch(plan.request_sha256)
            or type(plan.body) is not bytes or not 0<len(plan.body)<=MAX_REQUEST_BYTES
            or plan.request_sha256 not in allowlist or hashlib.sha256(plan.body).hexdigest()!=plan.request_sha256
            or type(plan.timeout_seconds) not in (int,float) or not 0<plan.timeout_seconds<=MAX_TIMEOUT_SECONDS):
        raise MetaPilotError("unapproved_or_out_of_bounds_packet")
    try:
        body=json.loads(plan.body)
        if (type(body) is not dict or set(body)!=_FIELDS or body["model"]!=model
                or body["stream"] is not False or body["store"] is not False
                or type(body["max_completion_tokens"]) is not int or not 1<=body["max_completion_tokens"]<=completion_cap
                or (completion_cap!=MAX_COMPLETION_TOKENS and body["max_completion_tokens"]!=completion_cap)
                or body["reasoning_effort"]!="low" or body["response_format"]["type"]!="json_schema"
                or body["response_format"]["json_schema"]["strict"] is not True):
            raise ValueError
        # Nothing fetchable from a user URL/other file or executable tools.
        if len(body["messages"])!=2 or [m["role"] for m in body["messages"]]!=["system","user"]:
            raise ValueError
        for part in body["messages"][1]["content"]:
            if part["type"]=="text" and set(part)=={"type","text"} and type(part["text"]) is str:
                continue
            if (part["type"]=="image_url" and set(part)=={"type","image_url"}
                    and set(part["image_url"])=={"url"} and part["image_url"]["url"].startswith(("data:image/png;base64,","data:image/jpeg;base64,"))):
                continue
            raise ValueError
    except (TypeError,ValueError,KeyError,AttributeError,IndexError):
        raise MetaPilotError("unapproved_request_shape") from None


def _usage(raw,model=MODEL,completion_cap=MAX_COMPLETION_TOKENS):
    try:
        result=_strict_json(raw)
        if result.get("model") != model:
            raise ValueError
        usage=result["usage"]
        tokens={k:usage[k] for k in ("prompt_tokens","completion_tokens","total_tokens")}
        if any(type(t) is not int or t<0 for t in tokens.values()):
            raise ValueError
        if (tokens["prompt_tokens"]>CONTEXT_LIMIT or tokens["completion_tokens"]>completion_cap
                or tokens["total_tokens"]!=tokens["prompt_tokens"]+tokens["completion_tokens"]):
            raise ValueError
        return tokens
    except (TypeError,KeyError,ValueError,AttributeError):
        raise MetaPilotError("usage_or_model_uncertain") from None


def _state(path):
    if not path.exists():
        return {"version":1,"attempts":[]}
    try:
        with path.open("rb") as f:
            raw=f.read(65537)
        if len(raw)>65536: raise ValueError
        state=_strict_json(raw)
        if state["version"]!=1 or not isinstance(state["attempts"],list) or len(state["attempts"])>MAX_LEDGER_CALLS:
            raise ValueError
        seen=set()
        for row in state["attempts"]:
            h=row["request_sha256"]
            model=row.get("model",MODEL)  # Historical Ember ledger rows predate explicit model tag.
            if model not in MODEL_RATES: raise ValueError
            cap=row.get("completion_cap",MAX_COMPLETION_TOKENS)
            if type(cap) is not int or cap not in (MAX_COMPLETION_TOKENS,1024) or cap==1024 and model!=MODEL:raise ValueError
            reserve=_reserve_for(model,cap)
            input_rate,output_rate=MODEL_RATES[model]
            if (not isinstance(h,str) or not _HEX.fullmatch(h) or h in seen
                    or type(row["charge_nusd"]) is not int or not 0<=row["charge_nusd"]<=reserve
                    or row["status"] not in {"pending","unknown","complete"}):
                raise ValueError
            if row["status"]!="complete" and row["charge_nusd"]!=reserve:
                raise ValueError
            if row["status"]=="complete":
                usage=row["usage"]
                if (type(usage["prompt_tokens"]) is not int or type(usage["completion_tokens"]) is not int
                    or not 0<=usage["prompt_tokens"]<=CONTEXT_LIMIT or not 0<=usage["completion_tokens"]<=cap
                    or row["charge_nusd"]!=usage["prompt_tokens"]*input_rate+usage["completion_tokens"]*output_rate):
                    raise ValueError
            seen.add(h)
        return state
    except (OSError,ValueError,KeyError,TypeError):
        raise MetaPilotError("ledger_invalid") from None


def _remaining(deadline,sock=None):
    left=deadline-time.monotonic()
    if left<=0: raise MetaPilotError("timeout_uncertain")
    if sock is not None and sock.fileno()>=0: sock.settimeout(left)
    return left


def _network(plan,key):
    """Direct verified TLS only. No redirects/retries, bounded streaming reads."""
    deadline=time.monotonic()+plan.timeout_seconds
    conn=None
    response=None
    try:
        context=ssl.create_default_context()
        conn=http.client.HTTPSConnection(HOST,443,context=context,timeout=_remaining(deadline))
        conn.set_debuglevel(0)
        conn.connect()
        sock=conn.sock
        _remaining(deadline,sock)
        conn.request("POST",PATH,body=plan.body,headers={"Authorization":"Bearer "+key,
                     "Content-Type":"application/json","Accept":"application/json","Accept-Encoding":"identity"})
        _remaining(deadline,sock)
        response=conn.getresponse()
        if response.status != 200:
            # Includes redirects; explicitly never follow or parse error bodies.
            raise MetaPilotError("http_status", int(response.status))
        if response.getheader("Content-Encoding","identity").lower()!="identity":
            raise MetaPilotError("unsupported_response_encoding",200)
        if not response.getheader("Content-Type","").lower().startswith("application/json"):
            raise MetaPilotError("invalid_response_type",200)
        length=response.getheader("Content-Length")
        if length is not None:
            if not length.isdecimal() or int(length)>MAX_RESPONSE_BYTES:
                raise MetaPilotError("response_too_large",200)
        chunks=[]; n=0
        while True:
            _remaining(deadline,sock)
            part=response.read1(min(8192,MAX_RESPONSE_BYTES+1-n))
            if not part: break
            n+=len(part)
            if n>MAX_RESPONSE_BYTES: raise MetaPilotError("response_too_large",200)
            chunks.append(part)
        _remaining(deadline,sock)
        if n==0 or (length is not None and n!=int(length)):
            raise MetaPilotError("incomplete_response",200)
        return b"".join(chunks)
    except MetaPilotError:
        raise
    except TimeoutError:
        raise MetaPilotError("timeout_uncertain") from None
    except Exception:
        # HTTP/socket/TLS errors may include header details: never expose them.
        raise MetaPilotError("network_uncertain") from None
    finally:
        try:
            if response is not None: response.close()
            if conn is not None: conn.close()
        except Exception:
            pass


class MetaPilotTransport:
    """Allowlisted requests plus persistent aggregate reservation ledger.

    Only use callers explicitly authorized for these exact evidence packets.
    Hard local ceiling uses published rates and max context; it is not invoice
    verification. Unknown/failed response halts the ledger without retry.
    """
    def __init__(self, approved_request_hashes, ledger: Path, *, cap_nusd=INITIAL_CAP_NUSD, model=MODEL, completion_cap=MAX_COMPLETION_TOKENS):
        if model not in MODEL_RATES:raise MetaPilotError("unapproved_endpoint_or_model")
        if type(completion_cap) is not int or completion_cap not in (MAX_COMPLETION_TOKENS,1024) or completion_cap==1024 and model!=MODEL:
            raise MetaPilotError("unapproved_completion_cap")
        allowlist=frozenset(approved_request_hashes)
        if not allowlist or any(not isinstance(h,str) or not _HEX.fullmatch(h) for h in allowlist):
            raise MetaPilotError("invalid_approved_hashes")
        if type(cap_nusd) is not int or not 0<cap_nusd<=AUTHORIZED_MAX_NUSD:
            raise MetaPilotError("invalid_budget")
        self._allowlist=allowlist
        self.ledger=Path(ledger)
        self.cap_nusd=cap_nusd
        self.model=model
        self.completion_cap=completion_cap
        self.reserve_nusd=_reserve_for(model,completion_cap)

    def __call__(self,plan):
        _validate(plan,self._allowlist,self.model,self.completion_cap)
        key=_load_key()  # no shell, no environment/argv export, no logging
        try:
            with artifact_lock(self.ledger.with_suffix(".lock"),timeout=1):
                state=_state(self.ledger)
                attempts=state["attempts"]
                if any(r["status"]!="complete" for r in attempts):
                    raise MetaPilotError("prior_charge_uncertain")
                if any(r["request_sha256"]==plan.request_sha256 for r in attempts):
                    raise MetaPilotError("duplicate_request_blocked")
                if len(attempts)>=MAX_LEDGER_CALLS or sum(r["charge_nusd"] for r in attempts)+self.reserve_nusd>self.cap_nusd:
                    raise MetaPilotError("budget_exhausted")
                row={"request_sha256":plan.request_sha256,"packet_sha256":plan.packet_sha256,
                     "model":self.model,"completion_cap":self.completion_cap,"status":"pending","charge_nusd":self.reserve_nusd}
                attempts.append(row)
                write_json(self.ledger,state)  # reserve before sending; interrupted process stays pending
                started=time.monotonic()
                try:
                    raw=_network(plan,key)
                    usage=_usage(raw,self.model,self.completion_cap)
                except MetaPilotError as exc:
                    row.update(status="unknown",error_code=exc.code,http_status=exc.http_status,
                               elapsed_ms=round((time.monotonic()-started)*1000,3))
                    write_json(self.ledger,state)
                    raise MetaPilotError(exc.code,exc.http_status) from None
                except Exception:
                    row.update(status="unknown",error_code="request_uncertain",
                               elapsed_ms=round((time.monotonic()-started)*1000,3))
                    write_json(self.ledger,state)
                    raise MetaPilotError("request_uncertain") from None
                input_rate,output_rate=MODEL_RATES[self.model]
                row.update(status="complete",usage=usage,http_status=200,
                           charge_nusd=usage["prompt_tokens"]*input_rate+usage["completion_tokens"]*output_rate,
                           elapsed_ms=round((time.monotonic()-started)*1000,3))
                write_json(self.ledger,state)
                return raw
        except MetaPilotError:
            raise
        except Exception:
            raise MetaPilotError("ledger_or_transport_uncertain") from None

    def summary(self):
        state=_state(self.ledger)
        return {"attempts":state["attempts"],"charged_or_reserved_nusd":sum(r["charge_nusd"] for r in state["attempts"]),
                "cap_nusd":self.cap_nusd,"per_call_reserve_nusd":self.reserve_nusd}
