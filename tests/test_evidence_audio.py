from fractions import Fraction
from types import SimpleNamespace
import pytest
from chomp.evidence_audio import _coverage, _frame_span, inspect_audio_clock

def test_exact_native_sample_clock_and_identity():
    f = SimpleNamespace(pts=1001, time_base=Fraction(1, 48000), sample_rate=48000, samples=1024)
    row, a, b = _frame_span(f, 1000, "sha256:"+"a"*64, 3)
    assert a == Fraction(953, 48)
    assert b - a == Fraction(1024, 48)
    assert row["native_sample_range"] == [0, 1024]
    assert row["observation_id"] != _frame_span(f, 1000, "sha256:"+"a"*64, 4)[0]["observation_id"]
    assert row["observation_id"] != _frame_span(f, 1000, "sha256:"+"b"*64, 3)[0]["observation_id"]

def test_gaps_overlap_and_half_open_scope():
    rows = _coverage([(Fraction(-1), Fraction(2)), (Fraction(3), Fraction(7)),
                      (Fraction(5), Fraction(9)), (Fraction(9), Fraction(20))], (0, 10))
    assert [(r["start_ms"], r["end_ms"], r["status"]) for r in rows] == [
        ([0,1],[2,1],"decoded"),([2,1],[3,1],"unverified"),
        ([3,1],[5,1],"decoded"),([5,1],[7,1],"overlap_ambiguous"),
        ([7,1],[10,1],"decoded")]

def test_missing_pts_not_invented():
    f = SimpleNamespace(pts=None, time_base=Fraction(1, 48000), sample_rate=48000, samples=1024)
    assert _frame_span(f, 0, "sha256:"+"a"*64, 0) is None
    assert _coverage([], (0, 5)) == [{"start_ms":[0,1],"end_ms":[5,1],"status":"unverified"}]

@pytest.mark.parametrize("scope", [(1,1),(-1,1),(0,300001),(0,1.0)])
def test_invalid_scope(scope):
    with pytest.raises(ValueError):
        inspect_audio_clock("not-real", "sha256:"+"a"*64, scope)

def test_absent_stream_and_decode_unknown(tmp_path, monkeypatch):
    import sys
    class MockContainer:
        start_time = 1500000
        streams = SimpleNamespace(audio=[])
        def __enter__(self): return self
        def __exit__(self, *a): pass
    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=lambda _: MockContainer()))
    p = tmp_path / "dummy"; p.write_bytes(b"")
    result = inspect_audio_clock(p, "sha256:"+"a"*64, (0, 1000))
    assert result["termination"] == "audio_stream_absent"
    assert result["coverage_status"] == "partial_or_unknown"
    assert result["asr_clock"]["status"] == "unverified"
    def fail(_): raise RuntimeError("decode error")
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=fail))
    result = inspect_audio_clock(p,"sha256:"+"a"*64,(0,1000))
    assert result["termination"] == "decode_or_access_failure"
    assert result["coverage"][0]["status"] == "unverified"


def test_prepared_pcm_coordinate_contract():
    from chomp.evidence_audio import _pcm_source_coordinate
    r = {"state":"prepared_not_sent","pcm_samples":16000,"sample_rate":16000,
         "canonical_start_ms":[31001,1]}
    assert _pcm_source_coordinate(r,0) == 31001
    assert _pcm_source_coordinate(r,1) == Fraction(496017,16)
    assert _pcm_source_coordinate(r,16000) == 32001
    with pytest.raises(ValueError):
        _pcm_source_coordinate(r,16001)
    r["state"] = "unknown_not_sent"
    with pytest.raises(ValueError):
        _pcm_source_coordinate(r,0)

def test_pcm_actual_resampling(tmp_path):
    # Self-created audio signal unit fixture; no copyrighted recordings.
    import hashlib, wave, numpy as np
    pytest.importorskip("av")
    from chomp.evidence_audio import prepare_asr_pcm, _pcm_source_coordinate
    p = tmp_path / "pcm.wav"
    samples = np.zeros(44100, dtype="<i2")
    samples[22050] = 16000
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes(samples.tobytes())
    sid = "sha256:"+hashlib.sha256(p.read_bytes()).hexdigest()
    pcm, r = prepare_asr_pcm(p,sid,(0,1000))
    assert r["state"] == "prepared_not_sent", r
    assert pcm.shape == (16000,) and pcm.dtype == np.float32 and not pcm.flags.writeable
    assert r["pcm_sha256"] == hashlib.sha256(pcm.tobytes()).hexdigest()
    assert r["asr_delivery"] == "not_sent" and r["word_alignment"] == "unverified_no_asr"
    assert r["flush_samples"] >= 0
    assert _pcm_source_coordinate(r,16000) == 1000
    assert abs(int(np.argmax(abs(pcm))) - 8000) <= 1
    assert r["source_stat_before"] == r["source_stat_after"]

