"""Bounded, local-only Studio CPU/GPU end-to-end benchmark. Default is plan-only.

Run from repo root: python -B -m tools.benchmark_studio_gpu --output <new-folder>
Only execute with explicit resource approval and idle GPU: add --execute.
Uses normal Manager/worker, frozen local IRL source and pinned transcript.
No labels, downloads, uploads, manual timestamps or approval decisions.
"""
import argparse
from contextlib import contextmanager
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event, Thread
from time import monotonic, sleep
from chomp.clipcontrol import ClipControl
from chomp.local_runtime import ROOT, PAIRS
from chomp.media import inspect_export, probe
from chomp.studio.jobs import Manager, TERMINAL, safe_path


SOURCE_SHA="03808de353445732a50f2093f902cf31bc94625bfec7e05537b450c1b64aa4b5"
TRANSCRIPT_SHA="27c4f8c54a11ff55b09120ca62193d697c807fb62e7c65aaf0164801c27e3a25"
WORKER_TIMEOUT=240
RANGE=(0,60_000)
CPU=ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe"
GPU=ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
SOURCE_DIR=ROOT.parent.parent/"r02-2-checkpoint"/"irl"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def save(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding="utf-8")


def spec(arm):
    requirements=dict(mode="STORY",clips=1,min_ms=6000,max_ms=45000,preferred_ms=28000,
                      layout="fit",resolution=540,aspect="9:16",hardware="gpu" if arm=="gpu" else "eco",
                      captions=False,onscreen_title=False,source_start_ms=RANGE[0],source_end_ms=RANGE[1],
                      reasoning_calls=2,reasoning_seconds=120,use_yolox=False,dialogue_only=False,
                      cue="off",audio_profile="original")
    ClipControl.parse(requirements)
    return dict(confirmed=True,rights_ref="Existing R02.2 IRL authorized local diagnostic fixture",
                kind="recording",local_file=str(SOURCE_DIR/"fixture.mp4"),
                local_transcript=str(SOURCE_DIR/"fixture-transcript.json"),
                transcribe=False,asr_device="cpu",local_director=True,local_model="4b",
                timeout=WORKER_TIMEOUT,requirements=requirements)


@contextmanager
def environment(arm):
    controls={
        "CHOMP_LLAMA_SERVER":str(GPU if arm=="gpu" else CPU),
        "CHOMP_LLAMA_CPU_SERVER":str(CPU),
        "CHOMP_LLAMA_GPU_RUNTIME":"1" if arm=="gpu" else "0",
        "CHOMP_STORY_MODELS":str(ROOT/"models"/"story"),
        "LLAMA_ARG_N_GPU_LAYERS":"all" if arm=="gpu" else "0",
        "LLAMA_ARG_DEVICE":"CUDA0" if arm=="gpu" else "none",
        "LLAMA_ARG_FIT_CTX":"12288",
        "PYTHONDONTWRITEBYTECODE":"1",
    }
    previous={k:os.environ.get(k) for k in controls}
    try:
        os.environ.update(controls)
        yield controls
    finally:
        for k,v in previous.items():
            if v is None:
                os.environ.pop(k,None)
            else:
                os.environ[k]=v


