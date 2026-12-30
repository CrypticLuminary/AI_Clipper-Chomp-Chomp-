"""Bounded native decoded audio clock; not ASR, resampling or semantic evidence."""
from fractions import Fraction
from pathlib import Path
import re
from time import monotonic

from .artifacts import artifact_key
from .evidence_clock import coordinate

MAX_SCOPE_MS = 300_000
MAX_FRAMES = 100_000
MAX_SECONDS = 45

def _rat(value):
    q = Fraction(value)
    return [q.numerator, q.denominator]

def _coverage(intervals, scope):
    """Disjoint source-time partition, including overlap ambiguity."""
    lo, hi = map(Fraction, scope)
    changes = {lo: 0, hi: 0}
    for a, b in intervals:
        a, b = max(lo, a), min(hi, b)
        if a >= b:
            continue
        changes[a] = changes.get(a, 0) + 1
        changes[b] = changes.get(b, 0) - 1
    depth = 0
    rows = []
    points = sorted(changes)
    for a, b in zip(points, points[1:]):
        depth += changes[a]
        status = ("unverified", "decoded")[depth] if depth < 2 else "overlap_ambiguous"
        if rows and rows[-1][2] == status and rows[-1][1] == a:
            rows[-1] = (rows[-1][0], b, status)
        else:
            rows.append((a, b, status))
    return [{"start_ms": _rat(a), "end_ms": _rat(b), "status": status} for a, b, status in rows]

def _frame_span(frame, origin_us, source_id, index):
    """Native decoded samples have a sample-rate clock, never ASR word timestamps."""
    if frame.pts is None or frame.time_base is None or not frame.sample_rate or not frame.samples:
        return None
    time_base = Fraction(frame.time_base)
    if time_base <= 0 or frame.sample_rate <= 0 or frame.samples <= 0:
        return None
    start = coordinate(frame.pts, time_base, origin_us)
    end = start + Fraction(1000 * frame.samples, frame.sample_rate)
    row = {"pts": frame.pts, "time_base": _rat(time_base),
           "sample_rate": frame.sample_rate, "samples_per_channel": frame.samples,
           "native_sample_range": [0, frame.samples],
           "canonical_start_ms": _rat(start), "canonical_end_ms": _rat(end)}
    row["observation_id"] = artifact_key(["audio-frame/1", source_id, index, origin_us, row])
    return row, start, end

