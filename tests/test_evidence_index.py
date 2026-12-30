from fractions import Fraction
import pytest
from chomp.evidence_index import build_index
from chomp.evidence_clock import native_sample
from chomp.models import TranscriptSegment

SOURCE="sha256:"+"a"*64

def fixture():
    frames=[native_sample(SOURCE,0,0,pts,Fraction(1,30000),[0]) for pts in (0,15001,30000)]
    return {"source_clock":{"schema":"chomp-scan-clock/1","source_id":SOURCE,"origin_us":0,"stream_index":0,"observations":frames,"missing_pts_frames":1}}


def test_points_and_intervals():
    idx=build_index(SOURCE,(0,1000),fixture(),[TranscriptSegment(100,800,"hello")],0)
    assert len(idx.observations)==3 # exact right edge not included
    assert len(idx.query(0,100))==1
    assert len(idx.query(100,101))==1
    assert len(idx.query(500,501,modality="visual"))==1
    assert idx.query(500,501,modality="speech",contained=True)==()
    assert len(idx.query(500,501,modality="speech"))==1
    assert idx.as_dict()["coverage"]["visual"]["outside_scope_rounded_samples"]==1
    assert idx.as_dict()["coverage"]["speech"]["outside_reported_segments"]=="unknown_not_silence"
    assert idx.as_dict()["coverage"]["audio"]["state"]=="not_acquired"
    assert idx.query(0,1000,limit=1)==idx.observations[:1]
    with pytest.raises(ValueError):idx.query(0,1001)
    with pytest.raises(ValueError):idx.query(0,1000,limit=1025)


def test_binding_and_stable_receipts():
    idx=build_index(SOURCE,(0,1000),fixture(),[TranscriptSegment(100,800,"hello")],0)
    assert idx.as_dict()==build_index(SOURCE,(0,1000),fixture(),[TranscriptSegment(100,800,"hello")],0).as_dict()
    with pytest.raises(ValueError):
        build_index("sha256:"+"b"*64,(0,1000),fixture(),[],0)
    with pytest.raises(AttributeError):idx.observations[0].id="new"


def test_boundary_crossings_and_audio_binding():
    receipt={"schema":"chomp-audio-clock/1","source_id":SOURCE,"audio_stream_ordinal":0,"scope_ms":[100,200],"origin_us":0,
             "coverage":[{"start_ms":[100,1],"end_ms":[200,1],"status":"unverified"}],"coverage_status":"partial_or_unknown"}
    ix=build_index(SOURCE,(100,1000),fixture(),[],0,audio_clock=receipt,
                   boundary_speech=[TranscriptSegment(0,120,"cross left"),TranscriptSegment(990,1200,"cross right")])
    assert ix.as_dict()["coverage"]["speech"]["boundary_crossings"] == [
        {"start_ms":0,"end_ms":120},{"start_ms":990,"end_ms":1200}]
    assert ix.as_dict()["coverage"]["audio"]["asr_clock"]=="unverified"
    assert all(o.modality!="audio" for o in ix.observations)
    with pytest.raises(ValueError):
        build_index(SOURCE,(100,1000),fixture(),[],1,audio_clock=receipt)


def test_duplicate_pts_and_regressed_clock_quarantine():
    scan=fixture()
    sample=scan["source_clock"]["observations"][0]
    scan["source_clock"]["observations"].append({**sample,"requested_ms":[1]})
    ix=build_index(SOURCE,(0,1000),scan,[],0)
    assert sample["observation_id"] not in {o.id for o in ix.observations}
    c=ix.as_dict()["coverage"]["visual"]
    assert c["state"]=="partial_or_unknown" and len(c["quarantined_observations"])==2
    assert c["ambiguous_presentation_ids"]==[sample["observation_id"]]
    scan["source_clock"]["observed_pts_regressions"]=1
    ix=build_index(SOURCE,(0,1000),scan,[],0)
    assert not ix.observations and ix.as_dict()["coverage"]["visual"]["state"]=="ambiguous_clock_epoch"
