"""R04 opt-in experimental bounded turn neighborhood; default pilot untouched."""
from __future__ import annotations

from hashlib import sha256
import json
import re
from time import monotonic

from .provider_pilot import (RequestPlan, PilotResult, plan_review, _parse, _strict_json,
                             MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES, MAX_TIMEOUT_SECONDS)

MODEL="muse-ember-1.1"
RADIUS_MS=2000
INSTRUCTION=(
    "\nR04 experimental anchored-neighborhood contract: the nomination anchor is immutable "
    "and its source start instant must be inside the cut from setup through end. The anchor "
    "is a nomination, not automatically the decisive turn. Choose a turn only from supplied "
    "IDs in the contract's fixed two-second anchor neighborhood, if it is the same observed "
    "event and a stronger decisive beat. If the chosen turn differs from the nomination anchor, "
    "name BOTH exact IDs in the short reason and explain how they belong to the same observed "
    "event; do not switch to another story. End after the observed payoff/closure, before "
    "unrelated trailing context; the supplied context boundary is not an obligation to include it. "
    "If decisive evidence or a standalone ending is missing, return incomplete/abstain with "
    "all four beat IDs empty. Do not fabricate a visual or verbal claim."
)


def nearby_ids(observations,anchor_id,start_ms,end_ms):
    anchor=next(o for o in observations if o.evidence_id==anchor_id)
    lo=max(start_ms,anchor.start_ms-RADIUS_MS)
    hi=min(end_ms,anchor.start_ms+RADIUS_MS)
    return [o.evidence_id for o in observations if o.start_ms<hi and lo<o.end_ms]


def plan_review_r04(observations,*,start_ms,end_ms,anchor_id,timeout_seconds=MAX_TIMEOUT_SECONDS):
    # Base validator keeps exact packet, limits, model and input formatting.
    base=plan_review(MODEL,observations,start_ms=start_ms,end_ms=end_ms,anchor_id=anchor_id,
                     timeout_seconds=timeout_seconds)
    body=_strict_json(base.body)
    schema=body["response_format"]["json_schema"]["schema"]
    schema["properties"]["turn"]["enum"]=nearby_ids(observations,anchor_id,start_ms,end_ms)+[""]
    body["response_format"]["json_schema"]["name"]="editorial_pilot_r04"
    body["messages"][0]["content"]+=INSTRUCTION
    body["messages"][1]["content"][-1]["text"]=("JSON contract: "+json.dumps(schema,ensure_ascii=False,separators=(",",":"))+
        '\nExample format: {"verdict":"abstain","setup":"","turn":"","payoff":"","end":"","reason":"Insufficient evidence."}')
    encoded=json.dumps(body,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
    if len(encoded)>MAX_REQUEST_BYTES:raise ValueError("R04 request exceeds total byte budget")
    return RequestPlan(base.model,base.endpoint,base.packet_sha256,sha256(encoded).hexdigest(),base.timeout_seconds,encoded)


def parse_r04(raw,observations,anchor_id,start_ms,end_ms):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_RESPONSE_BYTES:raise ValueError("Invalid response size")
    envelope=_strict_json(raw)
    # Base parser handles model mismatch, one choice, truncation, tool/refusal,
    # usage/shape/ID validation, chronology and empty IDs on rejection.
    if envelope.get("model")!=MODEL:return _parse(raw,observations,anchor_id,MODEL)
    choices=envelope["choices"]
    if type(choices) is not list or len(choices)!=1:raise ValueError("Expected one choice")
    choice=choices[0]
    if choice.get("finish_reason")!="stop":return _parse(raw,observations,anchor_id,MODEL)
    message=choice["message"]
    if message.get("tool_calls") or message.get("function_call") or message.get("refusal"):
        return _parse(raw,observations,anchor_id,MODEL)
    candidate=_strict_json(message["content"])
    if type(candidate) is not dict:raise ValueError("Invalid verdict object")
    proposed=candidate.get("turn") if candidate.get("verdict")=="complete" else anchor_id
    status,decision,usage=_parse(raw,observations,proposed,MODEL)
    if status!="response_received" or decision["verdict"]!="complete":return status,decision,usage
    by_id={o.evidence_id:o for o in observations}
    anchor=by_id[anchor_id]
    if decision["turn"] not in nearby_ids(observations,anchor_id,start_ms,end_ms):
        raise ValueError("Decisive turn outside anchor neighborhood")
    if not by_id[decision["setup"]].start_ms<=anchor.start_ms<by_id[decision["end"]].end_ms:
        raise ValueError("Immutable anchor outside cut")
    if decision["turn"]!=anchor_id:
        # Naming the evidence IDs is a mechanical same-event-link prerequisite,
        # not proof the explanation is factually grounded; score semantics later.
        for identifier in (anchor_id,decision["turn"]):
            if not re.search(r"(?<![A-Za-z0-9])"+re.escape(identifier)+r"(?![A-Za-z0-9])",decision["reason"]):
                raise ValueError("Missing explicit alternate-turn evidence link")
    return status,decision,usage


class R04PilotSession:
    """Explicit research-only transport injection; no default external action."""
    def __init__(self,transport,*,allow_external=False,max_calls=1):
        if not callable(transport) or type(max_calls) is not int or not 1<=max_calls<=12:raise ValueError("R04 call budget invalid")
        self.transport=transport;self.allow_external=allow_external is True;self.max_calls=max_calls;self.calls=0

    def review(self,observations,*,start_ms,end_ms,anchor_id,authorized_fixture=False,timeout_seconds=MAX_TIMEOUT_SECONDS):
        if not self.allow_external or authorized_fixture is not True:raise PermissionError("Explicit authorized R04 pilot required")
        if self.calls>=self.max_calls:raise RuntimeError("R04 call budget exhausted")
        observations=tuple(observations) if isinstance(observations,(list,tuple)) else observations
        plan=plan_review_r04(observations,start_ms=start_ms,end_ms=end_ms,anchor_id=anchor_id,timeout_seconds=timeout_seconds)
        self.calls+=1;started=monotonic();decision=usage=None
        try:
            raw=self.transport(plan)
            if monotonic()-started>plan.timeout_seconds:status="timeout"
            else:
                status,decision,usage=parse_r04(raw,observations,anchor_id,start_ms,end_ms)
                if monotonic()-started>plan.timeout_seconds:status,decision,usage="timeout",None,None
        except TimeoutError:status="timeout"
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,UnicodeError,RecursionError):status="invalid_response"
        except Exception:status="provider_error"
        return PilotResult(status,(monotonic()-started)*1000,plan.packet_sha256,plan.request_sha256,decision,usage)