def test_pcm_gap_abstention(tmp_path, monkeypatch):
    import sys, numpy as np
    av = pytest.importorskip("av")
    from chomp.evidence_audio import prepare_asr_pcm
    def frame(pts):
        f = av.AudioFrame.from_ndarray(np.zeros((1,160), dtype=np.float32), format="fltp", layout="mono")
        f.sample_rate=16000; f.time_base=Fraction(1,16000); f.pts=pts
        return f
    class MockContainer:
        start_time=0
        streams=SimpleNamespace(audio=[SimpleNamespace(index=5,time_base=Fraction(1,16000),start_time=0)])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def decode(self, stream): return iter([frame(0),frame(320)])
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=lambda _:MockContainer(),
        AudioResampler=av.AudioResampler, __version__=av.__version__, library_versions=av.library_versions))
    p=tmp_path/"dummy";p.write_bytes(b"")
    pcm,r=prepare_asr_pcm(p,"sha256:"+"a"*64,(0,30))
    assert pcm is None and r["state"] == "unknown_not_sent"
    assert "native_discontinuity" in r["errors"][0]
    assert "pcm_sha256" not in r
    assert any(x["status"]=="unverified" for x in r["native_coverage"])


def test_inspect_source_disappears_after_decode(tmp_path,monkeypatch):
    import sys
    p=tmp_path/"vanished";p.write_bytes(b"")
    class C:
        start_time=0
        streams=SimpleNamespace(audio=[SimpleNamespace(index=1,time_base=Fraction(1,1000),start_time=0)])
        def __enter__(self): return self
        def __exit__(self,*a): p.unlink()
        def decode(self,stream):
            yield SimpleNamespace(pts=0,time_base=Fraction(1,1000),sample_rate=1000,samples=10)
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=lambda _:C()))
    r=inspect_audio_clock(p,"sha256:"+"a"*64,(0,10))
    assert r["termination"]=="source_changed" and r["source_stat_after"] is None
    assert r["spans"]==[] and r["coverage"][0]["status"]=="unverified"

def test_cancellation_propagates_both_apis(tmp_path,monkeypatch):
    import sys
    from chomp.evidence_audio import prepare_asr_pcm
    p=tmp_path/"dummy";p.write_bytes(b"")
    def interrupted(_): raise InterruptedError("cancelled")
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=interrupted,__version__="test",library_versions={}))
    with pytest.raises(InterruptedError):
        inspect_audio_clock(p,"sha256:"+"a"*64,(0,10))
    with pytest.raises(InterruptedError):
        prepare_asr_pcm(p,"sha256:"+"a"*64,(0,10))

def test_native_regression_invalidates_clock_coverage(tmp_path,monkeypatch):
    import sys
    p=tmp_path/"dummy";p.write_bytes(b"")
    class C:
        start_time=None
        streams=SimpleNamespace(audio=[SimpleNamespace(index=1,time_base=Fraction(1,1000),start_time=0)])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def decode(self,stream):
            for pts in [0,5,1]:
                yield SimpleNamespace(pts=pts,time_base=Fraction(1,1000),sample_rate=1000,samples=5)
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=lambda _:C()))
    r=inspect_audio_clock(p,"sha256:"+"a"*64,(0,10))
    assert r["origin_status"]=="zero_fallback_unverified"
    assert r["presentation_regressions"]==1
    assert r["timeline_epoch_status"]=="regression_observed_unknown_epoch"
    assert r["coverage_status"]=="partial_or_unknown"
    assert r["coverage"][0]["status"]=="unverified"

def test_pcm_failed_flush_not_reported_as_observed(tmp_path,monkeypatch):
    import sys
    import numpy as np
    av=pytest.importorskip("av")
    from chomp.evidence_audio import prepare_asr_pcm
    p=tmp_path/"dummy";p.write_bytes(b"")
    frame=av.AudioFrame.from_ndarray(np.zeros((1,160),dtype=np.float32),format="fltp",layout="mono")
    frame.sample_rate=16000;frame.time_base=Fraction(1,16000);frame.pts=0
    class C:
        start_time=0
        streams=SimpleNamespace(audio=[SimpleNamespace(index=1,time_base=Fraction(1,16000),start_time=0)])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def decode(self,stream): return iter([frame])
    class R:
        def __init__(self,**_): pass
        def resample(self,f):
            if f is None: raise ValueError("flush failure")
            return [f]
    monkeypatch.setitem(sys.modules,"av",SimpleNamespace(open=lambda _:C(),AudioResampler=R,
                       __version__="test",library_versions={}))
    pcm,r=prepare_asr_pcm(p,"sha256:"+"a"*64,(0,10))
    assert pcm is None and r["resampler_delay"]=="flush_failed_or_not_reached"
    assert "pcm_sha256" not in r

