"""R14 local CPU visual continuity evidence (research only). No inference."""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

WIDTH, HEIGHT = 160, 90
STEP_MS, TOL_MS = 500, 250
HALF_NEIGHBOR_MS, MAX_WINDOWS, MAX_DECODE_FRAMES = 5000, 8, 1800
cv2.setNumThreads(1)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gray(image):
    require(image.dtype == np.uint8 and image.ndim in (2, 3), "invalid pixel array")
    if image.ndim == 3:
        require(image.shape[2] == 3, "expected RGB")
        image = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    require(image.size > 0, "empty frame")
    return cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def pixel_id(frame):
    return hashlib.sha256(np.ascontiguousarray(frame).tobytes()).hexdigest()


@dataclass(frozen=True)
class Sample:
    target_ms: int
    pts: int
    time_base: Fraction
    origin_pts: int
    origin_time_base: Fraction
    pixels: np.ndarray

    @property
    def source_ms(self):
        return (self.pts*self.time_base-self.origin_pts*self.origin_time_base)*1000

    def receipt(self):
        return {"target_ms": self.target_ms, "pts": self.pts,
                "time_base": str(self.time_base), "origin_pts": self.origin_pts,
                "origin_time_base": str(self.origin_time_base),
                "source_ms": float(self.source_ms), "proxy_size": [WIDTH, HEIGHT],
                "pixel_sha256": pixel_id(self.pixels)}


def missing(reason, **fields):
    return {"classification": "unknown_motion", "reason": reason,
            "confidence_proxy": None, "global_motion": None, "local_activity": None,
            **fields}


def hist_dist(a,b):
    h1=cv2.calcHist([a],[0],None,[16],[0,256])
    h2=cv2.calcHist([b],[0],None,[16],[0,256])
    return float(cv2.compareHist(h1,h2,cv2.HISTCMP_BHATTACHARYYA))


def occupied_grid(points):
    return len({(min(3,int(x*4/WIDTH)), min(2,int(y*3/HEIGHT))) for x,y in points})


def fit_motion(a,b):
    corners=cv2.goodFeaturesToTrack(a, maxCorners=120, qualityLevel=.01, minDistance=4, blockSize=5)
    if corners is None or not len(corners):
        return None, {"features": 0,"usable_tracks": 0,"inliers": 0,"inlier_fraction": 0.,"occupied_grid_cells": 0}
    lk=dict(winSize=(15,15), maxLevel=2)
    forward, st, _=cv2.calcOpticalFlowPyrLK(a,b,corners,None,**lk)
    if forward is None or st is None:
        return None, {"features": len(corners),"usable_tracks": 0,"inliers": 0,"inlier_fraction": 0.,"occupied_grid_cells": 0}
    backward, backst, _=cv2.calcOpticalFlowPyrLK(b,a,forward,None,**lk)
    if backward is None or backst is None:
        return None, {"features": len(corners),"usable_tracks": 0,"inliers": 0,"inlier_fraction": 0.,"occupied_grid_cells": 0}
    src=corners.reshape(-1,2); dst=forward.reshape(-1,2); rev=backward.reshape(-1,2)
    mask=(st.ravel()==1)&(backst.ravel()==1)&(np.linalg.norm(rev-src,axis=1)<=1.5)
    mask &= np.all(np.isfinite(dst),axis=1) & (dst[:,0]>=0)&(dst[:,0]<WIDTH)&(dst[:,1]>=0)&(dst[:,1]<HEIGHT)
    x,y=src[mask],dst[mask]
    fields={"features": len(corners),"usable_tracks":len(x),"inliers":0,"inlier_fraction":0.,"occupied_grid_cells":occupied_grid(x)}
    if len(x)<12:
        return None, fields
    cv2.setRNGSeed(0)
    A,inlier=cv2.estimateAffinePartial2D(x,y,method=cv2.RANSAC,ransacReprojThreshold=1.5,maxIters=200,confidence=.99,refineIters=10)
    if A is None or inlier is None or not np.isfinite(A).all():
        return None,fields
    inds=inlier.ravel().astype(bool)
    count=int(inds.sum()); fraction=count/len(x)
    cells=occupied_grid(x[inds])
    fields.update(inliers=count,inlier_fraction=fraction,occupied_grid_cells=cells)
    if count<8 or fraction<.55 or cells<4:
        return None,fields
    return A,fields


