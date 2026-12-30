"""Synthetic native video vs stills compatibility only. No selection policy edits."""
import base64, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from urllib.error import HTTPError
import cv2
import numpy as np
class Canvas:
    colors={"white":(255,255,255),"black":(0,0,0),"red":(0,0,255),"green":(0,128,0),"blue":(255,0,0)}
    def __init__(self):
        self.im=np.full((336,336,3),255,np.uint8)
    def rectangle(self,box,fill=None,outline=None,width=1):
        a,b=box[:2],box[2:]
        if fill: cv2.rectangle(self.im,a,b,self.colors[fill],-1)
        if outline: cv2.rectangle(self.im,a,b,self.colors[outline],width)
    def ellipse(self,box,fill=None,outline=None,width=1):
        x,y,X,Y=box; c=((x+X)//2,(y+Y)//2); ax=((X-x)//2,(Y-y)//2)
        if fill: cv2.ellipse(self.im,c,ax,0,0,360,self.colors[fill],-1)
        if outline: cv2.ellipse(self.im,c,ax,0,0,360,self.colors[outline],width)
    def line(self,box,fill,width):
        cv2.line(self.im,box[:2],box[2:],self.colors[fill],width)
    def save(self,path):
        assert cv2.imwrite(str(path),self.im)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.local_runtime import ROOT, PAIRS, editor
from chomp.story_provider import LocalDirector

CASES = [
 ("enter","enters_box"), ("leave","leaves_box"), ("rgb","red_green_blue"),
 ("bgr","blue_green_red"), ("pan","camera_pan"), ("static","no_change")]
FPS=4
N=8
PROMPT=("Observe the ordered visual sequence. Choose exactly the observed change, not a possible story: "
        "red ball enters the outlined box (enters_box), red ball leaves the outlined box (leaves_box), "
        "central square changes from red through green to blue (red_green_blue), "
        "central square changes from blue through green to red (blue_green_red), "
        "entire scene shifts together with no relative object movement (camera_pan), "
        "no visible change (no_change), or unknown. Return only a JSON object with label.")
SCHEMA={"type":"object","properties":{"label":{"type":"string","enum":[v for _,v in CASES]+["unknown"]}},
        "required":["label"],"additionalProperties":False}
OUT=ROOT/"outputs"/"native-video-smoke-20261230"
RUNTIME=ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj): p.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding="utf8")
def run(args): return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
def uri(p,m): return "data:"+m+";base64,"+base64.b64encode(p.read_bytes()).decode()
def frames(case,folder):
    folder.mkdir()
    for i in range(N):
        im=d=Canvas()
        if case in ("enter","leave"):
            d.rectangle((155,90,302,250),outline="black",width=5)
            k=i if case=="enter" else N-1-i
            x=[45,65,90,120,155,185,210,230][k]
            d.ellipse((x-18,150,x+18,186),fill="red",outline="black",width=2)
        elif case in ("rgb","bgr"):
            palette=["red"]*3+["green"]*2+["blue"]*3
            if case=="bgr": palette.reverse()
            d.rectangle((100,100,236,236),fill=palette[i],outline="black",width=4)
        else:
            x=i*10 if case=="pan" else 0
            d.rectangle((35+x,95,118+x,205),fill="green")
            d.ellipse((160+x,120,194+x,154),fill="red")
            d.line((20+x,260,240+x,260),fill="black",width=6)
            d.rectangle((214+x,40,242+x,75),fill="blue")
        im.save(folder/f"src-{i:02}.png")
    clip=folder/"video.mp4"
    run(["ffmpeg","-hide_banner","-loglevel","error","-framerate",str(FPS),"-i",str(folder/"src-%02d.png"),
         "-c:v","libx264","-crf","0","-pix_fmt","yuv420p","-an",str(clip)])
    run(["ffmpeg","-hide_banner","-loglevel","error","-i",str(clip),"-vf",f"fps={FPS}",
         "-start_number","0",str(folder/"decoded-%02d.png")])
    pics=sorted(folder.glob("decoded-*.png"))
    probe=json.loads(run(["ffprobe","-v","error","-select_streams","v:0","-show_frames",
        "-show_entries","frame=best_effort_timestamp_time","-of","json",str(clip)]).stdout)
    pts=[float(f["best_effort_timestamp_time"]) for f in probe["frames"]]
    assert len(pics)==N and pts==[i/FPS for i in range(N)]
    return clip,pics,{"video_sha256":sha(clip),"decoded_frame_sha256":[sha(p) for p in pics],"pts":pts}
