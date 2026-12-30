from fractions import Fraction
import hashlib
import numpy as np
import pytest
from chomp.evidence_audio_semantics import _window_ranges, _unknown_edges, _verified_pcm, score_prepared_yamnet

def test_no_pad_skip_merge_or_threshold_windows():
    assert _window_ranges(15599)==[]
    assert _window_ranges(15600)==[(0,15600)]
    assert _window_ranges(23280)==[(0,15600),(7680,23280)]
    assert len(_window_ranges(480000))<=64
    with pytest.raises(ValueError): _window_ranges(480001)

def test_missing_tail_distinct_from_negative():
    rows=[{"start_ms":[1,2],"end_ms":[1951,2]},
          {"start_ms":[961,2],"end_ms":[2911,2]}]
    assert _unknown_edges((0,1500),rows)==[
        {"start_ms":[0,1],"end_ms":[1,2],"reason":"no_full_model_input"},
        {"start_ms":[2911,2],"end_ms":[1500,1],"reason":"no_full_model_input"}]

def prep_case():
    pcm=np.frombuffer(np.zeros(15600,dtype="<f4").tobytes(),dtype="<f4")
    p={"schema":"chomp-asr-pcm/1","source_id":"sha256:"+"a"*64,"source_binding":"caller_supplied_not_rehashed",
       "scope_ms":[0,975],"stream_index":1,"audio_stream_ordinal":0,"origin_us":0,
       "state":"prepared_not_sent","sample_rate":16000,"sample_format":"float32_le_mono","vad":"not_applied",
       "pcm_samples":15600,"pcm_bytes":62400,"pcm_sha256":hashlib.sha256(pcm.tobytes()).hexdigest(),
       "canonical_start_ms":[0,1],"canonical_end_ms":[975,1],"source_stat_before":[1,2,3,4],
       "source_stat_after":[1,2,3,4],"native_coverage":[{"start_ms":[0,1],"end_ms":[975,1],"status":"decoded"}],
       "errors":[]}
    return pcm,p

def test_receipt_corruption_refused():
    pcm,p=prep_case()
    assert _verified_pcm(pcm,p)==15600
    p["pcm_sha256"]="bad"
    with pytest.raises(ValueError): _verified_pcm(pcm,p)

def test_missing_model_unknown_not_fake(tmp_path):
    pcm,p=prep_case()
    r=score_prepared_yamnet(pcm,p,tmp_path/"missing")
    assert r["state"]=="unknown" and r["observations"]==[]
    assert r["missing"]==[{"start_ms":[0,1],"end_ms":[975,1],"reason":"no_full_model_input"}]
    assert r["salience"] is None and r["anchor_proposal"] is None
    assert "pinned_model_unavailable" in r["errors"][0]

def test_unknown_pcm_never_run(tmp_path):
    pcm,p=prep_case()
    p["state"]="unknown_not_sent"
    r=score_prepared_yamnet(None,p,tmp_path/"missing")
    assert r["state"]=="unknown" and r["observations"]==[] and r["pcm_clock_status"]=="unverified"
    assert "verified continuous PCM required" in r["errors"][0]

