"""Preregistered R05 temporal-change packet observation experiment.

No model, ranking, or production code changes. The default command only
prints constants. Real media execution is explicit and must wait for the
supervisor's active Studio test to finish. Evaluation must follow manifest
freeze and never drives sample timestamps.
"""
from hashlib import sha256
from itertools import combinations
import argparse
import json
from math import ceil
from pathlib import Path
from time import perf_counter

import numpy as np

FROZEN_MANIFEST_SHA = "2deb74ae974bfd366a6334542cbb9dfa87ada467f21a159441859abb8d557df8"
POLICY = {
    "version": "r05-luma-excess-acceleration-1",
    "coarse_period_ms": 500,
    "fine_period_ms": 125,
    "fine_radius_ms": 1000,
    "baseline_radius_ms": 2000,
    "min_baseline_samples": 3,
    "exclude_neighbor_diff_indices": 1,
    "mad_scale": 1.4826,
    "noise_floor": 1 / 255,
    "duplicate_guard_ms": 750,
    "luma_size": [64, 36],
    "visual_duplicate_mae": 0.02,
    "frames_per_packet": 4,
    "keep": "exact anchor, 10%, 90% frozen stills; replace only 70% still",
    "score": "max(0, luma_diff - median) / max(1.4826*MAD,1/255) + max(0,luma_diff-previous_diff) / denominator",
    "selection": "one best coarse center then one fine sample; tie earliest; fallback original if no valid distinct frame",
    "labels": "only after immutable variant manifest freeze; never choose timestamps by label",
}


def ranked_times(frames, start, period, retained=()):
    """Rank frame-difference endpoint times, not verified presented frame PTS."""
    if frames.ndim != 3 or frames.shape[1:] != (36, 64) or frames.dtype != np.uint8:
        raise ValueError("Expected uint8 grayscale samples at 64x36")
    differences = np.abs(np.diff(frames.astype(np.int16), axis=0)).mean(axis=(1, 2)) / 255
    radius = ceil(POLICY["baseline_radius_ms"] / period)
    candidates = []
    for i, value in enumerate(differences):
        if i == 0:
            continue
        baseline = [d for j, d in enumerate(differences)
                    if abs(j - i) <= radius and abs(j - i) > POLICY["exclude_neighbor_diff_indices"]]
        if len(baseline) < POLICY["min_baseline_samples"]:
            continue
        median = np.median(baseline)
        mad = np.median(np.abs(np.asarray(baseline) - median))
        denominator = max(POLICY["mad_scale"] * mad, POLICY["noise_floor"])
        score = (max(0., value - median) + max(0., value - differences[i-1])) / denominator
        at = start + (i + 1) * period
        if score > 0 and all(abs(at - t) >= POLICY["duplicate_guard_ms"] for t in retained):
            candidates.append((float(score), at))
    return sorted(candidates, key=lambda x: (-x[0], x[1]))


def sample_gray(source, start, end, period):
    from chomp.media import exec_checked
    if not 0 <= start < end or end - start > 45_000:
        raise ValueError("Unbounded observation window")
    result = exec_checked(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-ss", f"{start/1000:.3f}",
                           "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn",
                           "-filter_threads", "1", "-vf",
                           f"fps=1000/{period}:start_time=0:round=up,scale=64:36:flags=area,format=gray",
                           "-t", f"{(end-start)/1000:.3f}", "-frames:v", str(ceil((end-start)/period)),
                           "-pix_fmt", "gray", "-threads:v", "1", "-f", "rawvideo", "pipe:1"],
                          binary=True, timeout=120)
    if not result.stdout or len(result.stdout) % (64 * 36):
        raise ValueError("Incomplete grayscale samples")
    frames = np.frombuffer(result.stdout, dtype=np.uint8).reshape(-1, 36, 64)
    return frames[:ceil((end-start)/period)]


def gray_candidate(source, start, end, retained):
    """Only source-derived features; no label or human annotation access."""
    before = perf_counter()
    coarse = sample_gray(source, start, end, POLICY["coarse_period_ms"])
    ranks = ranked_times(coarse, start, POLICY["coarse_period_ms"], retained)
    fine_count = 0
    coarse_time = fine_time = None
    coarse_score = fine_score = None
    if ranks:
        coarse_score, coarse_time = ranks[0]
        a = max(start, coarse_time - POLICY["fine_radius_ms"])
        b = min(end, coarse_time + POLICY["fine_radius_ms"])
        fine = sample_gray(source, a, b, POLICY["fine_period_ms"])
        fine_count = len(fine)
        ranks = ranked_times(fine, a, POLICY["fine_period_ms"], retained)
        if ranks:
            fine_score, fine_time = ranks[0]
    return {"coarse_samples":len(coarse), "fine_samples":fine_count,
            "coarse_center_ms":coarse_time, "coarse_score":coarse_score,
            "fine_request_ms":fine_time, "fine_score":fine_score,
            "search_seconds":perf_counter()-before}


