"""R06 bounded actual cached-evidence surrogate. No full media decode or API.

Three fixed early/mid/late R03 packets. Scout all 3 with verified local 4B,
independently judge its highest valid nomination per packet (if any), then
pair up to two identical judge requests on existing verified 9B. No model
runs without --execute. No labels imported and no artifact rendered.
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from time import monotonic
from chomp.director.provider_pilot import plan_review,_encode,_parse,_strict_json
from chomp.local_runtime import ROOT,editor
from chomp.story_provider import LocalDirector
from chomp.story import SPOT,SPOTS,nominate
from tools.r03_qwen_grounded import load_cases,FROZEN_MANIFEST_SHA
from tools.smoke_local_gpu_runtime import vram

CAP=8
TIME=480
IDS=("irl-3","gta-1","gta-4")
MANIFEST=ROOT/"outputs"/"r03-meta-pilot"/"manifest.json"


def save(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")


def common_plan(case,anchor):
    return plan_review("muse-ember-1.1",case["observations"],start_ms=case["start_ms"],
                       end_ms=case["end_ms"],anchor_id=anchor,timeout_seconds=30)


def scout_payload(case):
    # Use identical cached JPEG bytes/order as independent judge, not an
    # image re-encoding or fresh frame extraction. Do not reveal stock anchor.
    plan=common_plan(case,case["anchor_id"])
    payload=json.loads(plan.body)
    evidence=payload["messages"][1]["content"][1:-1]
    schema=deepcopy(SPOTS)
    schema["properties"]["events"]["maxItems"]=3
    schema["properties"]["events"]["items"]["properties"]["turn"]={"type":"string","enum":[o.evidence_id for o in case["observations"]]}
    context=[case["start_ms"],case["end_ms"]]
    payload["messages"]=[{"role":"system","content":SPOT+" Return zero events if none genuinely qualify. Only supplied pixels/text, no inferred sound or unseen action."},
       {"role":"user","content":[{"type":"text","text":"Review the ordered evidence in scene context " + json.dumps(context)},*evidence,
        {"type":"text","text":"JSON contract: "+_encode(schema).decode()}]}]
    payload["response_format"]={"type":"json_schema","json_schema":{"name":"scout_pilot","strict":True,"schema":schema}}
    return payload


def localize(payload,model):
    local=deepcopy(payload)
    local["model"]=model
    local["max_tokens"]=local.pop("max_completion_tokens")
    local.pop("store",None)
    local.pop("reasoning_effort",None)
    local["temperature"]=0
    return local


def fingerprint(payload):
    return sha256(_encode([payload["messages"],payload["response_format"]])).hexdigest()


def assess_answer(case,response,role,anchor,model):
    if role=="scout":
        if response.get("model")!=model:
            return dict(status="model_mismatch")
        if len(response["choices"])!=1:
            return dict(status="invalid_response")
        choice=response["choices"][0]
        if choice.get("finish_reason")!="stop":
            return dict(status="incomplete_response")
        message=choice["message"]
        if message.get("tool_calls") or message.get("function_call") or message.get("refusal"):
            return dict(status="invalid_response")
        answer=_strict_json(message["content"])
        if not isinstance(answer,dict) or not isinstance(answer.get("events"),list) or len(answer["events"])>3:
            return dict(status="invalid_response")
        evidence={o.evidence_id:(o.start_ms,o.end_ms) for o in case["observations"]}
        errors=[]
        nominations=nominate(answer,evidence,(case["start_ms"],case["end_ms"]),errors)
        if errors:
            return dict(status="invalid_nomination",errors=errors,valid_nominations=len(nominations))
        if not nominations:
            return dict(status="no_nomination",valid_nominations=0)
        # Label-blind highest-interest eligible event, earliest turn as tie.
        selected=min(nominations.values(),key=lambda r:(-r["interest"],r["at"],r["turn_id"]))
        return dict(status="response_received",valid_nominations=len(nominations),selected_anchor=selected["turn_id"],
                    selected_interest=selected["interest"],selected_change=selected["change"])
    status,decision,usage=_parse(_encode(response),case["observations"],anchor,model)
    result=dict(status=status,decision=decision,usage=usage)
    if status=="response_received" and decision["verdict"]=="complete":
        by_id={o.evidence_id:o for o in case["observations"]}
        spans=[by_id[decision[k]] for k in ("setup","turn","payoff","end")]
        start,end=spans[0].start_ms,spans[-1].end_ms
        result.update(interval_ms=[start,end],bounded_complete=
            spans[0].start_ms<spans[2].start_ms and end>=max(o.end_ms for o in spans[:3])
            and case["start_ms"]<=start<end<=case["end_ms"] and 6000<=end-start<=45000
            and start<=by_id[anchor].start_ms<end)
    else:
        result["bounded_complete"]=False
    return result


def run(cases,out):
    start=monotonic()
    deadline=start+TIME
    runtime=ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
    old=ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe"
    os.environ.update(CHOMP_LLAMA_SERVER=str(runtime),CHOMP_LLAMA_CPU_SERVER=str(old),CHOMP_LLAMA_GPU_RUNTIME="1")
    os.environ.pop("LLAMA_ARG_N_GPU_LAYERS",None)
    os.environ.pop("LLAMA_ARG_DEVICE",None)
    records=[]; staged=[]; jobs=[]; actual_calls=0; gpu_samples=[]
    def stage(name,**fields):
        staged.append(dict(stage=name,wall_s=round(monotonic()-start,3),**fields))
    def sample():
        try: gpu_samples.append(dict(wall_s=round(monotonic()-start,3),vram_mib=vram()))
        except Exception: pass
    def call(case,client,model,size,role,payload,anchor=None):
        nonlocal actual_calls
        record=dict(case_id=case["case_id"],model_size=size,role=role,anchor=anchor,
                    message_schema_sha256=fingerprint(payload))
        timeout=min(45,deadline-monotonic()-3)
        if timeout<=0 or actual_calls>=CAP:
            record["status"]="not_attempted"
            return record
        actual_calls+=1
        local=localize(payload,model)
        before=monotonic()
        try:
            answer=client.request("/v1/chat/completions",timeout,local)
            record["raw_completion"]=str(answer.get("choices",[{}])[0].get("message",{}).get("content",""))[:4000]
            record.update(assess_answer(case,answer,role,anchor,model))
            record["usage"]=answer.get("usage")
        except TimeoutError:
            record["status"]="timeout"
        except OSError:
            record["status"]="provider_error"
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):
            record["status"]="invalid_response"
        record["elapsed_s"]=round(monotonic()-before,3)
        records.append(record)
        save(out/"records.json",records)
        sample()
        return record
    try:
        with editor({"local_model":"4b","local_director":True},out,stage) as cfg:
            if cfg.get("_runtime_backend")!="cuda":
                raise RuntimeError("4B fallback is not a valid GPU arm")
            client=LocalDirector(cfg["_port"],runtime_backend="cuda",runtime_executable=cfg["_runtime_executable"])
            model=client.fingerprint["model"]
            sample()
            nominations=[]
            for case in cases:
                record=call(case,client,model,"4b","scout",scout_payload(case))
                if record.get("selected_anchor"):
                    nominations.append((case,record["selected_anchor"]))
            for case,anchor in nominations:
                plan=common_plan(case,anchor)
                payload=json.loads(plan.body)
                record=call(case,client,model,"4b","judge",payload,anchor)
                if "elapsed_s" in record:
                    jobs.append((case,anchor,payload,record))
        # Paired counterfactual judges only; never force a nomination or reopen
        # a 4B session. Test both matches/misses, not a deployment routing policy.
        if jobs and actual_calls<CAP and monotonic()<deadline-125:
            with editor({"local_model":"9b","local_director":True},out,stage) as cfg:
                if cfg.get("_runtime_backend")!="cuda":
                    raise RuntimeError("9B fallback is not a valid GPU arm")
                client=LocalDirector(cfg["_port"],runtime_backend="cuda",runtime_executable=cfg["_runtime_executable"])
                model=client.fingerprint["model"]
                sample()
                for case,anchor,payload,prior in jobs[:2]:
                    assert prior["message_schema_sha256"]==fingerprint(payload)
                    call(case,client,model,"9b","judge",payload,anchor)
    finally:
        log_evidence=[]
        for log in out.glob("local-editor-*-cuda.log"):
            log_evidence.extend(line for line in log.read_text(encoding="utf-8",errors="replace").splitlines()
              if re.search(r"offloaded (\d+)/(\d+) layers to GPU|prompt eval time|eval time",line,re.I))
        save(out/"summary.json",dict(model_calls=actual_calls,wall_seconds=round(monotonic()-start,3),
              records=records,stages=staged,gpu_samples=gpu_samples,runtime_log_evidence=log_evidence[:100],
              note="Sparse cached surrogate. Same nominated anchor and message/schema hash for paired judges. No render, actual B policy replay, or editorial approval."))


def prepare():
    m=json.loads(MANIFEST.read_text(encoding="utf-8"))
    if sha256(MANIFEST.read_bytes()).hexdigest()!=FROZEN_MANIFEST_SHA:
        raise ValueError("Manifest changed")
    pool=m["packets"]
    chosen=[]
    # Both frozen source durations are 180023ms. Fixed normalized time targets.
    for fraction in (1/6,1/2,5/6):
        row=min((r for r in pool if r["case_id"] not in chosen),
                key=lambda r:(abs(r["nominated_anchor_ms"]/180023-fraction),r["case_id"]))
        chosen.append(row["case_id"])
    assert tuple(chosen)==IDS
    cases=load_cases(MANIFEST,IDS,include_synthetic=False)
    plan={"policy":"Nearest unique nomination to normalized 1/6,1/2,5/6 source time; tie case ID. No label selection.",
          "source_duration_ms":180023,"manifest_sha256":FROZEN_MANIFEST_SHA,"ids":list(IDS),
          "call_cap":CAP,"wall_cap_s":TIME,"no_source_decode":True,
          "scout_schema":"SPOTS derived, max 3 entries, empty allowed, turn enum constrained to supplied IDs","judge_schema":"existing strict anchored R03 pilot, 6â€“45s independent boundary gate",
          "judge_selection":"highest-interest valid scout nomination; tie earliest time then ID. Up to 3 4B judges; first two actually attempted judge packets paired 9B counterfactually. No forced events.",
          "quality_criterion":"Exact IDs/order/anchor/scope and 6â€“45s, cited utterance fully contained; post-output reviewer checks observed factual action, setup/payoff/closure, negatives, no inferred unseen action.",
          "cases":[dict(case_id=case["case_id"],range_ms=[case["start_ms"],case["end_ms"]],
                        frozen_packet_sha256=common_plan(case,case["anchor_id"]).packet_sha256,
                        scout_message_schema_sha256=fingerprint(scout_payload(case))) for case in cases]}
    return cases,plan


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--execute",action="store_true")
    args=p.parse_args()
    cases,plan=prepare()
    print(json.dumps(plan,indent=2),flush=True)
    if args.execute:
        if shutil.disk_usage(args.output.parent).free<2*1024**3:
            raise ValueError("Below 2GiB disk floor")
        if vram()>100:
            raise ValueError("GPU not idle")
        args.output.mkdir(parents=True,exist_ok=False)
        save(args.output/"plan.json",plan)  # Freeze before opening model.
        run(cases,args.output)
