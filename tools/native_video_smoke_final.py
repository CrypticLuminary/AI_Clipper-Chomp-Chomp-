"""Corrected synthetic video compatibility/format comparison: same 4 actual observations."""
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import cv2
import numpy as np
from urllib.error import HTTPError
import native_video_smoke as prior
from chomp import local_runtime as lr
from chomp.story_provider import LocalDirector

ROOT=prior.ROOT; OUT=ROOT/"outputs"/"native-video-smoke-final-20261230"
STOCK=prior.OUT; RUNTIME=prior.RUNTIME; CASES=prior.CASES
FPS=2; N=4; WIDTH=HEIGHT=320; FRAME_BYTES=WIDTH*HEIGHT*3; SAMPLE=(0,3,4,7)
PROMPT=prior.PROMPT; SCHEMA=prior.SCHEMA
def sha_bytes(b): return hashlib.sha256(b).hexdigest()
sha=prior.sha; save=prior.save; uri=prior.uri
def run(args, **kwargs): return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kwargs)
def prep(case,ffmpeg,ffprobe):
    folder=OUT/case; folder.mkdir()
    for i,src_idx in enumerate(SAMPLE):
        shutil.copyfile(STOCK/case/f"src-{src_idx:02}.png",folder/f"src-{i:02}.png")
    clip=folder/"video.mp4"
    run([ffmpeg,"-hide_banner","-loglevel","error","-framerate",str(FPS),"-i",str(folder/"src-%02d.png"),
         "-vf","scale=320:320:flags=bicubic","-c:v","libx264","-crf","0","-pix_fmt","yuv420p","-an",str(clip)])
    raw_args=["-nostdin","-read_ahead_limit","-1","-i","cache:pipe:0","-f","rawvideo","-pix_fmt","rgb24","pipe:1","-loglevel","error"]
    raw=run([ffmpeg,*raw_args],input=clip.read_bytes()).stdout
    assert len(raw)==FRAME_BYTES*N
    pics=[]; pixels=[]
    for i in range(N):
        chunk=raw[i*FRAME_BYTES:(i+1)*FRAME_BYTES]; pixels.append(sha_bytes(chunk))
        arr=np.frombuffer(chunk,dtype=np.uint8).reshape(HEIGHT,WIDTH,3)
        p=folder/f"decoded-{i:02}.png"
        assert cv2.imwrite(str(p),cv2.cvtColor(arr,cv2.COLOR_RGB2BGR))
        assert sha_bytes(cv2.cvtColor(cv2.imread(str(p)),cv2.COLOR_BGR2RGB).tobytes())==pixels[-1]
        pics.append(p)
    pts=[float(f["best_effort_timestamp_time"]) for f in json.loads(run([
          ffprobe,"-v","error","-select_streams","v:0","-show_frames","-show_entries",
          "frame=best_effort_timestamp_time","-of","json",str(clip)]).stdout)["frames"]]
    assert pts==[0,0.5,1,1.5]
    return clip,pics,{"video_sha256":sha(clip),"png_sha256":[sha(p) for p in pics],"rgb24_sha256":pixels,
                      "native_raw_sha256":sha_bytes(raw),"pts_seconds":pts,"expected_native_indices":[0,1,2,3],
                      "native_ffmpeg_args":raw_args}
def verify_native(rec,delta,meta,trace):
    hits=re.findall(r"read_next_frame: frame (\d+) read OK",delta)
    config=re.findall(r"configure: (\d+)x(\d+) fps=([0-9.]+) duration=([0-9.]+)s n_frames=(\d+) target_frames=(\d+)",delta)
    # Exact actual decoder stdout bytes from same source SHA, not assumed sampling.
    candidates=list(trace.glob(meta["video_sha256"]+"-ffmpeg-*.stdout"))
    proof={"read_indices":hits,"config":config,"raw_receipts":[str(p.name) for p in candidates]}
    if len(candidates)==1:
        p=candidates[0]; raw=p.read_bytes(); args=p.with_suffix(".txt").read_text().splitlines()
        proof.update(raw_sha256=sha_bytes(raw),raw_byte_count=len(raw),
                     rgb24_sha256=[sha_bytes(raw[i*FRAME_BYTES:(i+1)*FRAME_BYTES]) for i in range(N)],
                     args_match=args[:len(meta["native_ffmpeg_args"])]==meta["native_ffmpeg_args"])
    proof["matches"]=(hits==list(map(str,range(N))) and bool(config)
                      and tuple(config[0])==("320","320","2.00","2.00","4","4")
                      and proof.get("args_match")==True
                      and proof.get("raw_byte_count")==FRAME_BYTES*N
                      and proof.get("rgb24_sha256")==meta["rgb24_sha256"]
                      and proof.get("raw_sha256")==meta["native_raw_sha256"])
    return proof
