"""Local-only R03 comparison runner; imports the shared packet planner, not labels.

Call run(cases,output) with a frozen ordered sequence of case dicts:
case_id, observations, start_ms, end_ms, anchor_id.
No credentials, metered service, model download, or production integration.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from threading import Event,Thread
from time import monotonic
from chomp.director.provider_pilot import plan_review,Observation,_encode,_parse
from chomp.local_runtime import ROOT,editor
from chomp.story_provider import LocalDirector
from tools.smoke_local_gpu_runtime import vram


def save(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")


def run(cases,output,*,budget_seconds=120,size="4b"):
    if size not in {"4b","9b"}:
        raise ValueError("Only verified existing 4B or 9B")
    cases=[case if isinstance(case,dict) else {k:getattr(case,k) for k in
           ("case_id","observations","start_ms","end_ms","anchor_id")} for case in cases]
    if not 1<=len(cases)<=12 or not 10<=budget_seconds<=120:
        raise ValueError("Bounded 1-12 cases, at most 120 seconds")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    runtime=ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
    old=ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe"
    previous={k:os.environ.get(k) for k in ("CHOMP_LLAMA_SERVER","CHOMP_LLAMA_GPU_RUNTIME","CHOMP_LLAMA_CPU_SERVER","LLAMA_ARG_N_GPU_LAYERS","LLAMA_ARG_DEVICE")}
    os.environ.update(CHOMP_LLAMA_SERVER=str(runtime),CHOMP_LLAMA_GPU_RUNTIME="1",CHOMP_LLAMA_CPU_SERVER=str(old))
    os.environ.pop("LLAMA_ARG_N_GPU_LAYERS",None)
    os.environ.pop("LLAMA_ARG_DEVICE",None)
    # Build and freeze all common requests before opening a model. No labels.
    prepared=[]
    for case in cases:
        plan=plan_review("muse-ember-1.1",case["observations"],start_ms=case["start_ms"],end_ms=case["end_ms"],
                         anchor_id=case["anchor_id"],timeout_seconds=30)
        payload=json.loads(plan.body)
        common_hash=sha256(_encode([payload["messages"],payload["response_format"]])).hexdigest()
        prepared.append((case,plan,payload,common_hash))
    if len({case["case_id"] for case,*_ in prepared})!=len(cases):
        raise ValueError("Duplicate fixture ID")
    save(output/"plan.json",[dict(case_id=case["case_id"],packet_sha256=plan.packet_sha256,
              common_message_schema_sha256=common_hash,meta_plan_sha256=plan.request_sha256) for case,plan,_,common_hash in prepared])
    start=monotonic()
    deadline=start+budget_seconds
    stages=[]
    results=[]
    samples=[]
    stop=Event()
    def monitor():
        while not stop.is_set():
            try:
                samples.append({"wall_s":round(monotonic()-start,3),"vram_mib":vram()})
            except Exception:
                break
            if stop.wait(2):
                break
    thread=Thread(target=monitor,daemon=True)
    thread.start()
    backend=None
    try:
        with editor({"local_model":size,"local_director":True},output,
                    lambda stage,**data:stages.append(dict(stage=stage,wall_s=round(monotonic()-start,3),**data))) as cfg:
            backend=cfg.get("_runtime_backend")
            if backend!="cuda":
                raise RuntimeError("GPU startup fell back; no CPU substitute or model calls made")
            client=LocalDirector(cfg["_port"],runtime_backend=backend,runtime_executable=cfg["_runtime_executable"])
            model=client.fingerprint["model"]
            for case,plan,payload,common_hash in prepared:
                record=dict(case_id=case["case_id"],packet_sha256=plan.packet_sha256,
                            common_message_schema_sha256=common_hash,meta_plan_sha256=plan.request_sha256)
                timeout=min(30,deadline-monotonic()-3)
                if timeout<=0:
                    record.update(status="not_attempted",decision=None)
                    results.append(record)
                    continue
                local=dict(payload)
                local["model"]=model
                local["max_tokens"]=local.pop("max_completion_tokens")
                local.pop("store",None)
                local.pop("reasoning_effort",None)
                local["temperature"]=0
                assert sha256(_encode([local["messages"],local["response_format"]])).hexdigest()==common_hash
                record["local_request_sha256"]=sha256(_encode(local)).hexdigest()
                before=monotonic()
                try:
                    answer=client.request("/v1/chat/completions",timeout,local)
                    raw=_encode(answer)
                    record["response_model"]=answer.get("model")
                    if answer.get("choices"):
                        record["raw_completion"]=str(answer["choices"][0].get("message",{}).get("content",""))[:2048]
                    status,decision,usage=_parse(raw,case["observations"],case["anchor_id"],model)
                    record.update(status=status,decision=decision,usage=usage)
                except TimeoutError:
                    record.update(status="timeout",decision=None)
                except OSError:
                    record.update(status="provider_error",decision=None)
                except (ValueError,TypeError,KeyError,IndexError):
                    record.update(status="invalid_response",decision=None)
                record["elapsed_ms"]=round((monotonic()-before)*1000,3)
                results.append(record)
                save(output/"responses.json",results)
    finally:
        stop.set()
        thread.join(timeout=5)
        for k,v in previous.items():
            if v is None:
                os.environ.pop(k,None)
            else:
                os.environ[k]=v
        logs=[]
        for log in output.glob("local-editor-*-cuda.log"):
            logs.extend(line for line in log.read_text(encoding="utf-8",errors="replace").splitlines()
                        if re.search(r"offloaded (\d+)/(\d+) layers to GPU|CUDA0|prompt eval time|eval time",line,re.I))
        save(output/"summary.json",dict(cases=len(cases),model_size=size,responses=results,backend=backend,
             actual_calls=sum("elapsed_ms" in r for r in results),wall_seconds=round(monotonic()-start,3),
             stages=stages,vram_samples=samples,peak_sampled_vram_mib=max((s["vram_mib"] for s in samples),default=None),
             runtime_log_evidence=logs[:200],transport_note="Same system/user message parts and JSON response schema as Meta plan; model name and token parameter mapped; no store/reasoning-effort vendor flags; local temperature=0. No external request."))
    return results

FROZEN_MANIFEST_SHA="2deb74ae974bfd366a6334542cbb9dfa87ada467f21a159441859abb8d557df8"
REAL_IDS=("gta-1","gta-4","irl-1","irl-4")
REMAINING_IDS=("gta-2","gta-3","irl-2","irl-3")


def load_cases(manifest,real_ids=REAL_IDS,include_synthetic=True):
    from tools.meta_pilot_fixtures import fixtures
    synthetic=fixtures()
    cases=[dict(case_id=c.case_id,observations=c.observations,start_ms=c.start_ms,end_ms=c.end_ms,anchor_id=c.anchor_id)
           for c in synthetic] if include_synthetic else []
    manifest=Path(manifest).resolve()
    raw=manifest.read_bytes()
    if sha256(raw).hexdigest()!=FROZEN_MANIFEST_SHA:
        raise ValueError("Frozen real packet manifest hash changed")
    entries={row["case_id"]:row for row in json.loads(raw)["packets"]}
    for name in real_ids:
        row=entries[name]
        obs=[]
        for item in row["observations"]:
            if "image_path" in item:
                filename=Path(item["image_path"])
                if filename.name!=str(filename):
                    raise ValueError("Image must be a packet-local basename")
                image=(manifest.parent/filename).read_bytes()
                if sha256(image).hexdigest()!=item["sha256"] or len(image)!=item["image_bytes"]:
                    raise ValueError("Frozen image bytes changed")
                obs.append(Observation(item["evidence_id"],item["start_ms"],item["end_ms"],image=image))
            else:
                obs.append(Observation(item["evidence_id"],item["start_ms"],item["end_ms"],text=item["text"]))
        case=dict(case_id=name,observations=tuple(obs),start_ms=row["start_ms"],end_ms=row["end_ms"],anchor_id=row["anchor_id"])
        plan=plan_review("muse-ember-1.1",case["observations"],start_ms=case["start_ms"],end_ms=case["end_ms"],anchor_id=case["anchor_id"])
        if plan.packet_sha256!=row["packet_sha256"]:
            raise ValueError("Frozen planned packet mismatch")
        cases.append(case)
    return cases


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,default=ROOT/"outputs"/"r03-meta-pilot"/"manifest.json")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--size",choices=["4b","9b"],default="4b")
    p.add_argument("--prior",type=Path,help="4B responses for label-blind 9B escalation")
    p.add_argument("--remaining-real",action="store_true",help="Fixed four unpaired real packets only, no synthetic repeat")
    p.add_argument("--execute",action="store_true")
    args=p.parse_args()
    if args.remaining_real and args.size!="4b":
        p.error("Remaining-real arm is 4B only")
    budget=90 if args.remaining_real else 120
    cases=load_cases(args.manifest,REMAINING_IDS if args.remaining_real else REAL_IDS,
                     include_synthetic=not args.remaining_real)
    if args.size=="9b":
        if not args.prior:
            p.error("9B requires frozen 4B responses")
        prior=json.loads(args.prior.read_text(encoding="utf-8"))
        eligible={r["case_id"] for r in prior if r.get("status")!="response_received"
                  or not isinstance(r.get("decision"),dict) or r["decision"].get("verdict")!="complete"}
        cases=load_cases(args.manifest,REAL_IDS+REMAINING_IDS)
        # Frozen ordering, one uncertain case from each available stratum.
        # The selection is based solely on 4B response status/verdict.
        uncertain=[case for case in cases if case["case_id"] in eligible]
        cases=[]
        for prefix in ("S","gta-","irl-"):
            selected=next((case for case in uncertain if case["case_id"].startswith(prefix)),None)
            if selected:
                cases.append(selected)
        if not cases:
            print("No 4B uncertain cases: no escalation")
            return
    print(json.dumps({"cases":[dict(case_id=c["case_id"],observations=len(c["observations"]),
                   frames=sum(o.image is not None for o in c["observations"])) for c in cases],
                   "model_size":args.size,"budget_seconds":budget,"execute":args.execute},indent=2),flush=True)
    if args.execute:
        run(cases,args.output,size=args.size,budget_seconds=budget)


if __name__=="__main__":
    main()