def main():
    OUT.mkdir(exist_ok=False)
    start=time.monotonic()
    helptext=run([str(RUNTIME),"--help"]).stdout.decode(errors="replace")
    version=run([str(RUNTIME),"--version"])
    (OUT/"runtime-help.txt").write_text(helptext,encoding="utf8")
    (OUT/"runtime-version.txt").write_bytes(version.stdout+version.stderr)
    if not all(s in helptext for s in ("--video-fps","--video-ffmpeg-dir")):
        save(OUT/"summary.json",{"status":"unsupported_binary","calls":0}); return
    ffdir=str(Path(shutil.which("ffmpeg")).parent)
    os.environ.update(CHOMP_LLAMA_SERVER=str(RUNTIME),CHOMP_LLAMA_GPU_RUNTIME="1",
         LLAMA_ARG_VIDEO_FPS=str(FPS), LLAMA_ARG_VIDEO_TIMESTAMP_INTERVAL="250",
         LLAMA_ARG_VIDEO_FFMPEG_DIR=ffdir)
    data={}; meta={}
    for case,truth in CASES:
        clip,pics,m=frames(case,OUT/case); data[case]=(clip,pics); meta[case]=dict(m,truth=truth)
    order=[(case,arm) for i,(case,_) in enumerate(CASES) for arm in
           (("native","stills") if i%2==0 else ("stills","native"))]
    manifest={"cases":meta,"order":order,"model_sha256":PAIRS["4b"],"runtime_sha256":sha(RUNTIME),
         "fps":FPS,"frame_count":N,"timestamp_interval_ms":250,"prompt":PROMPT,"schema":SCHEMA,
         "seed":42,"temperature":0,"max_tokens":64,"cache_prompt":False,"max_calls":12,
         "gate":"First native request must succeed with runtime proof of native video decode and matching frame count; otherwise stop.",
         "scope":"Synthetic media only, local loopback, no API, no production changes."}
    save(OUT/"sealed-manifest.json",manifest)
    stages=[]; records=[]; status="not_started"
    try:
        with editor({"local_model":"4b","local_director":True},OUT,lambda stage,**d:stages.append(dict(stage=stage,**d))) as cfg:
            assert cfg["_runtime_backend"]=="cuda", "Refuse CPU fallback"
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
                p=OUT/f"{j:02}-{case}-{arm}-request.json"; save(p,body)
                rec=dict(case=case,arm=arm,request_sha256=sha(p),truth=meta[case]["truth"])
                offset=log.stat().st_size; t=time.monotonic()
                try:
                    reply=client.request("/v1/chat/completions",90,body)
                    rec["reply"]=reply
                    rec["label"]=json.loads(reply["choices"][0]["message"]["content"])["label"]
                    rec["correct"]=rec["label"]==rec["truth"]
                    rec["model_matches"]=reply.get("model")==identity["model"]
                except HTTPError as e:
                    rec["error"]=f"HTTP {e.code}: "+e.read().decode(errors="replace")
                except (ValueError,KeyError,IndexError,OSError) as e:
                    rec["error"]=str(e)
                rec["seconds"]=time.monotonic()-t
                time.sleep(.25)
                with log.open("rb") as f:
                    f.seek(offset); delta=f.read().decode(errors="replace")
                (OUT/f"{j:02}-{case}-{arm}-log.txt").write_text(delta,encoding="utf8")
                rec["native_log_lines"]=[line for line in delta.splitlines() if re.search(r'video|frame|ffmpeg',line,re.I)]
                records.append(rec); save(OUT/"responses.json",records)
                # Require an affirmative count-bearing native video decode log, not just request echo.
                if arm=="native":
                    proof=[line for line in rec["native_log_lines"] if re.search(r'(?i)(video|ffmpeg)',line)
                           and re.search(r'(?i)(?:\b8\s+frames?\b|frames?\s*[:=]\s*8\b)',line)
                           and not re.search(r'(?i)error|fail|unsupported',line)]
                    rec["native_count_proof"]=proof
                    save(OUT/"responses.json",records)
                    if not rec.get("model_matches") or not proof:
                        status="native_unsupported_or_unproven_stop"; break
                if rec.get("error") or not rec.get("model_matches"):
                    status="request_failed_stop"; break
            else: status="paired_smoke_completed"
    finally:
        save(OUT/"summary.json",{"status":status,"call_count":len(records),"stages":stages,"total_seconds":time.monotonic()-start,
          "scores":{arm:{"correct":sum(r.get("correct",False) for r in records if r["arm"]==arm),
                         "attempted":sum(r["arm"]==arm for r in records)} for arm in ("native","stills")}})
if __name__=="__main__": main()