def main():
    OUT.mkdir(exist_ok=False); start=time.monotonic()
    trace=OUT/"decoder-traces"; trace.mkdir(); wrappers=OUT/"decoder-bin"; wrappers.mkdir()
    ffmpeg=shutil.which("ffmpeg"); ffprobe=shutil.which("ffprobe")
    compiler=Path(os.environ["WINDIR"])/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe"
    wrapper_source=ROOT/"tools"/"native_video_trace_media_final.cs"
    run([str(compiler),"/nologo","/target:exe","/out:"+str(wrappers/"ffmpeg.exe"),str(wrapper_source)])
    shutil.copyfile(ffprobe,wrappers/"ffprobe.exe")
    assert sha(Path(ffprobe))==sha(wrappers/"ffprobe.exe")
    data={}; meta={}
    for case,truth in CASES:
        clip,pics,m=prep(case,ffmpeg,ffprobe); data[case]=clip,pics; meta[case]=dict(m,truth=truth)
    # Each reversed pair uses same source states in inverse order. Original fixed
    # 4-frame subset preserves the center transition and both endpoints.
    order=[(case,arm) for i,(case,_) in enumerate(CASES) for arm in
           (("native","stills") if i%2==0 else ("stills","native"))]
    order=order[:10]+[("static","native")] # remaining 11 calls, final control unpaired
    manifest={"protocol":"corrected native 2fps, 4 decoded matched RGB observations",
        "first_smoke_manifest_sha":sha(STOCK/"sealed-manifest.json"),"first_smoke_unchanged":True,"corrected_stopped_manifest_sha":sha(ROOT/"outputs"/"native-video-smoke-corrected-20261230"/"sealed-manifest.json"),
        "source_frame_indices":SAMPLE,"source_dimensions":[WIDTH,HEIGHT],"cases":meta,"order":order,
        "model_sha256":lr.PAIRS["4b"],"runtime_sha256":sha(RUNTIME),"runtime_dll_sha256":{n:sha(RUNTIME.parent/n) for n in ("mtmd.dll","llama-server-impl.dll")},
        "ffmpeg_sha256":sha(Path(ffmpeg)),"ffprobe_sha256":sha(Path(ffprobe)),"wrapper_source_sha256":sha(wrapper_source),
        "wrapper_exe_sha256":sha(wrappers/"ffmpeg.exe"),"direct_ffprobe_copy_sha256":sha(wrappers/"ffprobe.exe"),"child_cwd":str(trace),"unpaired_static_native_only":True,"harness_sha256":sha(Path(__file__)),
        "fps":FPS,"frame_count":N,"prompt":PROMPT,"schema":SCHEMA,"seed":42,"temperature":0,"max_tokens":64,
        "cache_prompt":False,"max_calls":11,"debug_verbosity":5,
        "gate":"Native read indices 0..3, configure 320x320 2.00fps 4 source/target, exact traced decoder command and raw RGB byte/hash equality with sealed still inputs. Stop at any native failure; score only fully verified pairs.",
        "latency_limitation":"Synthetic tracing wrapper buffers bytes before forwarding; request wall includes overhead, compare server timings separately."}
    save(OUT/"sealed-manifest.json",manifest)
    # Isolated runtime invocation only; unchanged production function on disk.
    original=lr.command
    def debug_command(*args,**kwargs):
        result=original(*args,**kwargs); result[result.index("--log-verbosity")+1]="5"; return result
    lr.command=debug_command
    os.environ.update(CHOMP_LLAMA_SERVER=str(RUNTIME),CHOMP_LLAMA_GPU_RUNTIME="1",
        LLAMA_ARG_VIDEO_FPS="2",LLAMA_ARG_VIDEO_FFMPEG_DIR=str(wrappers),
        CHOMP_TRACE_REAL_FFMPEG=ffmpeg,CHOMP_TRACE_REAL_FFPROBE=ffprobe,CHOMP_TRACE_DIR=str(trace))
    stages=[];records=[];status="not_started"
    old_cwd=Path.cwd();os.chdir(trace)
    probe_args=["-v","quiet","-show_entries","stream=width,height,sample_aspect_ratio,r_frame_rate,nb_frames,duration,start_time:stream_side_data=rotation","-select_streams","v:0","-of","default=noprint_wrappers=1","-read_ahead_limit","-1","cache:pipe:0"]
    test_input=data["enter"][0].read_bytes()
    a=run([ffprobe,*probe_args],input=test_input).stdout; b=run([str(wrappers/"ffprobe.exe"),*probe_args],input=test_input).stdout
    assert a==b and b"nb_frames=4" in b
    # Preflight exact trace in separate folder, not native result receipts.
    pre=OUT/"wrapper-preflight";pre.mkdir();os.environ["CHOMP_TRACE_DIR"]=str(pre)
    raw=run([str(wrappers/"ffmpeg.exe"),*meta["enter"]["native_ffmpeg_args"]],input=test_input).stdout
    assert sha_bytes(raw)==meta["enter"]["native_raw_sha256"] and len(raw)==FRAME_BYTES*N
    save(OUT/"preflight.json",{"probe_stdout_sha":sha_bytes(a),"raw_sha":sha_bytes(raw),"bytes":len(raw),"status":"passed"})
    os.environ["CHOMP_TRACE_DIR"]=str(trace)
    try:
        with lr.editor({"local_model":"4b","local_director":True},OUT,lambda stage,**d:stages.append(dict(stage=stage,**d))) as cfg:
            assert cfg["_runtime_backend"]=="cuda","Refuse CPU fallback"
            client=LocalDirector(cfg["_port"],runtime_backend="cuda",runtime_executable=RUNTIME)
            identity=client.fingerprint; save(OUT/"runtime-identity.json",identity)
            assert Path(identity["model"]).name=="Qwen3VL-4B-Instruct-Q4_K_M.gguf"
            log=OUT/"local-editor-4b-cuda.log"
            for j,(case,arm) in enumerate(order):
                clip,pics=data[case]
                parts=([{"type":"input_video","input_video":{"data":uri(clip,"video/mp4")}}] if arm=="native"
                       else [{"type":"image_url","image_url":{"url":uri(p,"image/png")}} for p in pics])
                parts.append({"type":"text","text":PROMPT})
                body={"model":identity["model"],"messages":[{"role":"user","content":parts}],
                      "temperature":0,"seed":42,"max_tokens":64,"cache_prompt":False,
                      "response_format":{"type":"json_object","schema":SCHEMA}}
                p=OUT/f"{j:02}-{case}-{arm}-request.json";save(p,body)
                rec=dict(case=case,arm=arm,truth=meta[case]["truth"],request_sha256=sha(p))
                offset=log.stat().st_size;t=time.monotonic()
                try:
                    reply=client.request("/v1/chat/completions",90,body)
                    rec["reply"]=reply
                    rec["label"]=json.loads(reply["choices"][0]["message"]["content"])["label"]
                    rec["correct"]=rec["label"]==rec["truth"]
                    rec["model_matches"]=reply.get("model")==identity["model"]
                except HTTPError as e: rec["error"]=f"HTTP {e.code}: "+e.read().decode(errors="replace")
                except (ValueError,KeyError,IndexError,OSError) as e: rec["error"]=str(e)
                rec["seconds"]=time.monotonic()-t;time.sleep(.25)
                with log.open("rb") as f: f.seek(offset);delta=f.read().decode(errors="replace")
                (OUT/f"{j:02}-{case}-{arm}-log.txt").write_text(delta,encoding="utf8")
                if arm=="native": rec["native_proof"]=verify_native(rec,delta,meta[case],trace)
                records.append(rec);save(OUT/"responses.json",records)
                if rec.get("error") or not rec.get("model_matches"):
                    status="request_failed_stop";break
                if arm=="native" and not rec["native_proof"]["matches"]:
                    status="native_identity_unproven_stop";break
            else: status="paired_smoke_completed"
    finally:
        lr.command=original
        os.chdir(old_cwd)
        validated=[case for case,_ in CASES if
                   any(r["case"]==case and r["arm"]=="native" and r.get("native_proof",{}).get("matches") and r.get("model_matches") for r in records)
                   and any(r["case"]==case and r["arm"]=="stills" and r.get("model_matches") for r in records)]
        save(OUT/"summary.json",{"status":status,"call_count":len(records),"validated_pairs":validated,"stages":stages,
            "total_seconds":time.monotonic()-start,"scores":{arm:{"correct":sum(r.get("correct",False) for r in records if r["arm"]==arm and r["case"] in validated),
             "paired":len(validated)} for arm in ("native","stills")}})
if __name__=="__main__":main()

