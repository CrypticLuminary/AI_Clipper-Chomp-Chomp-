"""R40 geometry-only freeze. No tile generation/OCR until stock CPU job terminal."""
from pathlib import Path
import hashlib,json,shutil
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/"outputs/r39-real-ui-text-20261230";OUT=ROOT/"outputs/r40-multiscale-real-ocr-20261230"
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def check(p,m):
    if not p:raise ValueError(m)
def main():
    check(shutil.disk_usage(ROOT).free>=8*1024**3+20*1024**2,"disk floor")
    expected={"sealed-manifest.json":"ec49658f79132a1c9e90ae003b123a659c308272674faafe21671979f850081f",
              "source-first-target-text.json":"b8b627327d3921c9b2c17a605095e0470ded506ff59fbaf393bc64940ef289b4",
              "ocr-results.json":"ad67c59fcaae656a3b5c53a8d27fca4104e72c3d2d57d9365fea94fcfe803a97",
              "target-literal-matches.json":"53930df59843a358322174cb2f5ca849dbd6119bf1a00a31924fd97287005042"}
    for p,h in expected.items():check(sha(BASE/p)==h,"R39 frozen receipt changed")
    m=read(BASE/"sealed-manifest.json");r=read(BASE/"ocr-results.json");check(r["status"]=="complete" and r["frame_calls"]==40,"R39 incomplete")
    rows=[]
    for f in m["frames"]:
        check(sha(f["image_file"])==f["png_sha256"],"frozen original PNG changed")
        h,w,c=f["native_shape"];check(w%5==0 and h%5==0 and c==3,"unexpected image dims")
        tw,th=w*3//5,h*3//5
        tiles=[]
        for iy,y in enumerate((0,h-th)):
            for ix,x in enumerate((0,w-tw)):
                tiles.append({"id":f"T{iy*2+ix+1}","source_rect":[x,y,tw,th],"scale":2,"scaled_dimensions":[tw*2,th*2]})
        check(all(max(t["scaled_dimensions"])<=10000 for t in tiles),"engine dimensions cap")
        rows.append({**f,"tiles":tiles})
    check(len(rows)==40 and sum(len(r["tiles"]) for r in rows)==160,"unexpected fixed call cap")
    OUT.mkdir(exist_ok=False)
    manifest={"protocol":"R40 one deterministic 2x2 overlapping tile scale-aware real OCR pass vs existing exact R39 full-frame baseline",
       "script_sha256":sha(Path(__file__)),"ocr_script_sha256":sha(ROOT/"tools/r40_winrt_tiled_ocr.ps1"),"baseline_receipts":expected,
       "scales":"tile width/height 60% of source; x/y starts 0 and 40%, overlap 20% of full dimension; upscale uniformly 2x via fixed GDI+ high-quality bicubic/half pixel, no adaptive ROI label selection, no threshold/rotation/tuning",
       "engine":"same WinRT Windows.Media.Ocr.OcrEngine en-GB installed recognizer, no model/download/API",
       "frames":rows,"max_tile_calls":160,"max_loop_seconds":120,"one_temp_png_max_bytes":15*1024**2,
       "metric_plan":"prior independent R39 text target groups; within same frame, compare exact string and casefold/whitespace matches in any single OCR line/text result per tile vs existing full-frame alone, then union full+tiles (do not stitch fragments across tiles or frames). Duplicates count of matching tile occurrences and mapped bounding box overlap; false text/missing/ambiguous checked independently; target numeric hits localized to actual expected word/box, no global WER or semantic proof. Label-exposed retrospective diagnostic; no hand ROI crop; no generalization claim."}
    (OUT/"sealed-manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(json.dumps({"manifest_sha256":sha(OUT/"sealed-manifest.json"),"frames":len(rows),"tiles":160,"geometry":{str(x["native_shape"]):x["tiles"] for x in rows},"disk_free":shutil.disk_usage(ROOT).free}),flush=True)
if __name__=="__main__":main()

