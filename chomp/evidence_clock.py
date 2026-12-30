"""Experimental source-clock and delivery receipts (not semantic evidence)."""
from fractions import Fraction
from hashlib import sha256
import json
import os
from .artifacts import artifact_key


def degraded_receipt(schema, exc):
    return {"schema": schema, "state": "degraded", "error_type": type(exc).__name__}


def enabled():
    return os.getenv("CHOMP_EVIDENCE_CLOCK") == "1"


def coordinate(pts, time_base, origin_us):
    """Canonical millisecond rational, with the original PTS retained separately."""
    return Fraction(pts) * Fraction(time_base) * 1000 - Fraction(origin_us, 1000)


def native_sample(source_id, stream_index, origin_us, pts, time_base, requested_ms):
    exact = coordinate(pts, time_base, origin_us)
    tb = [time_base.numerator, time_base.denominator]
    return {"observation_id": artifact_key(["frame/1", source_id, stream_index, pts, tb, origin_us]),
            "source_id": source_id, "stream_index": stream_index, "origin_us": origin_us,
            "pts": pts, "time_base": tb, "canonical_ms": [exact.numerator, exact.denominator],
            "rounded_ms": round(exact), "requested_ms": list(requested_ms)}


def frame_receipt(trace, source_id, scope=None):
    """Map existing packet F IDs to stable native presentation observations."""
    rows = {}
    for key, row in trace["frames"].items():
        rows[key] = native_sample(source_id, trace["stream_index"], trace["origin_us"], row["pts"],
                                  Fraction(*row["time_base"]), row["requested_ms"])
        rows[key].update(image_index=row["image_index"], source_size=row.get("source_size"),
                         image_xywh=row.get("image_xywh"))
        if scope is not None:
            exact = Fraction(*rows[key]["canonical_ms"])
            rows[key]["exact_in_scope"] = scope[0] <= exact < scope[1]
    from collections import Counter
    counts = Counter(r["observation_id"] for r in rows.values())
    return {"schema": "chomp-clock/1", "state": "available", "source_id": source_id, "stream_index": trace["stream_index"],
            "origin_us": trace["origin_us"], "origin_policy": "container_start_or_zero",
            "origin_present": trace.get("origin_present"), "identity_scope": "presentation_coordinate_not_pixel_identity",
            "scope_ms": list(scope) if scope is not None else None,
            "duplicate_presentation_ids": sorted(k for k,n in counts.items() if n>1),
            "selection_policy": "first_rounded_presentation_at_or_after_target",
            "observations": rows, "unique_native_observations": len(counts),
            "distinct_presentation_id_count": len(counts),
            "unmatched_ms": list(trace["unmatched_ms"]), "coverage": "sampled_points_only"}


def delivery_receipt(payload):
    """Client serialization only; neither receipt nor prompt tokens prove image processing."""
    parts = payload["messages"][0]["content"]
    import base64
    images = []
    for i, part in enumerate(parts):
        if part.get("type") == "image_url":
            uri = part["image_url"]["url"]
            raw = base64.b64decode(uri.split(",", 1)[1], validate=True)
            images.append({"part_index": i, "sha256": sha256(raw).hexdigest(), "bytes": len(raw)})
    return {"schema": "chomp-delivery/1", "model": payload["model"],
            "request_sha256": sha256(json.dumps(payload, allow_nan=False).encode()).hexdigest(),
            "ordered_images": images, "image_count": len(images),
            "server_processed_media": None, "state": "prepared"}


def response_receipt(receipt, result=None, *, state):
    if receipt is not None:
        if receipt.get("state") == "degraded":
            receipt["transport_state"] = state
        else:
            receipt["state"] = state
        if isinstance(result, dict):
            receipt["usage"] = result.get("usage")
            choices = result.get("choices")
            first = choices[0] if isinstance(choices, list) and choices else None
            receipt["finish_reason"] = first.get("finish_reason") if isinstance(first, dict) else None
    return receipt
