"""Deterministic R14 synthetic evidence tests; no real-media or semantic claims."""
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import pytest

from tools.r14_visual_continuity import (
    HEIGHT, WIDTH, Sample, analyze_slots, classify_pair, decode_neighborhood,
    extract, gray, grid, digest, MAX_WINDOWS,
)


def background(seed=8):
    rng=np.random.default_rng(seed)
    image=rng.integers(40,170,(HEIGHT,WIDTH),dtype=np.uint8)
    return cv2.GaussianBlur(image,(3,3),0)


def translate(img,dx=8,dy=4):
    return cv2.warpAffine(img,np.float32([[1,0,dx],[0,1,dy]]),(WIDTH,HEIGHT),
                          borderMode=cv2.BORDER_REFLECT)


def with_box(img,x,y):
    result=img.copy()
    result[y:y+25,x:x+30]=220
    result[y+4:y+21,x+4:x+26:3]=25
    result[y+12:y+14,x:x+30]=40
    return result


def sample(t,img,pts=None):
    return Sample(t,t if pts is None else pts,Fraction(1,1000),0,Fraction(1,1000),img)


def test_static():
    a=background()
    r=classify_pair(a,a.copy())
    assert r["classification"]=="static_proxy"
    assert r["local_activity"] is False and r["global_motion"] is False


def test_pan_not_local_activity():
    a=background()
    r=classify_pair(a,translate(a))
    assert r["classification"]=="camera_motion_proxy",r
    assert r["local_activity"] is False and r["global_motion"] is True
    assert r["registration"]["inliers"]>=8
    assert r["registration"]["valid_coverage"]>=.55
    assert r["camera_displacement_proxy_px"]>2


def test_local_action():
    base=background()
    r=classify_pair(with_box(base,20,25),with_box(base,54,25))
    assert r["classification"]=="local_activity_proxy",r
    assert r["local_activity"] is True and not r["global_motion"]
    assert r["residual_bbox_proxy_xyxy"] is not None
    assert r["registration"]["valid_coverage"]>=.55


def test_mixed_pan_and_local_action():
    base=background()
    a=with_box(base,20,25)
    b=with_box(translate(base),62,29)
    r=classify_pair(a,b)
    assert r["classification"]=="local_activity_proxy",r
    assert r["local_activity"] and r["global_motion"]


def test_shot_discontinuity_not_local_activity():
    a=background(1)//3
    b=190+background(2)//3
    r=classify_pair(a,b)
    assert r["classification"]=="shot_discontinuity_proxy",r
    assert r["local_activity"] is None
    assert r["confidence_proxy"]>0


def test_ambiguous_textureless_change_unknown():
    a=np.full((HEIGHT,WIDTH),100,np.uint8)
    b=np.full_like(a,115)
    r=classify_pair(a,b)
    assert r["classification"]=="unknown_motion"
    assert r["confidence_proxy"] is None and r["local_activity"] is None


def test_illumination_not_local_activity():
    a=background()
    b=(a.astype(np.int16)+35).clip(0,255).astype(np.uint8)
    r=classify_pair(a,b)
    assert r["classification"] in {"illumination_change_proxy","unknown_motion"},r
    assert r["local_activity"] is not True


def test_pair_deterministic_registration_and_output():
    a=background(); b=with_box(translate(a),55,25)
    assert classify_pair(a,b)==classify_pair(a,b)


def test_missing_slot_is_never_bridged():
    a=background()
    r=analyze_slots([0,500,1000,1500],{0:sample(0,a),1000:sample(1000,a),1500:sample(1500,a)}, {500:"missing_pts"})
    assert r["slot_coverage"]==.75
    assert r["pair_coverage"]==pytest.approx(1/3)
    assert [p["classification"] for p in r["pairs"]]==["unknown_motion","unknown_motion","static_proxy"]
    assert r["slots"][1]["reason"]=="missing_pts"
    assert r["between_sample_coverage"]=="unobserved"


def test_actual_pts_not_retargeted_or_duplicated():
    a=background()
    r=analyze_slots([0,500,1000],{0:sample(0,a,200),500:sample(500,a,200),1000:sample(1000,a,1100)})
    assert r["slots"][0]["source_ms"]==200
    assert r["slots"][1]["status"]=="missing"
    assert all(p["classification"]=="unknown_motion" for p in r["pairs"])


def test_source_origin_and_frame_identity():
    a=background()
    x=Sample(0,9000,Fraction(1,90000),100,Fraction(1,1000),a)
    y=Sample(500,54000,Fraction(1,90000),100,Fraction(1,1000),a)
    r=analyze_slots([0,500],{0:x,500:y})
    assert r["actual_sampled_pts_bounds_ms"]==[0,500]
    assert r["slots"][1]["pts"]==54000
    assert r["slots"][1]["time_base"]=="1/90000"
    assert r["pairs"][0]["from_pixel_sha256"]==r["slots"][0]["pixel_sha256"]


