"""Bounded CUDA ASR residency experiment; fresh serial processes per arm.

Uses an already authorized frozen 25-second speech excerpt over synthetic
color video, actual locally cached Whisper and Qwen 4B. No downloads, APIs,
production edits, or full-recording processing.
"""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread, Event
from time import perf_counter, sleep

from chomp.artifacts import artifact_key, source_identity
from chomp.asr import LocalTranscriber
from chomp.media import exec_checked, probe
from chomp.local_runtime import ROOT, editor
from chomp.story_provider import LocalDirector
from chomp.pipeline import process
from tools.smoke_local_gpu_runtime import image

def vram():
    p=subprocess.run(["nvidia-smi","--query-gpu=memory.used,utilization.gpu","--format=csv,noheader,nounits"],
                     capture_output=True,text=True,check=True,timeout=4,
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    used,util=map(int,p.stdout.splitlines()[0].split(","))
    return used,util


def json_hash(obj):
    return artifact_key(obj)


def prototype_release(transcriber):
    # Exercise the installed documented API, not yet production behavior.
    engine=transcriber.__dict__.get("engine")
    if transcriber.device != "cuda" or engine is None:
        raise RuntimeError("A real resident CUDA engine is required for this comparison")
    model=engine.model
    if not model.model_is_loaded or model.num_active_batches or model.num_queued_batches:
        raise RuntimeError("Not an idle resident CT2 engine")
    model.unload_model(to_cpu=False)
    if model.model_is_loaded:
        raise RuntimeError("CT2 unload did not change loaded state")
    transcriber.__dict__.pop("engine")
    return "unloaded"


def arm(kind,fixture,output):
    if vram()[0]>256 or vram()[1]>5:
        raise RuntimeError("GPU appears busy; no model started")
    os.environ["CHOMP_ASR_GPU_RUNTIME"]="1"
    os.environ["CHOMP_LLAMA_GPU_RUNTIME"]="1"
    os.environ["CHOMP_LLAMA_SERVER"]=str(ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe")
    os.environ["CHOMP_LLAMA_CPU_SERVER"]=str(ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe")
    os.environ.pop("LLAMA_ARG_N_GPU_LAYERS",None)
    output.mkdir(parents=True,exist_ok=False)
    stages=[]
    samples=[]
    stop=Event()
    clock=perf_counter()
    def sample_stage(name):
        used,util=vram()
        stages.append({"stage":name,"s":perf_counter()-clock,"used_mib":used,"util_pct":util})
    def monitor():
        while not stop.wait(.5):
            try:
                used,util=vram()
                samples.append({"s":perf_counter()-clock,"used_mib":used,"util_pct":util})
            except (OSError,ValueError,subprocess.SubprocessError):
                break
    thread=Thread(target=monitor,daemon=True)
    thread.start()
    sample_stage("start")
    try:
        duration=probe(fixture)["duration_ms"]
        identity=source_identity(fixture)
        transcriber=LocalTranscriber("small","cuda","en",quiet_gain=True)
        fingerprint=transcriber.fingerprint
        if transcriber.device!="cuda":
            raise RuntimeError("CUDA preflight fell back; not a valid paired CUDA experiment")
        sample_stage("asr_fingerprint_ready")
        begin=perf_counter()
        speech,path=transcriber.cached(output/"asr-cache",fixture,identity,duration,0,words=True)
        asr_s=perf_counter()-begin
        if transcriber.last_cache_hit or not speech or transcriber.engine.model.device!="cuda":
            raise RuntimeError("Expected nonempty uncached real CUDA ASR")
        first_hash=sha256(path.read_bytes()).hexdigest()
        sample_stage("asr_after_transcription")
        release_s=0.0
        release="retained"
        if kind=="unload":
            begin=perf_counter()
            release=prototype_release(transcriber)
            release_s=perf_counter()-begin
        sleep(.5)
        sample_stage("asr_after_idle")
        cached,cached_path=transcriber.cached(output/"asr-cache",fixture,identity,duration,0,words=True)
        assert cached_path==path and transcriber.last_cache_hit and cached==speech
        assert transcriber.fingerprint==fingerprint and transcriber.device=="cuda"
        if kind=="unload":
            assert "engine" not in transcriber.__dict__
        sample_stage("asr_after_cache_hit")
        prompt="Identify the dominant color of the synthetic image. Return exactly one color."
        schema={"type":"object","required":["answers"],"additionalProperties":False,
                "properties":{"answers":{"type":"array","minItems":1,"maxItems":1,
                                        "items":{"type":"object","required":["color"],"additionalProperties":False,
                                                 "properties":{"color":{"type":"string","enum":["red","green","blue"]}}}}}}
        with editor({"local_model":"4b","local_director":True},output,lambda *_a,**_k:None) as cfg:
            if cfg["_runtime_backend"]!="cuda":
                raise RuntimeError("4B unexpectedly used CPU fallback")
            sample_stage("4b_ready")
            client=LocalDirector(cfg["_port"],runtime_backend=cfg["_runtime_backend"],
                                 runtime_executable=cfg["_runtime_executable"])
            begin=perf_counter()
            answer=client.complete_structured_frames(prompt,schema,[image()],timeout=45)
            llm_s=perf_counter()-begin
            sample_stage("4b_after_request")
            if answer.status!="response_received" or answer.decision!={"answers":[{"color":"red"}]}:
                raise RuntimeError("The local schema smoke failed")
        sample_stage("4b_released")
        # Same actual legacy discovery/render entrypoint on the frozen ASR
        # sidecar. This verifies selection/render parity, not Story quality.
        result=process(fixture,output/"render-job",rights_ref="Authorized frozen IRL speech with generated visual",
                       transcript_path=path,render=True,limit=1,min_score=0,layout="fit")
        sample_stage("render_complete")
        if len(result["clips"])!=1:
            raise RuntimeError("Expected one real fixture render to compare")
        clip=result["clips"][0]
        records=json.loads(Path(result["candidate_ledger"]).read_text(encoding="utf-8"))["candidates"]
        selected=[{"candidate":r["candidate"],"decision":r["decision"]} for r in records]
        summary={"kind":kind,"fixture_sha":identity,"asr_fingerprint_sha256":json_hash(fingerprint),
                 "asr_cache_artifact_sha256":first_hash,"asr_segments_sha256":json_hash([asdict(x) for x in speech]),
                 "asr_segments":len(speech),"cache_hit_nonreloaded":transcriber.last_cache_hit,
                 "release":release,"release_seconds":release_s,"asr_seconds":asr_s,
                 "llm_request_s":llm_s,"llm_status":answer.status,"llm_decision":answer.decision,
                 "selection_sha256":json_hash(selected),"candidate_count":result["candidate_count"],
                 "preview_sha256":clip["artifact_sha256"]["preview"],"caption_sha256":clip["artifact_sha256"]["captions_srt"],
                 "visual_disposition":clip["visual_disposition"],"audio_mean_dbfs":clip["audio_mean_dbfs"],
                 "loudness":clip["loudness"],"stages":stages}
    finally:
        stop.set()
        thread.join(timeout=5)
    summary.update(samples=samples,peak_gpu_mib=max([x["used_mib"] for x in stages+samples]))
    (output/"result.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k!="samples"},indent=2))


def benchmark(output):
    if vram()[0]>256 or vram()[1]>5:
        raise RuntimeError("GPU appears busy")
    output.mkdir(parents=True,exist_ok=False)
    speech=ROOT.parent.parent/"r02-2-checkpoint"/"irl"/"source-listen.wav"
    fixture=output/"fixture.mkv"
    exec_checked(["ffmpeg","-v","error","-f","lavfi","-i","color=c=red:s=160x90:r=8:d=25",
                  "-ss","10","-i",str(speech),"-t","25","-c:v","libx264","-preset","ultrafast",
                  "-c:a","pcm_s16le","-ac","1","-ar","16000",str(fixture)],timeout=30)
    for kind in ("retain","unload"):
        result=subprocess.run([sys.executable,"-B","-m","tools.benchmark_asr_release","--arm",kind,
                               "--fixture",str(fixture),"--output",str(output/kind)],
                              timeout=120,check=True)
        sleep(1)
    one,two=[json.loads((output/k/"result.json").read_text(encoding="utf-8")) for k in ("retain","unload")]
    keys=("fixture_sha","asr_fingerprint_sha256","asr_cache_artifact_sha256","asr_segments_sha256",
          "llm_decision","selection_sha256","candidate_count","preview_sha256","caption_sha256",
          "visual_disposition","audio_mean_dbfs","loudness")
    mismatches=[k for k in keys if one[k]!=two[k]]
    comparison={"mismatches":mismatches,"retained_peak_mib":one["peak_gpu_mib"],"unloaded_peak_mib":two["peak_gpu_mib"],
                "peak_reduction_mib":one["peak_gpu_mib"]-two["peak_gpu_mib"]}
    (output/"comparison.json").write_text(json.dumps(comparison,indent=2),encoding="utf-8")
    print(json.dumps(comparison,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--arm",choices=("retain","unload"))
    p.add_argument("--fixture",type=Path)
    a=p.parse_args()
    output=a.output.resolve()
    if not output.is_relative_to(ROOT/"outputs") or output==ROOT/"outputs":
        p.error("Use a new ignored outputs path")
    if a.arm:
        arm(a.arm,a.fixture.resolve(),output)
    else:
        benchmark(output)