def vram():
    try:
        result=subprocess.run(["nvidia-smi","--query-gpu=memory.used,utilization.gpu",
                           "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=4,check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return [int(x.strip()) for x in result.stdout.splitlines()[0].split(",")]
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        return None


def run_job(arm, root):
    request=spec(arm)
    manager=Manager(root)
    samples=[]
    stages=[]
    last_stage=None
    started=monotonic()
    stop=Event()

    def sample_gpu():
        while not stop.is_set():
            value=vram()
            if value is not None:
                samples.append({"wall_s":round(monotonic()-started,3),"memory_mib":value[0],"utilization_pct":value[1]})
            if stop.wait(5):
                break

    monitor=Thread(target=sample_gpu,daemon=True)
    monitor.start()
    job=None
    try:
        job=manager.start(request,trusted_local=True)
        deadline=started+WORKER_TIMEOUT+15
        while True:
            state=manager.store.status(job["id"])
            stage=state.get("stage")
            if stage!=last_stage:
                stages.append({"wall_s":round(monotonic()-started,3),"stage":stage,"progress":state.get("progress")})
                last_stage=stage
            if state["status"] in TERMINAL:
                break
            if monotonic()>deadline:
                manager.cancel(job["id"])
                raise TimeoutError("Benchmark supervisor deadline reached")
            sleep(.5)
        # The worker marks terminal state immediately before exiting.
        # Manager teardown is limited to owned benchmark processes.
        wall=monotonic()-started
        return (job,state,wall,stages,samples)
    finally:
        stop.set()
        monitor.join(timeout=5)
        if job:
            state=manager.store.status(job["id"])
            if state["status"] not in TERMINAL:
                manager.cancel(job["id"])
        manager.shutdown()


def report(arm,root,job,state,wall,stages,samples):
    result=dict(arm=arm,wall_seconds=round(wall,3),job_id=job["id"],status=state["status"],
                error=state.get("error"),stage_samples=stages,worker_events=state.get("events"),
                pipeline_timing=state.get("timing"),count_result=state.get("count_result"),
                gpu_samples=samples,actual_encoder_counts={},qa=[],human_approved=0)
    folder=root/"jobs"/job["id"]
    lines=[]
    for log in folder.glob("local-editor-*log"):
        for line in log.read_text(encoding="utf-8",errors="replace").splitlines():
            if re.search(r"offload|CUDA0|CPU model buffer|eval time|tokens per second|server_run_i",line,re.I):
                lines.append(line[:1000])
    result["runtime_log_evidence"]=lines[:400]
    result["offloaded_gpu_layers"]=[list(map(int,m)) for line in lines
        for m in re.findall(r"offloaded (\d+)/(\d+) layers to GPU",line,re.I)]
    result["peak_sampled_device_vram_mib"]=max((s["memory_mib"] for s in samples),default=None)
    result["baseline_device_vram_mib"]=samples[0]["memory_mib"] if samples else None
    if not state.get("manifest"):
        return result
    manifest_path=safe_path(root,state["manifest"])
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    result["manifest"]=str(manifest_path.relative_to(root))
    result["source_id"]=manifest.get("source_id")
    result["candidate_count"]=manifest.get("candidate_count")
    result["selected_for_review"]=manifest.get("selected_for_review")
    result["generated"]=sum(bool(row.get("preview")) for row in manifest["clips"])
    result["framing_diagnostics"]=manifest.get("count_result",{}).get("framing_diagnostics",0)
    result["warnings"]=manifest.get("warnings",[])
    qa_start=monotonic()
    for row in manifest["clips"]:
        if not row.get("preview"):
            continue
        candidate=row.get("candidate",row)
        item={"start_ms":candidate["start_ms"],"end_ms":candidate["end_ms"],
              "visual_disposition":row.get("visual_disposition"),"renderer":row.get("visual_renderer"),
              "encoder":row.get("encoder"),"qa_pass":False}
        enc=item["encoder"] or "unknown"
        result["actual_encoder_counts"][enc]=result["actual_encoder_counts"].get(enc,0)+1
        try:
            video=safe_path(root,row["preview"])
            actual_digest=digest(video)
            meta=probe(video)
            visual=next(s for s in meta["streams"] if s.get("codec_type")=="video")
            audio=next(s for s in meta["streams"] if s.get("codec_type")=="audio")
            decoded=inspect_export(video,timeout=60)
            item.update(decoded=decoded,preview_sha256=actual_digest,bytes=video.stat().st_size,
                        output_duration_ms=meta["duration_ms"],width=visual["width"],height=visual["height"],
                        video_codec=visual["codec_name"],audio_codec=audio["codec_name"],
                        hash_matches_receipt=actual_digest==row.get("artifact_sha256",{}).get("preview"))
            item["qa_pass"]=(item["hash_matches_receipt"] and (item["width"],item["height"])==(540,960)
                             and 6000<=meta["duration_ms"]<=45000
                             and RANGE[0]<=item["start_ms"]<item["end_ms"]<=RANGE[1]
                             and item["visual_disposition"]!="NEEDS_FRAMING"
                             and item["video_codec"]=="h264" and item["audio_codec"]=="aac")
        except (OSError,RuntimeError,ValueError,StopIteration,KeyError) as exc:
            item["qa_error"]=str(exc)[:500]
        result["qa"].append(item)
    result["independent_qa_seconds"]=round(monotonic()-qa_start,3)
    result["technically_qualified"]=sum(q["qa_pass"] for q in result["qa"])
    result["note"]="Technical QA only; no editorial correctness or human approval inferred. Provider failures and zero-output runs retained."
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--execute",action="store_true",help="Requires supervisor approval and idle GPU")
    parser.add_argument("--arm",choices=["cpu","gpu","both"],default="both")
    args=parser.parse_args()
    arms=["cpu","gpu"] if args.arm=="both" else [args.arm]
    plan={"fixtures":{"source":str(SOURCE_DIR/"fixture.mp4"),"source_sha256":SOURCE_SHA,
                      "transcript":str(SOURCE_DIR/"fixture-transcript.json"),"transcript_sha256":TRANSCRIPT_SHA},
          "model":"4b","model_hashes":PAIRS["4b"],"runtimes":{"cpu":str(CPU),"gpu":str(GPU)},
          "arms":{arm:spec(arm) for arm in arms},"range_rule":"Fixed first 60 seconds, no labels",
          "cold_definition":"Fresh isolated Studio artifact root per arm; OS cache not explicitly flushed",
          "limitations":"CPU legacy build vs portable GPU build, and eco/gpu hardware profiles are a realistic configuration comparison, not an isolated kernel benchmark. Pinned transcript excludes ASR. No warm jobs authorized."}
    if not args.execute:
        print(json.dumps(plan,indent=2))
        return
    out=args.output.expanduser().resolve()
    out.mkdir(parents=True,exist_ok=False)
    save(out/"plan.json",plan)
    for name,expected in [("fixture.mp4",SOURCE_SHA),("fixture-transcript.json",TRANSCRIPT_SHA)]:
        if digest(SOURCE_DIR/name)!=expected:
            raise ValueError("Frozen fixture digest mismatch; benchmark stopped")
    summaries=[]
    for arm in arms:
        root=out/arm
        root.mkdir()
        with environment(arm) as controls:
            save(root/"environment.json",controls)
            job,state,wall,stages,samples=run_job(arm,root)
        summary=report(arm,root,job,state,wall,stages,samples)
        save(root/"summary.json",summary)
        summaries.append(summary)
        save(out/"summary.json",summaries)
        print(json.dumps(summary,indent=2),flush=True)


if __name__=="__main__":
    main()
