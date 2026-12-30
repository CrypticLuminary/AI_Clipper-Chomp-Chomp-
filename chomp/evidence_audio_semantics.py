"""Optional pinned YAMNet class-score evidence on verified bounded PCM.

No event inference, class threshold, rank, merge, salience, or nominations.
Uses the existing Evolution provider's checkpoint/runtime contract, not its
legacy padded/thresholded/merged rows (those discard exact input provenance).
"""
from fractions import Fraction
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

from .artifacts import artifact_key
from .evidence_audio import prepare_asr_pcm, _pcm_source_coordinate, _rat
from .evolution_perception import YAMNET_SHA256, YAMNET_REVISION

WINDOW_SAMPLES = 15600
HOP_SAMPLES = 7680
MAX_SAMPLES = 480000
MAX_WINDOWS = 64
MAX_SECONDS = 30

def _window_ranges(n):
    if type(n) is not int or not 0 <= n <= MAX_SAMPLES:
        raise ValueError("PCM sample count outside bounded scope")
    return [(i, i+WINDOW_SAMPLES) for i in range(0, n-WINDOW_SAMPLES+1, HOP_SAMPLES)]

def _unknown_edges(scope, rows):
    cursor = Fraction(scope[0])
    unknown = []
    for row in rows:
        a,b = Fraction(*row["start_ms"]),Fraction(*row["end_ms"])
        if cursor < a:
            unknown.append({"start_ms":_rat(cursor),"end_ms":_rat(a),"reason":"no_full_model_input"})
        cursor = max(cursor,b)
    if cursor < scope[1]:
        unknown.append({"start_ms":_rat(cursor),"end_ms":_rat(scope[1]),"reason":"no_full_model_input"})
    return unknown

def _verified_pcm(pcm, prep):
    import numpy as np
    if (prep.get("schema") != "chomp-asr-pcm/1" or prep.get("state") != "prepared_not_sent"
            or prep.get("sample_rate") != 16000 or prep.get("sample_format") != "float32_le_mono"
            or prep.get("vad") != "not_applied"):
        raise ValueError("verified continuous PCM required")
    if (not isinstance(pcm,np.ndarray) or pcm.dtype.str != "<f4" or pcm.ndim != 1
            or not pcm.flags.c_contiguous or pcm.flags.writeable or not np.isfinite(pcm).all()):
        raise ValueError("immutable finite mono float32 PCM required")
    n = len(pcm)
    _window_ranges(n)
    if (prep.get("pcm_samples") != n or prep.get("pcm_bytes") != pcm.nbytes
            or prep.get("pcm_sha256") != sha256(pcm.tobytes()).hexdigest()):
        raise ValueError("PCM receipt payload mismatch")
    a,b = _pcm_source_coordinate(prep,0),_pcm_source_coordinate(prep,n)
    if (b != Fraction(*prep["canonical_end_ms"]) or not prep["scope_ms"][0] <= a < b <= prep["scope_ms"][1]
            or prep.get("source_stat_before") != prep.get("source_stat_after")
            or not prep["source_stat_before"] or prep["native_coverage"] != [{"start_ms":_rat(prep["scope_ms"][0]),"end_ms":_rat(prep["scope_ms"][1]),"status":"decoded"}]
            or not prep["native_coverage"] or prep.get("errors") or prep.get("stream_index") is None):
        raise ValueError("PCM scope or source clock mismatch")
    return n

