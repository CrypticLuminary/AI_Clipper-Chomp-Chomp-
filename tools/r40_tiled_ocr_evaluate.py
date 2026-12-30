"""R40 exact same R39 targeted phrase checks on frozen tile OCR outputs.
Mechanical within-result phrase candidates only; source-witness review required for localization.
"""
from pathlib import Path
import json,hashlib,re,statistics
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/"outputs/r39-real-ui-text-20261230";OUT=ROOT/"outputs/r40-multiscale-real-ocr-20261230"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def norm(s):return " ".join(s.split())
def match(text,lines,target):
    if target=="Swallow":return any(x==target for x in lines),any(x.casefold()==target.casefold() for x in lines)
    if target in ("50","x200"):
        pat=r"(?<![\w])"+re.escape(target)+r"(?![\w])"
        return bool(re.search(pat,text)),bool(re.search(pat,text,re.I))
    return norm(target) in text,norm(target).casefold() in text.casefold()
def boxes(row,target):
    """Nearby matching literal word boxes; no fabricated phrase stitching."""
    out=[];tk=norm(target).casefold()
    for ln in row["lines"]:
        text=norm(ln["text"]);ex,fold=match(text,[text],target)
        if fold:
            wr=ln["words"]
            if target in ("50","x200","Swallow"):
                wr=[w for w in wr if norm(w["text"]).casefold()==tk]
            if wr:
                out.append({"line":ln["text"],"word_source_rects":[{"text":w["text"],"source_rect":w["source_rect"]} for w in wr]})
    return out
def iou(a,b):
    x=max(a[0],b[0]);y=max(a[1],b[1]);w=max(0,min(a[0]+a[2],b[0]+b[2])-x);h=max(0,min(a[1]+a[3],b[1]+b[3])-y)
    inter=w*h;union=a[2]*a[3]+b[2]*b[3]-inter
    return inter/union if union>0 else 0
def duplicate_pairs(by):
    result=[]
    for id,tiles in by.items():
        words=[(tid,w) for tid,row in tiles.items() for l in row["lines"] for w in l["words"] if norm(w["text"])]
        pairs=0
        for i,(u,a) in enumerate(words):
            for v,b in words[i+1:]:
                if u!=v and norm(a["text"]).casefold()==norm(b["text"]).casefold() and iou(a["source_rect"],b["source_rect"])>=.5:pairs+=1
        result.append({"id":id,"word_count_across_tiles":len(words),"duplicate_cross_tile_same_text_iou_ge_0_5_pairs":pairs})
    return result
def main():
    m=read(OUT/"sealed-manifest.json");s=read(OUT/"ocr-results.json")
    assert s["status"]=="complete" and s["actual_calls"]==s["completed_results"]==160 and sha(OUT/"sealed-manifest.json")==s["manifest_sha256"]
    for p,h in m["baseline_receipts"].items():assert sha(BASE/p)==h
    by={}
    for r in s["records"]:
        by.setdefault(r["id"],{})[r["tile_id"]]=r
    assert len(by)==40 and all(len(v)==4 for v in by.values())
    for f in m["frames"]:
        for t in f["tiles"]:
            r=by[f["id"]][t["id"]]
            assert r["source_pts"]==f["source_pts"] and r["input_png_sha256"]==f["png_sha256"] and r["source_rect"]==t["source_rect"] and r["decoded_dimensions"]==t["scaled_dimensions"]
    base=read(BASE/"target-literal-matches.json");groups=[]
    for g in base["target_groups"]:
        t=g["target"];frames=[]
        for id in g["reference_ids"]:
            hits=[]
            for tid,r in by[id].items():
                ex,fold=match(norm(r["text"]),[norm(x["text"]) for x in r["lines"]],t)
                if ex or fold:hits.append({"tile_id":tid,"strict":ex,"casefold":fold,"matching_line_boxes":boxes(r,t)})
            frames.append({"id":id,"baseline_exact":id in g["strict_exact_ids"],"baseline_casefold":id in g["casefold_whitespace_ids"],
               "tile_exact":any(x["strict"] for x in hits),"tile_casefold":any(x["casefold"] for x in hits),"hits":hits})
        groups.append({"source":g["source"],"target":t,"reference_count":g["reference_count"],"baseline_exact":sum(x["baseline_exact"] for x in frames),
            "baseline_casefold":sum(x["baseline_casefold"] for x in frames),"tile_exact":sum(x["tile_exact"] for x in frames),
            "tile_casefold":sum(x["tile_casefold"] for x in frames),"union_exact":sum(x["baseline_exact"] or x["tile_exact"] for x in frames),
            "union_casefold":sum(x["baseline_casefold"] or x["tile_casefold"] for x in frames),
            "new_casefold_frame_ids":[x["id"] for x in frames if x["tile_casefold"] and not x["baseline_casefold"]],
            "duplicate_frame_matches":sum(sum(x["casefold"] for x in row["hits"])>1 for row in frames),"frames":frames})
    result={"manifest_sha256":sha(OUT/"sealed-manifest.json"),"raw_ocr_sha256":sha(OUT/"ocr-results.json"),
        "baseline_match_sha256":sha(BASE/"target-literal-matches.json"),"note":"Exact/casefold mechanical candidates, do not equate substring with same source field; independent box/source adjudication required, no cross-tile stitching. Duplicate_frame_matches counts >1 tile match for same literal and source frame (not proof same occurrence).",
        "groups":groups,"spatial_duplicate_pairs":duplicate_pairs(by),"timing":{"loop_seconds":s["total_seconds"],"sum_tile_elapsed":sum(x["elapsed_seconds"] for x in s["records"]),
        "sum_render_seconds":sum(x["tile_render_seconds"] for x in s["records"]),"mean_tile_seconds":statistics.mean(x["elapsed_seconds"] for x in s["records"])}}
    (OUT/"target-match-candidates.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    for x in groups:print(x["target"],x["reference_count"],"base",x["baseline_casefold"],"tile",x["tile_casefold"],"union",x["union_casefold"],"new",x["new_casefold_frame_ids"],"dups",x["duplicate_frame_matches"])
if __name__=="__main__":main()