def bounded_still(source, requested, end):
    import cv2
    from chomp.director.evidence import extract_frame
    png, actual, _, _ = extract_frame(source, requested)
    if not requested <= actual < end:
        raise ValueError("No presented frame inside context")
    frame = cv2.imdecode(np.frombuffer(png,dtype=np.uint8),cv2.IMREAD_COLOR)
    h,w=frame.shape[:2]
    if max(h,w)>640:
        factor=640/max(h,w)
        frame=cv2.resize(frame,(round(w*factor),round(h*factor)),interpolation=cv2.INTER_AREA)
    for quality in (85,75,60,45):
        ok,pixels=cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,quality])
        if ok and 0 < pixels.nbytes <= 256*1024:
            return actual,pixels.tobytes()
    raise ValueError("Frame exceeds existing still budget")


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def materialize(stock, checkpoint_parent, output):
    """Execute ONLY after active media benchmark finishes; no labels loaded."""
    from chomp.artifacts import source_identity
    from chomp.director.provider_pilot import Observation, plan_review
    if digest(stock.read_bytes()) != FROZEN_MANIFEST_SHA:
        raise ValueError("Frozen packet manifest changed")
    frozen = read(stock)
    if len(frozen["packets"]) != 8:
        raise ValueError("Frozen packet count changed")
    roots={"gta":checkpoint_parent/"r02-1-checkpoint",
           "irl":checkpoint_parent/"r02-2-checkpoint"/"irl"}
    sources={}
    for fixture,folder in roots.items():
        source=folder/"fixture.mp4"
        if source_identity(source)!=read(folder/"stock-trace.json")["identity"]["source_id"]:
            raise ValueError("Frozen source identity mismatch")
        sources[fixture]=source
    allowed = Path(__file__).resolve().parents[1] / "outputs"
    if not output.resolve().is_relative_to(allowed) or output.resolve() == allowed:
        raise ValueError("Variant output must be a new child of the ignored project outputs directory")
    output.mkdir(parents=True,exist_ok=False)
    variants=[]
    for case in frozen["packets"]:
        start,end=case["start_ms"],case["end_ms"]
        quantile=start+round((end-start)*7/10)
        frames=[o for o in case["observations"] if "image_path" in o]
        if len(frames)!=POLICY["frames_per_packet"]:
            raise ValueError("Unexpected stock still count")
        (replace,) = [o for o in frames if o["requested_ms"]==quantile]
        if replace["evidence_id"]==case["anchor_id"]:
            raise ValueError("The nomination anchor must never be replaced")
        retained=[o["start_ms"] for o in frames if o is not replace]
        originals={}
        for frame in frames:
            data=(stock.parent/frame["image_path"]).read_bytes()
            if digest(data)!=frame["sha256"]:
                raise ValueError("Stock frame bytes changed")
            originals[frame["evidence_id"]]=data
        source=sources[case["fixture"]]
        audit=gray_candidate(source,start,end,retained)
        requested=audit["fine_request_ms"]
        audit["replacement_of"]=replace["evidence_id"]
        audit["stock_replaced_ms"]=replace["start_ms"]
        audit["replaced"]=False
        selected=None
        extraction=perf_counter()
        if requested is not None:
            try:
                actual,pixels=bounded_still(source,requested,end)
                if (all(abs(actual-t)>=POLICY["duplicate_guard_ms"] for t in retained)
                        and actual!=replace["start_ms"]):
                    selected={**replace,"requested_ms":requested,"start_ms":actual,"end_ms":actual+1,
                              "sha256":digest(pixels),"image_bytes":len(pixels)}
                    originals[replace["evidence_id"]]=pixels
                    audit.update(replaced=True,actual_ms=actual)
            except (OSError,RuntimeError,ValueError) as exc:
                audit["fallback_reason"]=type(exc).__name__
        audit["new_still_extraction_seconds"]=perf_counter()-extraction
        observations=[]
        for old in case["observations"]:
            o=selected if old is replace and selected is not None else dict(old)
            if "image_path" in o:
                path=output/o["image_path"]
                if path.resolve().parent!=output.resolve():
                    raise ValueError("Unexpected image path")
                with path.open("xb") as f:
                    f.write(originals[o["evidence_id"]])
            observations.append(o)
        observations.sort(key=lambda o:(o["start_ms"],o["evidence_id"]))
        values=tuple(Observation(o["evidence_id"],o["start_ms"],o["end_ms"],text=o.get("text",""),
                                 image=originals[o["evidence_id"]] if "image_path" in o else None)
                     for o in observations)
        plan=plan_review("muse-ember-1.1",values,start_ms=start,end_ms=end,anchor_id=case["anchor_id"])
        variants.append({**case,"stock_packet_sha256":case["packet_sha256"],"observations":observations,
                         "packet_sha256":plan.packet_sha256,"temporal_change_audit":audit})
    result={"schema_version":"chomp-r05-visual-probe/1","frozen_manifest_sha256":FROZEN_MANIFEST_SHA,
            "policy":POLICY,"packets":variants}
    dest=output/"manifest.json"
    with dest.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,ensure_ascii=False)
    with (output/"freeze.json").open("x",encoding="utf-8") as f:
        json.dump({"manifest_sha256":digest(dest.read_bytes())},f,indent=2)
    return dest