def classify_pair(prev, current):
    """Inputs are fixed-size grayscale uint8 proxies, not media files."""
    require(prev.shape==current.shape==(HEIGHT,WIDTH) and prev.dtype==current.dtype==np.uint8,
            "invalid pair of observed proxy pixels")
    signed_raw=current.astype(np.int16)-prev.astype(np.int16)
    raw=np.abs(signed_raw)
    raw_mae=float(raw.mean()); raw_fraction=float(np.mean(raw>15)); hd=hist_dist(prev,current)
    base={"raw_mae":raw_mae,"raw_changed_fraction":raw_fraction,"histogram_distance":hd,
          "certainty":"pixel_proxy_only", "unobserved_between_samples": True}
    if raw_mae<=2.5 and raw_fraction<=.01:
        return {**base,"classification":"static_proxy","reason":"observed_pixels_stable",
                "confidence_proxy":max(0.,1-raw_mae/2.5),"global_motion":False,"local_activity":False,
                "registration":None}
    A, fields=fit_motion(prev,current)
    base["registration"]=fields
    if A is None:
        if raw_mae>=30 and hd>=.30 and raw_fraction>=.50:
            return {**base,"classification":"shot_discontinuity_proxy","reason":"large_global_appearance_change_unregistered",
                    "confidence_proxy":min(1.,raw_mae/60,hd/.6,raw_fraction),"global_motion":None,"local_activity":None}
        return missing("unreliable_global_registration",**base)
    warp=cv2.warpAffine(prev,A,(WIDTH,HEIGHT),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
    mask=cv2.warpAffine(np.ones_like(prev,np.uint8),A,(WIDTH,HEIGHT),flags=cv2.INTER_NEAREST,
                        borderMode=cv2.BORDER_CONSTANT,borderValue=0)
    # Constant border avoids assuming observed pixels beyond either source frame.
    mask=cv2.erode(mask,np.ones((5,5),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool)
    valid_fraction=float(mask.mean())
    fields.update(affine=A.tolist(),valid_coverage=valid_fraction)
    if valid_fraction<.55:
        return missing("insufficient_aligned_overlap",**base)
    signed=current.astype(np.float32)-warp.astype(np.float32)
    exposure=float(np.median(signed[mask]))
    residual=np.abs(signed-exposure)
    changed=(residual>15)&mask
    fraction=float(changed.sum()/mask.sum())
    tiles=[]
    for iy in range(3):
        for ix in range(4):
            ys=slice(iy*HEIGHT//3,(iy+1)*HEIGHT//3); xs=slice(ix*WIDTH//4,(ix+1)*WIDTH//4)
            n=int(mask[ys,xs].sum())
            ratio=float(changed[ys,xs].sum()/n) if n>=40 else None
            tiles.append({"x":ix,"y":iy,"valid_pixels":n,"changed_fraction":ratio,
                          "active":ratio is not None and ratio>=.12})
    hot=sum(t["active"] for t in tiles)
    yy,xx=np.where(changed)
    bbox=[int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1] if len(xx) else None
    probes=np.asarray([[0,0],[WIDTH-1,0],[0,HEIGHT-1],[WIDTH-1,HEIGHT-1],
                       [(WIDTH-1)/2,(HEIGHT-1)/2]])
    transformed=np.column_stack([probes,np.ones(len(probes))])@A.T
    shift=float(np.median(np.linalg.norm(transformed-probes,axis=1)))
    quality=min(1.,fields["inliers"]/30)*fields["inlier_fraction"]*valid_fraction
    base.update(exposure_shift=exposure,residual_changed_fraction=fraction,
                residual_bbox_proxy_xyxy=bbox,tiles=tiles,active_tiles=hot,
                camera_displacement_proxy_px=shift,confidence_proxy=quality,
                global_motion=shift>=2)
    if abs(exposure)>20 and fraction<.08:
        name,reason,local="illumination_change_proxy","broad_exposure_shift_low_residual",False
    elif .035<=fraction<=.45 and hot<=8:
        name,reason,local="local_activity_proxy","spatial_residual_after_global_registration",True
    elif fraction>.45:
        name,reason,local="broad_unexplained_change","high_aligned_residual",None
    elif fraction<.035 and shift>=2:
        name,reason,local="camera_motion_proxy","registered_global_displacement_low_residual",False
    elif fraction<=.01 and shift<2:
        name,reason,local="static_proxy","registered_observed_pixels_stable",False
    else:
        name,reason,local="unknown_motion","mixed_or_low_amplitude_residual",None
    return {**base,"classification":name,"reason":reason,"local_activity":local}


def analyze_slots(targets, samples, missing_reasons=None):
    """Do not synthesize pixels/PTS; every absent or invalid slot remains unknown."""
    require(targets == sorted(set(targets)) and all(b-a==STEP_MS for a,b in zip(targets,targets[1:])),
            "invalid target grid")
    missing_reasons=missing_reasons or {}
    require(set(samples)<=set(targets),"sample outside declared grid")
    accepted={}
    receipts=[]
    prev_pts=None
    for t in targets:
        s=samples.get(t)
        reason=None
        if s is None:
            reason=missing_reasons.get(t,"no_observed_frame")
        elif s.target_ms!=t or type(s.pts) is not int or s.time_base<=0 or s.origin_time_base<=0:
            reason="invalid_pts_or_target"
        elif not t<=s.source_ms<=t+TOL_MS:
            reason="actual_pts_outside_tolerance"
        elif prev_pts is not None and s.source_ms<=prev_pts:
            reason="nonmonotonic_or_duplicate_pts"
        elif s.pixels.shape!=(HEIGHT,WIDTH) or s.pixels.dtype!=np.uint8:
            reason="invalid_pixels"
        if reason:
            receipts.append({"target_ms":t,"status":"missing","reason":reason})
        else:
            accepted[t]=s
            prev_pts=s.source_ms
            receipts.append({"status":"observed",**s.receipt()})
    pairs=[]
    for a,b in zip(targets,targets[1:]):
        x,y=accepted.get(a),accepted.get(b)
        p={"from_target_ms":a,"to_target_ms":b}
        if not x or not y:
            p.update(missing("missing_consecutive_slot"))
        elif not 250<=y.source_ms-x.source_ms<=750:
            p.update(missing("actual_pts_gap_outside_pair_tolerance"))
        else:
            p.update({"from_pts":x.pts,"to_pts":y.pts,"from_source_ms":float(x.source_ms),
                      "to_source_ms":float(y.source_ms),"from_pixel_sha256":pixel_id(x.pixels),
                      "to_pixel_sha256":pixel_id(y.pixels),
                      **classify_pair(x.pixels,y.pixels)})
        pairs.append(p)
    observed_pairs=sum("from_pts" in p for p in pairs)
    return {"slots":receipts,"pairs":pairs,"sampled_slots":len(accepted),
            "total_slots":len(targets),"observed_pairs":observed_pairs,"total_pairs":len(pairs),
            "slot_coverage":len(accepted)/len(targets) if targets else 0.,
            "pair_coverage":observed_pairs/len(pairs) if pairs else 0.,
            "actual_sampled_pts_bounds_ms":[float(next(iter(accepted.values())).source_ms),
               float(list(accepted.values())[-1].source_ms)] if accepted else None,
            "between_sample_coverage":"unobserved"}


def grid(anchor,duration):
    require(type(anchor) is int and 0<=anchor<duration,"anchor out of source bounds")
    lo=max(0,anchor-HALF_NEIGHBOR_MS); hi=min(duration,anchor+HALF_NEIGHBOR_MS)
    return list(range(lo,hi,STEP_MS)), [lo,hi]


def decode_neighborhood(source, targets):
    """Bounded CPU decode; stream-relative source clock, no interpolation."""
    import av
    if not targets:
        return {},{},{"decoded_frames":0,"clock":"unknown"}
    samples={}; reasons={}
    decoded=0
    receipt={"clock":"stream_start_time_normalized","no_interpolation":True,"decoded_frames":0}
    with av.open(str(source)) as container:
        stream=container.streams.video[0]
        stream.codec_context.thread_count=1
        if stream.start_time is None or stream.time_base is None or stream.time_base<=0:
            return {},{t:"stream_origin_unknown" for t in targets},{**receipt,"clock":"unknown"}
        origin=int(stream.start_time); tb=Fraction(stream.time_base)
        receipt.update(origin_pts=origin,origin_time_base=str(tb),
                       original_dimensions=[stream.codec_context.width,stream.codec_context.height])
        # Seek to preceding keyframe, absolute stream PTS; cap all decoded frames.
        seek_ticks=origin+int(Fraction(targets[0],1000)/tb)
        container.seek(seek_ticks,stream=stream,any_frame=False,backward=True)
        i=0
        previous=None
        for frame in islice(container.decode(stream),MAX_DECODE_FRAMES):
            decoded+=1
            if frame.pts is None or frame.time_base is None:
                continue
            pts=int(frame.pts); frame_tb=Fraction(frame.time_base)
            if frame_tb<=0:
                continue
            moment=(pts*frame_tb-origin*tb)*1000
            if previous is not None and moment<=previous:
                continue
            previous=moment
            while i<len(targets) and moment>targets[i]+TOL_MS:
                reasons[targets[i]]="no_observed_pts_in_slot"
                i+=1
            if i>=len(targets):
                break
            if moment>=targets[i]:
                small=frame.reformat(width=WIDTH,height=HEIGHT,format="gray").to_ndarray()
                samples[targets[i]]=Sample(targets[i],pts,frame_tb,origin,tb,gray(small))
                i+=1
                if i>=len(targets):
                    break
        cap_reached=decoded==MAX_DECODE_FRAMES and i<len(targets)
        if cap_reached:
            reasons.update({t:"decode_frame_cap" for t in targets[i:]})
        receipt.update(decoded_frames=decoded,cap_reached=cap_reached)
        for t in targets:
            if t not in samples:
                reasons.setdefault(t,"decode_ended_without_observed_pts")
    return samples,reasons,receipt


def extract(source, expected_sha256, duration, anchor_rows):
    require(type(duration) is int and duration>0,"invalid source duration")
    require(1<=len(anchor_rows)<=MAX_WINDOWS,"invalid neighborhood count")
    require(len({r["id"] for r in anchor_rows})==len(anchor_rows),"duplicate anchor IDs")
    before=Path(source).stat()
    require(digest(source)==expected_sha256,"source digest mismatch")
    results=[]
    t0=perf_counter()
    for anchor in anchor_rows:
        targets, bounds=grid(anchor["anchor_ms"],duration)
        try:
            samples,reasons,decode=decode_neighborhood(source,targets)
            for target,sample in list(samples.items()):
                if not 0<=sample.source_ms<duration:
                    del samples[target]
                    reasons[target]="actual_pts_outside_source_duration"
        except (OSError, ValueError, RuntimeError, EOFError) as exc:
            samples={}; reasons={t:"decode_failed" for t in targets}
            decode={"error_type":type(exc).__name__,"decoded_frames":None}
        results.append({"anchor_id":anchor["id"],"anchor_ms":anchor["anchor_ms"],"window_ms":bounds,
                        "decode":decode,**analyze_slots(targets,samples,reasons)})
    after=Path(source).stat()
    require((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns),"source changed during extraction")
    return {"version":"r14-visual-evidence/1","source_sha256":expected_sha256,"source_duration_ms":duration,
            "source_size":before.st_size,"source_mtime_ns":before.st_mtime_ns,
            "elapsed_decode_and_analysis_seconds":perf_counter()-t0,"neighborhoods":results,
            "semantic_claim":"none","production_integration":False}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--sha256",required=True)
    p.add_argument("--duration-ms",required=True,type=int)
    p.add_argument("--anchors",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    with a.anchors.open(encoding="utf-8-sig") as f:
        anchors=json.load(f)
    result=extract(a.source,a.sha256,a.duration_ms,anchors)
    with a.out.open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({"source_sha256":result["source_sha256"],
                      "elapsed_decode_and_analysis_seconds":result["elapsed_decode_and_analysis_seconds"],
                      "coverage":[[x["anchor_id"],x["slot_coverage"],x["pair_coverage"]] for x in result["neighborhoods"]]}))