def test_invalid_pixels_missing():
    a=background()
    r=analyze_slots([0,500],{0:sample(0,a),500:sample(500,a[:10])})
    assert r["slots"][1]["status"]=="missing"
    assert r["pairs"][0]["classification"]=="unknown_motion"


def test_bounded_grid():
    slots, bounds=grid(9000,60000)
    assert bounds==[4000,14000] and len(slots)==20
    assert grid(1000,60000)[1]==[0,6000]
    assert grid(59000,60000)[1]==[54000,60000]
    with pytest.raises(ValueError):grid(60000,60000)
    with pytest.raises(ValueError):analyze_slots([0,500,1001],{})


def test_tiny_pts_decode(tmp_path):
    import av
    path=tmp_path/"toy.mp4"
    with av.open(str(path),mode="w") as c:
        s=c.add_stream("mpeg4",rate=10)
        s.width=WIDTH; s.height=HEIGHT; s.pix_fmt="yuv420p"; s.codec_context.thread_count=1
        a=background()
        for i in range(20):
            f=av.VideoFrame.from_ndarray(a,format="gray")
            f.pts=i
            f.time_base=Fraction(1,10)
            for packet in s.encode(f):c.mux(packet)
        for packet in s.encode():c.mux(packet)
    original=digest(path)
    samples,reasons,receipt=decode_neighborhood(path,[500,1000,1500])
    assert receipt["decoded_frames"]<=20
    assert set(samples)=={500,1000,1500}
    assert [float(s.source_ms) for s in samples.values()]==[500.,1000.,1500.]
    r=analyze_slots([500,1000,1500],samples,reasons)
    assert r["slot_coverage"]==r["pair_coverage"]==1
    # Lossy MPEG4 may alter the decoded pixels of an identical input. The
    # first preregistered run observed a static pair and an unknown pair;
    # neither is allowed to become a false local activity nomination.
    assert all(p["classification"] in {"static_proxy","unknown_motion"} for p in r["pairs"])
    assert all(p["local_activity"] is not True for p in r["pairs"])
    result=extract(path,original,2000,[{"id":"x","anchor_ms":1000}])
    assert result["neighborhoods"][0]["slot_coverage"]==1
    assert result["source_sha256"]==digest(path)==original
    with pytest.raises(ValueError,match="digest mismatch"):
        extract(path,"0"*64,2000,[{"id":"x","anchor_ms":1000}])
    with pytest.raises(ValueError,match="neighborhood count"):
        extract(path,original,2000,[{"id":str(i),"anchor_ms":1000} for i in range(MAX_WINDOWS+1)])


def test_decode_cap_preserves_missingness(tmp_path,monkeypatch):
    import av
    import tools.r14_visual_continuity as r14
    path=tmp_path/"toy-cap.mp4"
    with av.open(str(path),mode="w") as c:
        s=c.add_stream("mpeg4",rate=10)
        s.width=WIDTH;s.height=HEIGHT;s.pix_fmt="yuv420p";s.codec_context.thread_count=1
        for i in range(10):
            f=av.VideoFrame.from_ndarray(background(),format="gray")
            f.pts=i;f.time_base=Fraction(1,10)
            for packet in s.encode(f):c.mux(packet)
        for packet in s.encode():c.mux(packet)
    monkeypatch.setattr(r14,"MAX_DECODE_FRAMES",3)
    samples,reasons,receipt=decode_neighborhood(path,[0,500])
    assert receipt["decoded_frames"]==3 and receipt["cap_reached"]
    assert reasons[500]=="decode_frame_cap"
    assert analyze_slots([0,500],samples,reasons)["pairs"][0]["classification"]=="unknown_motion"



def test_lossless_static_pts_decode(tmp_path):
    import av
    path=tmp_path/"toy-lossless.mkv"
    with av.open(str(path),mode="w") as c:
        s=c.add_stream("ffv1",rate=10)
        s.width=WIDTH;s.height=HEIGHT;s.pix_fmt="gray";s.codec_context.thread_count=1
        a=background()
        for i in range(20):
            f=av.VideoFrame.from_ndarray(a,format="gray")
            f.pts=i;f.time_base=Fraction(1,10)
            for packet in s.encode(f):c.mux(packet)
        for packet in s.encode():c.mux(packet)
    ss,rr,info=decode_neighborhood(path,[0,500,1000,1500])
    r=analyze_slots([0,500,1000,1500],ss,rr)
    assert r["pair_coverage"]==1
    assert all(p["classification"]=="static_proxy" for p in r["pairs"])
    assert len({s["pixel_sha256"] for s in r["slots"]})==1


def test_strong_textureless_exposure_is_not_semantic_cut_or_local_event():
    a=np.full((HEIGHT,WIDTH),50,np.uint8)
    b=np.full_like(a,200)
    r=classify_pair(a,b)
    # Discontinuity proxy expresses a large observed appearance change only.
    # Strong textureless exposure changes and actual shot cuts remain indistinguishable.
    assert r["classification"]=="shot_discontinuity_proxy"
    assert r["certainty"]=="pixel_proxy_only"
    assert r["local_activity"] is None

