"""Bounded local GPU smoke using the real Studio editor + LocalDirector.

Explicitly chooses a portable runtime for this Python process only. Existing
verified model files are reused. No downloads/API services, no default change.
Use --mode cpu, then --mode gpu separately when no other GPU job is active.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
from threading import Event, Thread
from time import perf_counter
import zlib

from chomp.local_runtime import editor, ROOT
from chomp.story_provider import LocalDirector


def image():
    def chunk(tag, data):
        return struct.pack(">I",len(data)) + tag + data + struct.pack(">I",zlib.crc32(tag+data))
    size = 224
    pixels = b"".join(b"\x00" + bytes((200, 20, 20))*size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB",size,size,8,2,0,0,0)) +
            chunk(b"IDAT",zlib.compress(pixels)) + chunk(b"IEND",b""))


def vram():
    data = subprocess.run(["nvidia-smi","--query-gpu=memory.used","--format=csv,noheader,nounits"],
                          capture_output=True, text=True, timeout=4, check=True,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return int(data.stdout.strip().splitlines()[0])


def run(mode, layers, size, output, opt_in=False):
    runtime = (ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
               if mode == "gpu" else ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe")
    assert runtime.is_file()
    os.environ["CHOMP_LLAMA_SERVER"] = str(runtime)
    if opt_in:
        assert mode == "gpu"
        os.environ["CHOMP_LLAMA_GPU_RUNTIME"] = "1"
        os.environ["CHOMP_LLAMA_CPU_SERVER"] = str(ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe")
        os.environ.pop("LLAMA_ARG_N_GPU_LAYERS", None)
    else:
        os.environ.pop("CHOMP_LLAMA_GPU_RUNTIME", None)
        os.environ["LLAMA_ARG_N_GPU_LAYERS"] = str(layers if mode=="gpu" else 0)
    # Exact Studio context remains 12,288 tokens. CPU mmproj is unchanged.
    os.environ["LLAMA_ARG_FIT_CTX"]="12288"
    os.environ.pop("LLAMA_ARG_DEVICE", None)
    output.mkdir(parents=True,exist_ok=False)
    prompt = "Identify the dominant color shown in this single synthetic image. Return exactly one answer using the permitted color value."
    schema = {"type":"object","required":["answers"],"additionalProperties":False,
              "properties":{"answers":{"type":"array","minItems":1,"maxItems":1,
                                      "items":{"type":"object","required":["color"],"additionalProperties":False,
                                               "properties":{"color":{"type":"string","enum":["red","green","blue"]}}}}}}
    picture = image()
    stages = []
    times = []
    start = perf_counter()
    stop = Event()
    samples = [vram()]

    def monitor():
        while not stop.wait(1):
            try: samples.append(vram())
            except (ValueError,subprocess.SubprocessError): break

    thread = Thread(target=monitor, daemon=True)
    thread.start()
    calls = []
    try:
        with editor({"local_model":size,"local_director":True},output,
                    lambda stage,**data: stages.append({"at_s":perf_counter()-start,"stage":stage,**data})) as cfg:
            ready = perf_counter()-start
            actual_backend = cfg.get("_runtime_backend")
            if opt_in and actual_backend != "cuda":
                raise RuntimeError("Opt-in startup fell back to CPU; not a verified GPU result")
            client = LocalDirector(cfg["_port"])
            for _ in range(2):
                before=perf_counter()
                result=client.complete_structured_frames(prompt,schema,[picture],timeout=110)
                times.append(perf_counter()-before)
                calls.append({"status":result.status,"decision":result.decision,"usage":result.usage})
                if result.status != "response_received":
                    break
    finally:
        stop.set()
        thread.join(timeout=5)
    record = {"mode":mode,"model":size,"opt_in":opt_in,"actual_backend":actual_backend,
              "requested_gpu_layers":layers if mode=="gpu" else 0,
              "ctx":12288,"mmproj":"CPU unchanged","runtime":str(runtime),"image_sha256":sha256(picture).hexdigest(),
              "cold_ready_s":ready,"request_wall_s":times,"calls":calls,"stages":stages,
              "baseline_vram_mib":samples[0],"peak_sampled_total_vram_mib":max(samples),
              "vram_samples":samples,"note":"Two identical requests; second may use server prompt cache. GPU VRAM is device-wide sampled."}
    (output/"smoke.json").write_text(json.dumps(record,indent=2),encoding="utf-8")
    print(json.dumps(record,indent=2))
    if not all(c["status"]=="response_received" and c["decision"]=={"answers":[{"color":"red"}]} for c in calls) or len(calls)!=2:
        raise SystemExit("Smoke did not produce two correct responses")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=["cpu","gpu"],required=True)
    parser.add_argument("--layers",default="all")
    parser.add_argument("--size",choices=["4b","9b"],default="4b")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--opt-in",action="store_true",help="exercise the verified GPU launcher routing")
    args=parser.parse_args()
    if args.mode=="gpu" and args.size=="9b" and not args.layers.isdecimal():
        parser.error("9B on 6 GB VRAM requires explicit partial layer count")
    run(args.mode,args.layers,args.size,args.output,args.opt_in)
