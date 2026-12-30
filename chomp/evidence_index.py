"""Source-scoped evidence index, experimental and non-semantic."""
from dataclasses import dataclass
from fractions import Fraction
import json
import re
from .artifacts import artifact_key
from .evidence_clock import native_sample


@dataclass(frozen=True)
class EvidenceObservation:
    id: str
    modality: str
    kind: str
    start: Fraction
    end: Fraction
    detail_json: str

    @property
    def point(self):
        return self.start == self.end

    def as_dict(self):
        return {"id": self.id, "modality": self.modality, "kind": self.kind,
                "start_ms": [self.start.numerator, self.start.denominator],
                "end_ms": [self.end.numerator, self.end.denominator],
                "point": self.point, "detail": json.loads(self.detail_json)}


@dataclass(frozen=True)
class EvidenceIndex:
    source_id: str
    scope: tuple
    observations: tuple
    coverage_json: str

    def __post_init__(self):
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", self.source_id):
            raise ValueError("Invalid source identity")
        left, right = self.scope
        if type(left) is not int or type(right) is not int or not 0 <= left < right:
            raise ValueError("Invalid scope")
        ids = set()
        previous = None
        for obs in self.observations:
            if obs.id in ids or not left <= obs.start <= obs.end <= right or obs.start >= right:
                raise ValueError("Duplicate or out-of-scope observation")
            if previous is not None and obs.start < previous:
                raise ValueError("Unsorted observations")
            ids.add(obs.id)
            previous = obs.start

    def query(self, left, right, *, modality=None, limit=1024, contained=False):
        if not self.scope[0] <= left < right <= self.scope[1] or type(limit) is not int or not 1 <= limit <= 1024:
            raise ValueError("Invalid query")
        out = []
        for obs in self.observations:
            if obs.start >= right:
                break
            if modality is not None and modality != obs.modality:
                continue
            match = left <= obs.start if obs.point else (left <= obs.start and obs.end <= right if contained else obs.end > left)
            if match:
                out.append(obs)
                if len(out) == limit:
                    break
        return tuple(out)

    def as_dict(self):
        return {"schema": "chomp-evidence-index/1", "source_id": self.source_id,
                "scope_ms": list(self.scope), "observations": [o.as_dict() for o in self.observations],
                "coverage": json.loads(self.coverage_json)}


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def build_index(source_id, scope, scan, speech, audio_stream, *, audio_clock=None, boundary_speech=()):
    """Only source observations from existing acquisition; no semantic nominations."""
    rows = {}
    duplicate_count = 0
    rejected_out_of_scope = 0
    left, right = scope
    clock = scan.get("source_clock")
    if clock and (clock.get("schema") != "chomp-scan-clock/1" or clock["source_id"] != source_id):
        raise ValueError("Scan schema/source binding differs")
    quarantined = []
    ambiguous = set(clock.get("ambiguous_presentation_ids", ())) if clock else set()
    if clock:
        from collections import Counter
        counts = Counter(sample["observation_id"] for sample in clock["observations"])
        duplicate_count += sum(n-1 for n in counts.values() if n > 1)
        ambiguous.update(k for k,n in counts.items() if n>1)
        uncertain_epoch = bool(clock.get("observed_pts_regressions") or clock.get("ambiguity_id_limit_reached"))
        for sample in clock["observations"]:
            if (sample["source_id"] != source_id or sample["stream_index"] != clock["stream_index"]
                    or sample["origin_us"] != clock["origin_us"]):
                raise ValueError("Visual observation source/stream/origin differs")
            expected = native_sample(source_id, sample["stream_index"], sample["origin_us"], sample["pts"],
                                     Fraction(*sample["time_base"]), sample["requested_ms"])
            if any(sample[k] != expected[k] for k in ("observation_id", "canonical_ms", "rounded_ms")):
                raise ValueError("Visual observation clock/identity differs")
            exact = Fraction(*sample["canonical_ms"])
            if not left <= exact < right:
                rejected_out_of_scope += 1
                continue
            key = sample["observation_id"]
            if uncertain_epoch or key in ambiguous:
                quarantined.append(sample)
                continue
            rows[key] = EvidenceObservation(key, "visual", "sample_point", exact, exact, _json(sample))
    for s in speech:
        if not left <= s.start_ms < s.end_ms <= right or not s.text.strip():
            continue
        detail = {"text": s.text, "speaker_id": s.speaker_id, "audio_stream_ordinal": audio_stream,
                  "provenance": "transcript_estimate", "source_pcm_alignment": "unverified",
                  "transcript_track_binding": "caller_supplied_not_independently_verified",
                  "words": [{"start_ms": w.start_ms, "end_ms": w.end_ms, "text": w.text,
                             "confidence": w.confidence} for w in s.words]}
        key = artifact_key(["speech/1", source_id, s.start_ms, s.end_ms, detail])
        if key in rows:
            duplicate_count += 1
            continue
        rows[key] = EvidenceObservation(key, "speech", "reported_utterance", Fraction(s.start_ms), Fraction(s.end_ms), _json(detail))
    boundary_crossings = sorted({(s.start_ms, s.end_ms) for s in boundary_speech
                                 if s.text.strip() and s.start_ms < right and s.end_ms > left
                                 and not left <= s.start_ms < s.end_ms <= right})
    observations = tuple(sorted(rows.values(), key=lambda o:(o.start, o.end, o.id)))
    coverage = {"visual": {"state": ("ambiguous_clock_epoch" if uncertain_epoch else
                                         "partial_or_unknown" if ambiguous or clock.get("state")=="degraded" else
                                         "sampled_points_only") if clock else "unavailable",
                            "continuous_observation": False, "stream_index": clock.get("stream_index") if clock else None,
                            "origin_us": clock.get("origin_us") if clock else None,
                            "origin_present": clock.get("origin_present") if clock else None,
                            "stock_rounding_disagreements": clock.get("stock_rounding_disagreements") if clock else None,
                            "rounded_end_excluded_native_point": clock.get("rounded_end_excluded_native_point") if clock else None,
                            "observed_pts_regressions": clock.get("observed_pts_regressions") if clock else None,
                            "ambiguous_presentation_ids": sorted(ambiguous),
                            "quarantined_observations": quarantined,
                            "missing_pts_frames": clock.get("missing_pts_frames") if clock else None,
                            "outside_scope_rounded_samples": rejected_out_of_scope},
                "speech": {"state": "reported_segments_only" if any(o.modality=="speech" for o in observations) else "unavailable",
                           "outside_reported_segments": "unknown_not_silence",
                           "boundary_crossings": [{"start_ms": a, "end_ms": b} for a,b in boundary_crossings]},
                "audio": {"state": "not_acquired", "reason": "independent_audio_clock_lane_pending"},
                "duplicate_identity_rows": duplicate_count}
    if audio_clock is not None:
        if (audio_clock.get("schema") != "chomp-audio-clock/1" or audio_clock.get("source_id") != source_id
                or audio_clock.get("audio_stream_ordinal") != audio_stream
                or not left <= audio_clock["scope_ms"][0] < audio_clock["scope_ms"][1] <= right):
            raise ValueError("Audio-clock source/scope differs")
        if clock and audio_clock.get("origin_us") is not None and audio_clock["origin_us"] != clock["origin_us"]:
            raise ValueError("Audio/video canonical origin differs")
        # Coverage is a disjoint partition, not a union asserted without proof.
        cursor = Fraction(audio_clock["scope_ms"][0])
        for row in audio_clock["coverage"]:
            start, end = Fraction(*row["start_ms"]), Fraction(*row["end_ms"])
            if start != cursor or not start < end <= audio_clock["scope_ms"][1] or row["status"] not in {
                    "decoded", "unverified", "overlap_ambiguous"}:
                raise ValueError("Invalid native audio coverage partition")
            cursor = end
        if cursor != audio_clock["scope_ms"][1] or audio_clock["coverage_status"] not in {
                "decoded_native_spans", "partial_or_unknown"}:
            raise ValueError("Incomplete native audio coverage partition")
        if audio_clock["coverage_status"] == "decoded_native_spans" and (
                any(row["status"] != "decoded" for row in audio_clock["coverage"])
                or audio_clock.get("errors") or audio_clock.get("unknown_frame_count")):
            raise ValueError("Inconsistent decoded audio coverage status")
        coverage["audio"] = {"state": "bounded_native_clock_audit_only",
                             "scope_ms": audio_clock["scope_ms"], "coverage": audio_clock["coverage"],
                             "coverage_status": audio_clock["coverage_status"],
                             "asr_clock": "unverified", "outside_audit": "unknown",
                             "acoustic_event_observations": False}
    return EvidenceIndex(source_id, tuple(scope), observations, _json(coverage))
