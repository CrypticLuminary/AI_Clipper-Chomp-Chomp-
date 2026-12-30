"""Pure synthetic arrays only: no video decode or GPU work."""
import numpy as np
import pytest
from tools import r05_visual_change_probe as probe


def test_constant_motion_produces_no_rare_change():
    levels=np.arange(15,dtype=np.uint8)*4
    frames=np.broadcast_to(levels[:,None,None],(15,36,64)).copy()
    assert probe.ranked_times(frames,0,500)==[]


def test_short_transient_rank_is_deterministic_and_respects_retained_frames():
    frames=np.zeros((15,36,64),dtype=np.uint8)
    frames[6]=255
    ranked=probe.ranked_times(frames,0,500)
    assert ranked[0][1]==3000
    assert ranked==probe.ranked_times(frames,0,500)
    guarded=probe.ranked_times(frames,0,500,retained=[3000])
    assert all(abs(when-3000)>=750 for _,when in guarded)


def test_coarse_then_single_bounded_fine_search(monkeypatch):
    calls=[]
    def synthetic(_source,start,end,period):
        calls.append((start,end,period))
        frames=np.zeros((int((end-start)/period),36,64),dtype=np.uint8)
        frames[len(frames)//2]=255
        return frames
    monkeypatch.setattr(probe,"sample_gray",synthetic)
    result=probe.gray_candidate(None,0,8000,retained=[])
    assert calls==[(0,8000,500),(3000,5000,125)]
    assert result["coarse_center_ms"]==4000
    assert result["fine_request_ms"]==4000
    assert result["coarse_samples"]==16 and result["fine_samples"]==16


def test_no_transient_does_not_request_fine_window(monkeypatch):
    calls=[]
    def constant(_source,start,end,period):
        calls.append((start,end,period))
        return np.zeros((int((end-start)/period),36,64),dtype=np.uint8)
    monkeypatch.setattr(probe,"sample_gray",constant)
    result=probe.gray_candidate(None,0,8000,retained=[])
    assert calls==[(0,8000,500)]
    assert result["fine_request_ms"] is None
    assert result["fine_samples"]==0


def test_reject_unexpected_input_channel_or_dtype():
    with pytest.raises(ValueError):
        probe.ranked_times(np.zeros((10,36,64),dtype=np.float32),0,500)
    with pytest.raises(ValueError):
        probe.ranked_times(np.zeros((10,36,64,3),dtype=np.uint8),0,500)
