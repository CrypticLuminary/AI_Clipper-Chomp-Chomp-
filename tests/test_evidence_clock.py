from fractions import Fraction
from hashlib import sha256
from chomp.evidence_clock import coordinate, frame_receipt, delivery_receipt, response_receipt, enabled


def test_exact_clock_and_identity():
    assert coordinate(1001, Fraction(1, 30000), 1000) == Fraction(971, 30)
    trace = {"stream_index": 0, "origin_us": 1000, "unmatched_ms": [33],
             "frames": {"F0": {"pts": 1001, "time_base": [1, 30000],
                              "requested_ms": [32], "image_index": 0}}}
    one = frame_receipt(trace, "sha256:" + "a"*64)
    row = one["observations"]["F0"]
    assert row["canonical_ms"] == [971, 30] and row["rounded_ms"] == 32
    trace["frames"]["F1"] = trace["frames"].pop("F0")
    assert frame_receipt(trace, "sha256:" + "a"*64)["observations"]["F1"]["observation_id"] == row["observation_id"]
    assert frame_receipt(trace, "sha256:" + "b"*64)["observations"]["F1"]["observation_id"] != row["observation_id"]


def test_delivery_does_not_invent_media_processing():
    payload = {"model":"test", "messages":[{"content":[{"type":"text","text":"F0"},
        {"type":"image_url", "image_url":{"url":"data:image/png;base64,YWJj"}}]}]}
    receipt = delivery_receipt(payload)
    assert receipt["ordered_images"] == [{"part_index":1, "sha256":sha256(b"abc").hexdigest(), "bytes":3}]
    assert receipt["server_processed_media"] is None and receipt["state"] == "prepared"
    assert response_receipt(receipt, {"choices":[{"finish_reason":"stop"}],"usage":{"prompt_tokens":12}},
                            state="server_response")["server_processed_media"] is None
    payload["messages"][0]["content"][0]["text"] = "F1"
    assert delivery_receipt(payload)["request_sha256"] != receipt["request_sha256"]


def test_opt_in(monkeypatch):
    monkeypatch.delenv("CHOMP_EVIDENCE_CLOCK", raising=False)
    assert not enabled()
    monkeypatch.setenv("CHOMP_EVIDENCE_CLOCK", "1")
    assert enabled()
