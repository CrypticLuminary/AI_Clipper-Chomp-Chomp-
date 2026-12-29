from hashlib import sha256

from chomp.studio.campaign import validate
from chomp.studio.campaign_import import extract_documents
from chomp.studio.video_review import overlay_result, overlay_times, receipt


def test_merged_tags_preserve_each_document_evidence():
    first = b"Use #first and #shared.\nInclude @one."
    second = b"Use #second and #shared.\nInclude @two."
    result = extract_documents([("one.txt", first), ("two.txt", second)])
    profile = validate(result["profile"])
    rules = {rule["target"]: rule for rule in profile["rules"]}
    for target, values in (("post.hashtags", ["#first", "#shared", "#second"]),
                           ("post.mentions", ["@one", "@two"])):
        rule = rules[target]
        assert rule["value"] == values
        assert rule["state"] == "proposed"
        assert [(item["locator"], item["sha256"]) for item in rule["evidence"]] == [
            ("one.txt", sha256(first).hexdigest()),
            ("two.txt", sha256(second).hexdigest()),
        ]
        assert all(item["authority"] == "user_supplied" for item in rule["evidence"])
    assert profile["approval"]["approved_at"] is None


def test_overlay_samples_stay_inside_renderer_steady_intervals():
    title = overlay_times(10000)
    cta = overlay_times(10000, closing=True)
    assert len(title) == len(set(title)) == 3
    assert len(cta) == len(set(cta)) == 3
    assert all(80 < t < 1750 - 120 for t in title)
    assert all(7200 + 80 < t < 10000 - 120 for t in cta)
    assert overlay_times(200) == []


def test_overlay_matching_never_combines_frames_or_accepts_empty_text():
    times = [100, 200, 300]
    partial = overlay_result("Watch the show", times,
                             {100: "Watch the show", 200: "Watch the", 300: "show"})
    assert (partial["matched_count"], partial["sample_count"], partial["outcome"], partial["matched"]) == (1, 3, "partial", False)
    for text, observed in (("Watch", {}), ("!!!", {100: "anything"})):
        result = overlay_result(text, times, observed)
        assert result["outcome"] == "missing" and not result["matched"]
    result = overlay_result("Watch the show", times, {at: "WATCH THE SHOW!" for at in times})
    assert result["matched"] and result["outcome"] == "fully_sampled"
    assert result["matched_count"] == result["sample_count"] == 3


def test_overlay_receipt_invalidates_single_frame_cache(tmp_path):
    from chomp.artifacts import artifact_key
    row = {"onscreen_title": "A title", "closing_cta": "A CTA"}
    old = tmp_path / ("ocr-" + artifact_key(["overlays-v1", "hash", "A title", "A CTA"]) + ".json")
    assert receipt(tmp_path, "hash", row) != old


def test_inspection_reports_partial_and_does_not_reuse_old_receipt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from chomp.artifacts import artifact_key
    from chomp.studio import video_review

    data = b"fixture video bytes"
    (tmp_path / "clip.mp4").write_bytes(data)
    digest = sha256(data).hexdigest()
    row = {"preview": str(tmp_path / "clip.mp4"), "artifact_sha256": {"preview": digest},
           "media_duration_ms": 10000, "onscreen_title": "A title", "closing_cta": "Watch now"}
    old = tmp_path / ("ocr-" + artifact_key(["overlays-v1", digest, "A title", "Watch now"]) + ".json")
    old.write_text('{"state":"sampled","title":{"matched":true}}')
    store = SimpleNamespace(root=tmp_path, clip=lambda *args: row, folder=lambda *args: tmp_path)
    monkeypatch.setattr(video_review, "os", SimpleNamespace(name="nt"))
    def read_labels(video, times, full_frame):
        assert full_frame and len(times) == 6
        return {at: ("A title" if at == times[0] else "Watch now" if at >= 7000 else "") for at in times}
    monkeypatch.setattr(video_review, "read_labels", read_labels)
    result = video_review.inspect_clip(store, "job", 1)
    assert result["title"]["outcome"] == "partial"
    assert result["title"]["matched_count"] == 1 and not result["title"]["matched"]
    assert result["cta"]["outcome"] == "fully_sampled"
    assert result["cta"]["matched_count"] == 3 and result["cta"]["matched"]
