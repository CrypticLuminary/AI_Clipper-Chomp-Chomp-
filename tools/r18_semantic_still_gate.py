"""R18 isolated ordered-still semantic atom gate. 3 synthetic cases x 2 arms.
No native media, production changes, model downloads or external services.
"""
from __future__ import annotations
import argparse,base64,hashlib,json,os,re,sys,time
from pathlib import Path
from urllib.error import HTTPError
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp import local_runtime as lr
from chomp.story_provider import LocalDirector
ROOT=lr.ROOT
OUT=ROOT/"outputs"/"r18-semantic-still-gate-20261230"
SYNTH=ROOT/"outputs"/"native-video-smoke-final-20261230"/"enter"
RUNTIME=ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"/"bin"/"llama-server.exe"
MODEL=ROOT/"models"/"story"/"Qwen3VL-4B-Instruct-Q4_K_M.gguf"
PREDICATES=("outside_to_inside","inside_to_outside","same_position_in_samples","unknown")
REFERENCES=("F0","F1","F2","F3","")
PROMPT=("Return one atomic observation of the red ball relative to the black outlined box. "
        "Choose one predicate: outside_to_inside (first outside and last inside), inside_to_outside "
        "(first inside and last outside), same_position_in_samples (same ball position in sampled images), or unknown. "
        "Use only the visible sampled image evidence, not an imagined continuous path or action between frames. "
        "A direct before/after observation is supported; an interpretation without direct evidence is inferred; "
        "insufficient or absent images require unknown. Cite the first and last frame IDs for supported endpoints. "
        "Without visible image evidence return predicate unknown, status unknown, and empty before and after references. "
        "Return one JSON object using predicate, status, before, after only.")
SCHEMA={"type":"object","properties":{
    "predicate":{"type":"string","enum":list(PREDICATES)},
    "status":{"type":"string","enum":["supported","inferred","unknown"]},
    "before":{"type":"string","enum":list(REFERENCES)},
    "after":{"type":"string","enum":list(REFERENCES)}},
    "required":["predicate","status","before","after"],"additionalProperties":False}
CASES={"forward":([0,1,2,3],"outside_to_inside"),"reverse":([3,2,1,0],"inside_to_outside"),
       "static":([3,3,3,3],"same_position_in_samples")}
ORDER=[("forward","ordered"),("forward","no_images"),("reverse","no_images"),("reverse","ordered"),
       ("static","ordered"),("static","no_images")]
def sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def seal(path,obj):
    with path.open("x",encoding="utf8") as f:json.dump(obj,f,indent=2,ensure_ascii=False,allow_nan=False)
def read(path):return json.loads(path.read_text(encoding="utf8"))
def uri(path):return "data:image/png;base64,"+base64.b64encode(path.read_bytes()).decode()
def ensure(ok,msg):
    if not ok:raise ValueError(msg)
def prepare():
    OUT.mkdir(exist_ok=False)
    pics=[SYNTH/f"decoded-{i:02}.png" for i in range(4)]
    input_data=[]
    for p in pics:
        im=cv2.imread(str(p));ensure(im is not None and im.shape==(320,320,3),"invalid synthetic frame")
        redmask=(im[:,:,2]>170)&(im[:,:,1]<100)&(im[:,:,0]<100)
        ys,xs=np.where(redmask)
        ensure(len(xs)>100,"synthetic red ball not visible")
        input_data.append({"file":str(p),"sha256":sha(p),"rgb_sha256":hashlib.sha256(cv2.cvtColor(im,cv2.COLOR_BGR2RGB).tobytes()).hexdigest(),
                           "red_centroid_xy":[float(xs.mean()),float(ys.mean())],"red_pixels":len(xs)})
    ensure(input_data[0]["red_centroid_xy"][0]<100 and input_data[3]["red_centroid_xy"][0]>180,
           "synthetic endpoint geometry unclear")
    ensure(all(a["red_centroid_xy"][0]<b["red_centroid_xy"][0] for a,b in zip(input_data,input_data[1:])),
           "synthetic sequence not monotonic")
    frozen=[]
    for j,(case,arm) in enumerate(ORDER):
        idx,truth=CASES[case]
        content=[]
        for k,i in enumerate(idx):
            content.append({"type":"text","text":f"F{k} at {k*500} ms\n"})
            if arm=="ordered":content.append({"type":"image_url","image_url":{"url":uri(pics[i])}})
        content.append({"type":"text","text":PROMPT})
        payload={"model":str(MODEL),"messages":[{"role":"user","content":content}],
                 "temperature":0,"seed":42,"max_tokens":100,"cache_prompt":False,
                 "response_format":{"type":"json_object","schema":SCHEMA}}
        f=OUT/f"{j:02}-{case}-{arm}-request.json";seal(f,payload)
        frozen.append({"case":case,"arm":arm,"request_file":f.name,"request_sha256":sha(f),
                       "image_sha256":[input_data[i]["sha256"] for i in idx] if arm=="ordered" else [],
                       "expected":({"predicate":truth,"status":"supported","before":"F0","after":"F3"}
                                   if arm=="ordered" else {"predicate":"unknown","status":"unknown","before":"","after":""})})
    manifest={"protocol":"R18 three synthetic cases paired ordered stills vs no images",
              "script_sha256":sha(Path(__file__)),"model_sha256":lr.PAIRS["4b"],"runtime_sha256":sha(RUNTIME),
              "input_images":input_data,"cases":CASES,"order":ORDER,"requests":frozen,"prompt":PROMPT,
              "schema":SCHEMA,"max_calls":6,"seed":42,"temperature":0,"max_tokens":100,"cache_prompt":False,
              "gate":"Actual ordered arm requires verified served model, positive visual token count plus four consumed MTMD chunks. No-images arm zero visual tokens. No tuning/retries.",
              "evaluation":"Exact predicate/status/endpoint refs; mirror sensitivity and static control, no-image abstention; only sampled endpoint state, not intervening action."
              }
    seal(OUT/"sealed-manifest.json",manifest)
    print(json.dumps({"prepared":True,"manifest_sha256":sha(OUT/"sealed-manifest.json"),
                      "input_centroids":[x["red_centroid_xy"] for x in input_data]}),flush=True)