def score_prepared_yamnet(pcm, prep, model_path):
    """Reuse an already verified PCM payload; no second decode or model download."""
    import numpy as np
    r = {"schema":"chomp-audio-semantics/1","source_id":prep["source_id"],
         "source_binding":prep["source_binding"],"scope_ms":list(prep["scope_ms"]),
         "stream_index":prep.get("stream_index"),"audio_stream_ordinal":prep["audio_stream_ordinal"],
         "origin_us":prep["origin_us"],"pcm_sha256":prep.get("pcm_sha256"),
         "pcm_samples":prep.get("pcm_samples"),"sample_rate":16000,
         "pcm_clock_status":"unverified","state":"unknown","errors":[],"observations":[],
         "missing":[],"model":{"sha256":YAMNET_SHA256,"revision":YAMNET_REVISION},
         "window_samples":WINDOW_SAMPLES,"hop_samples":HOP_SAMPLES,
         "label_score_semantics":"raw_uncalibrated_multilabel_scores_not_event_truth",
         "attribution":"unknown_mixed_selected_audio_track",
         "event_onset_offset":"unverified_within_input_window",
         "absence_inference":"not_supported","editorial_value":"not_assessed",
         "salience":None,"confidence":None,"anchor_proposal":None}
    deadline=monotonic()+MAX_SECONDS
    try:
        n = _verified_pcm(pcm, prep)
        r["pcm_clock_status"]="verified_input_sample_grid"
        ranges = _window_ranges(n)
        if not ranges:
            raise ValueError("no_complete_model_input_window")
        if len(ranges)>MAX_WINDOWS:
            raise ValueError("model_window_budget_exceeded")
        path = Path(model_path)
        if not path.is_file():
            raise ValueError("pinned_model_unavailable")
        if path.stat().st_size != 4_126_810:
            raise ValueError("pinned_model_size_mismatch")
        model_bytes=path.read_bytes()
        if sha256(model_bytes).hexdigest()!=YAMNET_SHA256:
            raise ValueError("pinned_model_hash_mismatch")
        # Interpreter consumes the verified bytes, not a reopened mutable path.
        from ai_edge_litert.interpreter import Interpreter
        from io import BytesIO
        with ZipFile(BytesIO(model_bytes)) as zip_file:
            label_bytes=zip_file.read("yamnet_label_list.txt")
        labels=label_bytes.decode("utf8").splitlines()
        if len(labels)!=521 or any(not label for label in labels):
            raise ValueError("model_label_map_mismatch")
        r["model"].update({"runtime":version("ai-edge-litert"),"backend":"LiteRT CPU threads=2",
             "label_map_sha256":sha256(label_bytes).hexdigest(),"labels_in_class_id_order":labels})
        engine=Interpreter(model_content=model_bytes,num_threads=2,experimental_delegates=[])
        engine.allocate_tensors()
        ins,outs=engine.get_input_details(),engine.get_output_details()
        if (len(ins)!=1 or len(outs)!=1 or tuple(ins[0]["shape"])!=(WINDOW_SAMPLES,)
                or tuple(outs[0]["shape"])!=(1,521) or ins[0]["dtype"]!=np.float32 or outs[0]["dtype"]!=np.float32):
            raise ValueError("pinned_model_io_contract_mismatch")
        for i,j in ranges:
            if monotonic()>=deadline:
                raise ValueError("observation_time_budget_exceeded")
            x = pcm[i:j]
            h = sha256(x.tobytes()).hexdigest()
            engine.set_tensor(ins[0]["index"],x)
            delivered=engine.get_tensor(ins[0]["index"])
            if delivered.shape != (WINDOW_SAMPLES,) or delivered.dtype!=np.float32 or sha256(delivered.tobytes()).hexdigest()!=h:
                raise ValueError("model_input_tensor_payload_mismatch")
            engine.invoke()
            raw=engine.get_tensor(outs[0]["index"])
            if raw.shape!=(1,521) or not np.isfinite(raw).all() or not ((0<=raw)&(raw<=1)).all():
                raise ValueError("invalid_model_output_scores")
            a,b=_pcm_source_coordinate(prep,i),_pcm_source_coordinate(prep,j)
            key=artifact_key(["yamnet-input/1",prep["source_id"],prep["stream_index"],YAMNET_SHA256,
                              _rat(a),_rat(b),h])
            r["observations"].append({"id":key,"kind":"audio_class_scores","start_ms":_rat(a),"end_ms":_rat(b),
                 "pcm_sample_range":[i,j],"input_pcm_sha256":h,"tensor_payload_verified":True,
                 "raw_scores_class_id_order":[float(z) for z in raw[0]],"salience":None,"confidence":None,
                 "attribution":"unknown","event_onset_offset":"unverified","anchor_proposal":None})
        r["state"]="observed_model_scores"
    except Exception as exc:
        r["errors"].append(type(exc).__name__+": "+str(exc)[:240])
        if r["observations"]:
            r["state"]="partial_model_scores"
    r["missing"]=_unknown_edges(r["scope_ms"],r["observations"])
    return r

def observe_yamnet(source, source_id, scope, model_path, audio_stream=0):
    """Prepare one bounded source scope then observe full, unpadded windows."""
    pcm,prep=prepare_asr_pcm(source,source_id,scope,audio_stream)
    return score_prepared_yamnet(pcm,prep,model_path)