def timing_metrics(manifest, fixtures):
    import cv2
    data=read(manifest)
    by_fixture={k:[] for k in fixtures}
    negative=0
    core={}
    for case in data["packets"]:
        fixture=case["fixture"]
        events=fixtures[fixture]
        for o in case["observations"]:
            if "image_path" not in o:
                continue
            at=o["start_ms"]
            raw=(manifest.parent/o["image_path"]).read_bytes()
            assert digest(raw)==o["sha256"]
            image=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
            image=cv2.resize(image,(64,36),interpolation=cv2.INTER_AREA).astype(np.int16)
            by_fixture[fixture].append((at,image))
            for e in events:
                if e["label"]=="positive":
                    a,b=e["core_ms"]
                    core.setdefault(f"{fixture}:{e['id']}",[])
                    if a<=at<b:
                        core[f"{fixture}:{e['id']}"].append((case["case_id"],o["evidence_id"],at))
                else:
                    a,b=e["window_ms"]
                    negative+=int(a<=at<b)
    near=similar=total=0
    for values in by_fixture.values():
        total+=len(values)
        for (a,x),(b,y) in combinations(values,2):
            near+=int(abs(a-b)<POLICY["duplicate_guard_ms"])
            similar+=int(np.abs(x-y).mean()/255<=POLICY["visual_duplicate_mae"])
    return {"still_count":total,"positive_core_timestamp_hits":core,
            "negative_window_still_hits":negative,"near_time_pairs":near,"near_luma_pairs":similar}


def evaluate(stock, variant, checkpoint_parent):
    """After freeze: timing proxies only. Review actual images for semantic action."""
    if digest(stock.read_bytes())!=FROZEN_MANIFEST_SHA:
        raise ValueError("Frozen stock changed")
    if digest(variant.read_bytes())!=read(variant.parent/"freeze.json")["manifest_sha256"]:
        raise ValueError("Variant changed after freeze")
    fixtures={}
    for name,folder in (("gta",checkpoint_parent/"r02-1-checkpoint"),
                        ("irl",checkpoint_parent/"r02-2-checkpoint"/"irl")):
        payload=(folder/"labels.json").read_bytes()
        assert digest(payload)==read(folder/"label-freeze.json")["sha256"]
        fixtures[name]=json.loads(payload)["events"]
    return {"stock":timing_metrics(stock,fixtures),"variant":timing_metrics(variant,fixtures),
            "warning":"Core timestamps are evaluation proxies, NOT semantic action labels. Review exact stills blinded to arm before declaring improvement."}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-after-supervisor-approval",action="store_true")
    parser.add_argument("--evaluate-after-freeze",action="store_true")
    parser.add_argument("--stock",type=Path,default=Path("outputs/r03-meta-pilot/manifest.json"))
    parser.add_argument("--checkpoint-parent",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.run_after_supervisor_approval and args.evaluate_after_freeze:
        parser.error("Build and evaluation must be separate invocations")
    if args.run_after_supervisor_approval or args.evaluate_after_freeze:
        if not args.checkpoint_parent or not args.output:
            parser.error("Specify exact checkpoint parent and ignored output folder")
    if args.run_after_supervisor_approval:
        print(materialize(args.stock,args.checkpoint_parent,args.output))
    elif args.evaluate_after_freeze:
        print(json.dumps(evaluate(args.stock,args.output/"manifest.json",args.checkpoint_parent),indent=2))
    else:
        print(json.dumps(POLICY,indent=2))