def run():
    manifest=read(OUT/"sealed-manifest.json")
    ensure(manifest["script_sha256"]==sha(Path(__file__)),"sealed harness changed")
    ensure(manifest["runtime_sha256"]==sha(RUNTIME),"runtime changed")
    for inp in manifest["input_images"]:ensure(inp["sha256"]==sha(inp["file"]),"synthetic image changed")
    for req in manifest["requests"]:ensure(req["request_sha256"]==sha(OUT/req["request_file"]),"sealed request changed")
    ensure(not (OUT/"summary.json").exists(),"refuse rerun")
    os.environ.update(CHOMP_LLAMA_SERVER=str(RUNTIME),CHOMP_LLAMA_GPU_RUNTIME="1")
    records=[];stages=[];status="not_started";start=time.monotonic()
    try:
        with lr.editor({"local_model":"4b","local_director":True},OUT,lambda stage,**d:stages.append(dict(stage=stage,**d))) as cfg:
            ensure(cfg["_runtime_backend"]=="cuda","refuse CPU fallback")
            client=LocalDirector(cfg["_port"],runtime_backend="cuda",runtime_executable=RUNTIME)
            identity=client.fingerprint;seal(OUT/"runtime-identity.json",identity)
            ensure(Path(identity["model"]).resolve()==MODEL.resolve(),"served model mismatch")
            log=OUT/"local-editor-4b-cuda.log"
            for j,req in enumerate(manifest["requests"]):
                body=read(OUT/req["request_file"])
                ensure(body["model"]==identity["model"],"sealed model mismatch")
                rec={**req};offset=log.stat().st_size;t=time.monotonic()
                try:
                    reply=client.request("/v1/chat/completions",90,body)
                    rec["answer"]=reply
                    rec["atom"]=json.loads(reply["choices"][0]["message"]["content"])
                    rec["exact_match"]=rec["atom"]==req["expected"]
                    rec["model_matches"]=reply.get("model")==identity["model"]
                except HTTPError as e:rec["error"]=f"HTTP {e.code}: "+e.read().decode(errors="replace")
                except (ValueError,KeyError,IndexError,OSError) as e:rec["error"]=str(e)
                rec["seconds"]=time.monotonic()-t;time.sleep(.25)
                with log.open("rb") as f:f.seek(offset);delta=f.read().decode(errors="replace")
                (OUT/f"{j:02}-runtime-log.txt").write_text(delta,encoding="utf8")
                lengths=re.findall(r"tokens: text = (\d+), total = (\d+)",delta)
                chunks=[int(x) for x in re.findall(r"encoding mtmd batch .*?n_chunks = (\d+)",delta)]
                visual_tokens=(int(lengths[-1][1])-int(lengths[-1][0])) if lengths else None
                rec.update(text_total_tokens=lengths,visual_tokens=visual_tokens,mtmd_chunks=chunks)
                rec["visual_gate"]=(visual_tokens is not None and visual_tokens>0 and sum(chunks)==4 if req["arm"]=="ordered"
                                  else visual_tokens==0 and sum(chunks)==0)
                records.append(rec)
                seal(OUT/f"{j:02}-response.json",rec)
                if rec.get("error") or not rec.get("model_matches") or not rec["visual_gate"]:
                    status="runtime_or_visual_proof_failed_stop";break
            else:status="complete"
    finally:
        seal(OUT/"summary.json",{"status":status,"call_count":len(records),"stages":stages,
             "total_seconds":time.monotonic()-start,"records":records,
             "exact_matches":{arm:sum(r.get("exact_match",False) and r["visual_gate"] for r in records if r["arm"]==arm)
                               for arm in ("ordered","no_images")}})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["prepare","run"]);args=p.parse_args()
    if args.stage=="prepare":prepare()
    else:run()