def inspect_audio_clock(source, source_id, scope, audio_stream=0):
    """Decode a bounded local span using an already-bound caller source id.

    Scope is half-open canonical milliseconds; audio_stream is audio ordinal.
    No audio is written, no resampling, no content rehash. Caller is responsible
    for authentic source identity (e.g. an existing source_identity_scope).
    Missing PTS, decode failure, and uncovered time are explicitly unknown.
    """
    if not isinstance(source_id, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", source_id):
        raise ValueError("source_id must be a caller-bound lowercase sha256 identity")
    if (not isinstance(scope, (tuple, list)) or len(scope) != 2 or
            any(type(x) is not int for x in scope)):
        raise ValueError("scope must contain integer canonical milliseconds")
    lo, hi = scope
    if lo < 0 or hi <= lo or hi - lo > MAX_SCOPE_MS:
        raise ValueError("scope must be positive and at most five minutes")
    if type(audio_stream) is not int or audio_stream < 0:
        raise ValueError("audio_stream must be nonnegative ordinal")
    source = Path(source)
    if not source.is_file():
        raise ValueError("source must be an existing local file")
    def stat():
        f = source.stat()
        return (f.st_dev, f.st_ino, f.st_size, f.st_mtime_ns)
    before = stat()
    receipt = {"schema": "chomp-audio-clock/1", "source_id": source_id,
               "source_binding": "caller_supplied_not_rehashed",
               "audio_stream_ordinal": audio_stream, "stream_index": None,
               "origin_us": None, "origin_policy": "container_start_or_zero",
               "origin_status": "unknown", "timeline_epoch_status": "not_validated",
               "presentation_regressions": 0, "source_stat_before": list(before), "source_stat_after": None,
               "scope_ms": [lo, hi], "spans": [], "coverage": [],
               "unknown_frame_count": 0, "decoded_frame_count": 0,
               "termination": "not_started", "errors": [],
               "asr_clock": {"status": "unverified", "reason": "native decoded PCM only; resampling/VAD/ASR mapping not observed"}}
    intervals = []
    previous_start = None
    deadline = monotonic() + MAX_SECONDS
    try:
        import av
        with av.open(str(source)) as container:
            origin = container.start_time if container.start_time is not None else 0
            receipt["origin_us"] = origin
            receipt["container_start_time_present"] = container.start_time is not None
            receipt["origin_status"] = "container_metadata" if container.start_time is not None else "zero_fallback_unverified"
            if audio_stream >= len(container.streams.audio):
                receipt["termination"] = "audio_stream_absent"
            else:
                stream = container.streams.audio[audio_stream]
                receipt["stream_index"] = stream.index
                receipt["stream_time_base"] = _rat(stream.time_base) if stream.time_base else None
                receipt["stream_start_pts"] = stream.start_time
                # Seek in the selected stream's absolute presentation clock.
                # No unbounded fallback if the source cannot seek.
                if lo:
                    if not stream.time_base:
                        raise ValueError("stream seek time base unavailable")
                    offset = (Fraction(lo, 1000) + Fraction(origin, 1_000_000)) / Fraction(stream.time_base)
                    container.seek(offset.numerator // offset.denominator, stream=stream, backward=True, any_frame=False)
                receipt["termination"] = "eof"
                for frame in container.decode(stream):
                    if monotonic() >= deadline or receipt["decoded_frame_count"] >= MAX_FRAMES:
                        receipt["termination"] = "resource_limit"
                        break
                    receipt["decoded_frame_count"] += 1
                    item = _frame_span(frame, origin, source_id, stream.index)
                    if item is None:
                        receipt["unknown_frame_count"] += 1
                        continue
                    row, a, b = item
                    if previous_start is not None and a < previous_start:
                        receipt["presentation_regressions"] += 1
                    previous_start = a
                    if a >= hi:
                        receipt["termination"] = "first_frame_at_or_after_scope_end"
                        break
                    if b <= lo:
                        continue
                    receipt["spans"].append(row)
                    intervals.append((a, b))
    except InterruptedError:
        raise
    except Exception as exc:
        receipt["errors"].append(type(exc).__name__ + ": " + str(exc)[:240])
        receipt["termination"] = "decode_or_access_failure"
    try:
        receipt["source_stat_after"] = list(stat())
    except InterruptedError:
        raise
    except OSError:
        receipt["source_stat_after"] = None
    if list(before) != receipt["source_stat_after"]:
        receipt["errors"].append("source_stat_changed_or_unavailable")
        receipt["termination"] = "source_changed"
        receipt["spans"].clear()
        intervals.clear()
    if receipt["presentation_regressions"]:
        receipt["timeline_epoch_status"] = "regression_observed_unknown_epoch"
        intervals.clear()  # raw PTS retained, canonical coverage cannot distinguish epochs
    elif receipt["unknown_frame_count"]:
        receipt["timeline_epoch_status"] = "unknown_frame_clock"
    receipt["coverage"] = _coverage(intervals, scope)
    receipt["coverage_status"] = (
        "decoded_native_spans" if all(x["status"] == "decoded" for x in receipt["coverage"])
        and not receipt["unknown_frame_count"] and not receipt["errors"]
        and receipt["termination"] not in ("resource_limit", "audio_stream_absent")
        else "partial_or_unknown")
    return receipt


# PyAV AudioResampler accepts None to flush delayed output. The emitted
# sample lattice is verified independently of its filter's acoustic support.
# https://pyav.org/docs/stable/api/audio.html
# https://ffmpeg.org/doxygen/7.0/group__lswr.html
MAX_ASR_SCOPE_MS = 30_000
MAX_NATIVE_DURATION_MS = 32_000

def _ceil(q):
    return -(-q.numerator // q.denominator)

def _pcm_source_coordinate(receipt, sample_index):
    """Return exact *coordinate* of a sample boundary, not ASR alignment accuracy."""
    if receipt.get("state") != "prepared_not_sent":
        raise ValueError("PCM preparation was not successful")
    if type(sample_index) is not int or not 0 <= sample_index <= receipt["pcm_samples"]:
        raise ValueError("sample index outside prepared PCM")
    return Fraction(*receipt["canonical_start_ms"]) + Fraction(sample_index * 1000, receipt["sample_rate"])

def prepare_asr_pcm(source, source_id, scope, audio_stream=0, sample_rate=16000):
    """Prepare one contiguous model-neutral mono float32 ASR input in RAM.

    No model call; no internal VAD; no silence packing or guessed timestamps.
    Exact origin anchored to the first verified native decoded frame; rebase
    input frame PTS to its contiguous sample index solely for the resampler.
    Return (immutable ndarray, receipt) or (None, explicit unknown receipt).
    The sample grid is exact; the resampling kernel spans multiple source
    samples and its precise acoustic support/codec seek warm-up are unverified.
    """
    from hashlib import sha256
    if not isinstance(source_id, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", source_id):
        raise ValueError("source_id must be a caller-bound lowercase sha256 identity")
    if (not isinstance(scope, (list, tuple)) or len(scope) != 2
            or any(type(x) is not int for x in scope)):
        raise ValueError("scope must contain integer canonical milliseconds")
    lo, hi = scope
    if lo < 0 or hi <= lo or hi - lo > MAX_ASR_SCOPE_MS:
        raise ValueError("scope must be positive and at most 30 seconds")
    if type(audio_stream) is not int or audio_stream < 0 or sample_rate != 16000:
        raise ValueError("nonnegative audio ordinal and 16000 Hz required")
    source = Path(source)
    if not source.is_file():
        raise ValueError("source must be an existing local file")
    def stat():
        f = source.stat()
        return (f.st_dev, f.st_ino, f.st_size, f.st_mtime_ns)
    before = stat()
    r = {"schema": "chomp-asr-pcm/1", "source_id": source_id,
         "source_binding": "caller_supplied_not_rehashed",
         "source_stat_before": list(before), "source_stat_after": None,
         "scope_ms": [lo, hi], "audio_stream_ordinal": audio_stream,
         "stream_index": None, "sample_rate": sample_rate, "sample_format": "float32_le_mono",
         "state": "unknown_not_sent", "asr_delivery": "not_sent",
         "word_alignment": "unverified_no_asr", "vad": "not_applied",
         "origin_policy": "container_start_or_zero", "origin_us": None,
         "origin_status": "unknown", "timeline_epoch_status": "not_validated",
         "presentation_regressions": 0, "preroll_frames_decoded_not_fed": 0,
         "native_frames": [], "output_frames": [], "errors": [],
         "resampler_delay": "flush_not_observed",
         "resample_filter_support": "unverified", "decoder_seek_preroll": "not_verified",
         "preroll_policy": "frames_ending_before_scope_decoded_not_fed_to_resampler"}
    intervals, chunks = [], []
    origin = last = native_rate = previous_start = None
    total_in = total_out = 0
    flush_samples = 0
    deadline = monotonic() + MAX_SECONDS
    pcm = None
    try:
        import av
        import numpy as np
        r["pyav_version"] = av.__version__
        r["library_versions"] = {k: list(v) for k,v in av.library_versions.items()}
        with av.open(str(source)) as container:
            r["origin_us"] = container.start_time if container.start_time is not None else 0
            r["container_start_time_present"] = container.start_time is not None
            r["origin_status"] = "container_metadata" if container.start_time is not None else "zero_fallback_unverified"
            if audio_stream >= len(container.streams.audio):
                raise ValueError("audio_stream_absent")
            stream = container.streams.audio[audio_stream]
            r["stream_index"] = stream.index
            r["stream_time_base"] = _rat(stream.time_base) if stream.time_base else None
            r["stream_start_pts"] = stream.start_time
            if lo:
                if not stream.time_base:
                    raise ValueError("stream_seek_time_base_unavailable")
                # Decode a bounded pre-roll to reduce codec seek warm-up effects.
                seek_ms = max(0, lo - 500)
                off = (Fraction(seek_ms, 1000) + Fraction(r["origin_us"], 1_000_000)) / Fraction(stream.time_base)
                container.seek(off.numerator // off.denominator, stream=stream, backward=True, any_frame=False)
                r["seek_request_ms"] = seek_ms
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=sample_rate)
            def consume(outputs, phase):
                nonlocal total_out, flush_samples
                for out in outputs:
                    if (out.pts is None or out.time_base is None or
                        Fraction(out.pts) * Fraction(out.time_base) != Fraction(total_out, sample_rate)):
                        raise ValueError("noncontiguous_resampler_output_pts")
                    if out.sample_rate != sample_rate or out.samples <= 0:
                        raise ValueError("unexpected_resampler_output_format")
                    arr = out.to_ndarray()
                    if arr.shape != (1, out.samples) or arr.dtype != np.float32 or not np.isfinite(arr).all():
                        raise ValueError("unexpected_resampler_output_array")
                    if total_out + out.samples > (MAX_NATIVE_DURATION_MS * sample_rate // 1000 + 64):
                        raise ValueError("resampler_output_limit")
                    chunks.append(arr.reshape(-1).copy())
                    r["output_frames"].append({"pts": out.pts, "time_base": _rat(out.time_base),
                        "samples": out.samples, "output_sample_range": [total_out, total_out + out.samples],
                        "phase": phase})
                    total_out += out.samples
                    if phase == "flush":
                        flush_samples += out.samples
            r["decoded_frame_count"] = 0
            for frame in container.decode(stream):
                r["decoded_frame_count"] += 1
                if monotonic() >= deadline or r["decoded_frame_count"] > MAX_FRAMES:
                    raise ValueError("decode_budget_exceeded")
                item = _frame_span(frame, r["origin_us"], source_id, stream.index)
                if item is None:
                    r["timeline_epoch_status"] = "unknown_frame_clock"
                    raise ValueError("native_frame_clock_unknown")
                row, a, b = item
                if previous_start is not None and a < previous_start:
                    r["presentation_regressions"] += 1
                    r["timeline_epoch_status"] = "regression_observed_unknown_epoch"
                    raise ValueError("native_presentation_regression")
                previous_start = a
                if a >= hi:
                    break
                if b <= lo:
                    r["preroll_frames_decoded_not_fed"] += 1
                    continue
                intervals.append((a,b))
                r["native_frames"].append(row)
                if origin is None:
                    origin, native_rate = a, frame.sample_rate
                    r["native_format"] = str(frame.format.name)
                    r["native_layout"] = str(frame.layout.name)
                elif a != last or frame.sample_rate != native_rate:
                    raise ValueError("native_discontinuity_or_rate_change")
                if str(frame.format.name) != r["native_format"] or str(frame.layout.name) != r["native_layout"]:
                    raise ValueError("native_format_or_layout_change")
                last = b
                if last - origin > MAX_NATIVE_DURATION_MS:
                    raise ValueError("native_context_limit")
                row["contiguous_input_sample_range"] = [total_in, total_in + frame.samples]
                frame.pts = total_in
                frame.time_base = Fraction(1, native_rate)
                total_in += frame.samples
                consume(resampler.resample(frame), "feed")
            if origin is None or origin > lo or last < hi:
                raise ValueError("native_scope_uncovered")
            r["output_samples_before_flush"] = total_out
            r["resampler_delay"] = "flush_in_progress"
            consume(resampler.resample(None), "flush")
            r["resampler_delay"] = "flush_observed_not_direct_swr_delay"
            r["flush_samples"] = flush_samples
            r["native_sample_rate"] = native_rate
            r["native_samples_per_channel"] = total_in
            r["native_start_ms"] = _rat(origin)
            r["native_end_ms"] = _rat(last)
            r["resampled_total_samples"] = total_out
            nominal = Fraction(total_in * sample_rate, native_rate)
            r["nominal_output_samples"] = _rat(nominal)
            r["output_count_minus_nominal_samples"] = _rat(total_out - nominal)
            if abs(total_out - nominal) > 1:
                raise ValueError("resampler_count_disagrees_with_native_duration")
            # Keep complete sample cells inside the requested half-open scope.
            first = _ceil((Fraction(lo)-origin) * sample_rate / 1000)
            stop_q = (Fraction(hi)-origin) * sample_rate / 1000
            stop = stop_q.numerator // stop_q.denominator
            if not 0 <= first < stop <= total_out:
                raise ValueError("resampled_scope_not_covered")
            raw = np.concatenate(chunks)[first:stop].astype("<f4", copy=False).tobytes()
            pcm = np.frombuffer(raw, dtype="<f4")
            r.update({"resampled_sample_range": [first, stop], "pcm_samples": len(pcm),
                "pcm_bytes": len(raw), "pcm_sha256": sha256(raw).hexdigest(),
                "canonical_start_ms": _rat(origin + Fraction(first * 1000, sample_rate)),
                "canonical_end_ms": _rat(origin + Fraction(stop * 1000, sample_rate)),
                "trim_policy": "complete_resampled_sample_cells_inside_scope",
                "state": "prepared_not_sent"})
    except InterruptedError:
        raise
    except Exception as exc:
        if r["resampler_delay"] != "flush_observed_not_direct_swr_delay":
            r["resampler_delay"] = "flush_failed_or_not_reached"
        r["errors"].append(type(exc).__name__ + ": " + str(exc)[:240])
        pcm = None
    try:
        r["source_stat_after"] = list(stat())
    except InterruptedError:
        raise
    except OSError:
        r["source_stat_after"] = None
    if r["source_stat_after"] != list(before):
        r["errors"].append("source_stat_changed")
        pcm = None
        intervals.clear()
        r["native_frames"].clear()
        r["output_frames"].clear()
    if pcm is None:
        r["state"] = "unknown_not_sent"
        for k in ("pcm_sha256","pcm_bytes","pcm_samples","canonical_start_ms","canonical_end_ms","resampled_sample_range"):
            r.pop(k, None)
    if r["presentation_regressions"]:
        intervals.clear()
    r["native_coverage"] = _coverage(intervals, scope)
    return pcm, r

