import pytest

from chomp.studio.campaign_import import extract, import_page


def test_multiple_campaign_documents_and_unreadable_pdf(monkeypatch):
    import sys
    from types import SimpleNamespace
    from chomp.studio.campaign_import import extract_documents
    monkeypatch.setitem(sys.modules, "pypdf", SimpleNamespace(PdfReader=lambda _: SimpleNamespace(
        is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda **kwargs: "Every clip must have an onscreen title.\nUse CTA on screen.")])) )
    result = extract_documents([("brief.pdf", b"%PDF-test"), ("spec.txt", b"Required aspect ratio 9:16.")])
    assert {r["field"]: r["value"] for r in result["settings"]}["aspect"] == "9:16"
    assert any("title" in s.lower() for s in result["review"])
    assert any("cta" in s.lower() for s in result["review"])
    with pytest.raises(ValueError, match="PDF, TXT or Markdown"):
        extract_documents([("bad.exe", b"data")])


def test_extracts_explicit_requirements_without_inventing_others():
    result = extract("Clips must be 15-45 seconds.\nRequired aspect ratio: 9:16.\nCaptions are required.\n#Example")
    values = {row["field"]: row["value"] for row in result["settings"]}
    assert values == {"duration": [15, 45], "aspect": "9:16", "captions": True}
    assert "#Example" in result["brief"]


def test_conflicts_and_negations_are_not_applied():
    result = extract("Clips must be 10-20 seconds\nClips must be 15-45 seconds\nCaptions are not required")
    assert result["conflicts"] == ["duration"]
    assert result["settings"] == []


def test_campaign_page_excludes_scripts_and_uses_safe_transport(monkeypatch):
    from contextlib import contextmanager
    class Response:
        def getheader(self, name, default=""):
            return "text/html"
        def read(self, limit):
            return b"<p>Clips must be 10-20 seconds</p><script>captions must be required</script>"
    @contextmanager
    def opener(url, timeout):
        assert url == "https://example.com/campaign"
        yield Response(), url
    monkeypatch.setattr("chomp.studio.campaign_import.open_media", opener)
    result = import_page("https://example.com/campaign")
    assert [row["field"] for row in result["settings"]] == ["duration"]
    assert "script" not in result["brief"]


def test_rejects_empty_or_large_input():
    for text in ("", "x" * 50001):
        with pytest.raises(ValueError):
            extract(text)


def test_explicit_alternative_sources_remain_individually_unconfirmed():
    from chomp.studio.campaign import validate, check
    from chomp.clipcontrol import ClipControl

    # Abbreviated fixture reflecting campaigns with several specified recordings.
    one = "https://youtu.be/abcdefghijk"
    two = "https://youtu.be/lmnopqrstuv"
    result = extract(f"Approved sources:\n- {one}\n- {two}\nApproved source: {one}")
    profile = validate(result["profile"])
    assert not result["conflicts"]
    assert len(profile["sources"]) == 2
    assert {s["media_id"] for s in profile["sources"]} == {"abcdefghijk", "lmnopqrstuv"}
    assert all(s["rights_state"] == "unknown" and s["evidence"] for s in profile["sources"])
    assert "source" not in {s["field"] for s in result["settings"]}
    with pytest.raises(ValueError, match="rights-confirmed"):
        check(profile, ClipControl(), one)
    profile["sources"][0]["rights_state"] = "confirmed"
    check(profile, ClipControl(), one)
    with pytest.raises(ValueError, match="rights-confirmed"):
        check(profile, ClipControl(), two)
    with pytest.raises(ValueError, match="rights-confirmed"):
        check(profile, ClipControl(), "https://youtu.be/12345678901")


def test_multiple_source_interval_or_ambiguous_sources_fail_closed():
    one, two = "https://youtu.be/abcdefghijk", "https://youtu.be/lmnopqrstuv"
    ambiguous = extract(f"Source: {one}\nSource: {two}")
    assert "source" in ambiguous["conflicts"]
    result = extract(f"Approved sources: {one} {two}\nPermitted source interval 1:00-2:00")
    assert "range" in result["conflicts"]
    assert all(not s["intervals"] for s in result["profile"]["sources"])


def test_social_post_caption_is_not_a_video_subtitle_requirement():
    result = extract("Required social captions: A small surprise #ad")
    assert "captions" not in {s["field"] for s in result["settings"]}
    assert any("social caption" in note.lower() for note in result["review"])


def test_explicit_drive_recording_source_and_mixed_alternatives():
    from chomp.studio.campaign import validate, check
    from chomp.clipcontrol import ClipControl
    drive = "https://drive.google.com/file/d/abcdeFGHIjk_lMnop/view"
    alias = "https://drive.google.com/open?id=abcdeFGHIjk_lMnop"
    yt = "https://youtu.be/abcdefghijk"
    singleton = extract(f"Approved recording: {alias}")
    profile = validate(singleton["profile"])
    assert not singleton["conflicts"]
    assert profile["sources"][0]["platform"] == "google_drive"
    assert profile["sources"][0]["url"] == drive
    assert profile["sources"][0]["rights_state"] == "unknown"
    assert alias in profile["sources"][0]["evidence"][0]["excerpt"]
    mixed = extract(f"Approved sources:\n- {drive}\n- {yt}\nApproved source: {alias}")
    profile = validate(mixed["profile"])
    assert not mixed["conflicts"]
    assert len(profile["sources"]) == 2
    with pytest.raises(ValueError, match="rights-confirmed"):
        check(profile, ClipControl(), drive)
    profile["sources"][0]["rights_state"] = "confirmed"
    check(profile, ClipControl(), alias)
    with pytest.raises(ValueError, match="rights-confirmed"):
        check(profile, ClipControl(), yt)


@pytest.mark.parametrize("url",[
    "https://drive.google.com/drive/folders/abcdeFGHIjk_lMnop",
    "https://docs.google.com/document/d/abcdeFGHIjk_lMnop/edit",
    "https://drive.google.com/file/d/abcdeFGHIjk_lMnop/view?resourcekey=secret",
])
def test_unsupported_approved_drive_source_does_not_drop_constraint(url):
    from chomp.studio.campaign import validate, check
    from chomp.clipcontrol import ClipControl
    result = extract(f"Approved recording: {url}")
    assert not result["profile"]["sources"]
    assert "source" in result["conflicts"]
    with pytest.raises(ValueError, match="conflicting"):
        check(validate(result["profile"]), ClipControl(), "https://youtu.be/abcdefghijk")


def test_drive_campaign_assets_do_not_become_source():
    result = extract("Use only the approved logo asset: https://drive.google.com/file/d/abcdeFGHIjk_lMnop/view")
    assert not result["profile"]["sources"]


def test_drive_anchor_is_extracted_only_in_recording_context(monkeypatch):
    from contextlib import contextmanager
    class Response:
        def getheader(self, name, default=""):
            return "text/html"
        def read(self, limit):
            return b'<p>Approved recording: <a href="https://drive.google.com/file/d/abcdeFGHIjk_lMnop/view">Video</a></p><p>Logo: <a href="https://drive.google.com/file/d/otherAsset123456/view">asset</a></p>'
    @contextmanager
    def opener(url, timeout):
        yield Response(), url
    monkeypatch.setattr("chomp.studio.campaign_import.open_media", opener)
    result = import_page("https://example.com/campaign")
    assert len(result["profile"]["sources"]) == 1
    assert result["profile"]["sources"][0]["media_id"] == "abcdeFGHIjk_lMnop"


def test_drive_restricted_html_anchor_remains_blocked_without_query(monkeypatch):
    from contextlib import contextmanager
    class Response:
        def getheader(self, name, default=""):
            return "text/html"
        def read(self, limit):
            return b'<p>Approved recording: <a href="https://drive.google.com/file/d/abcdeFGHIjk_lMnop/view?resourcekey=privateToken">Recording</a></p>'
    @contextmanager
    def opener(url, timeout):
        yield Response(), url
    monkeypatch.setattr("chomp.studio.campaign_import.open_media", opener)
    result = import_page("https://example.com/campaign")
    assert "source" in result["conflicts"]
    assert not result["profile"]["sources"]
    assert "privateToken" not in str(result)


def test_exact_social_copy_keeps_literal_punctuation_and_spacing():
    from chomp.studio.campaign import validate
    text = "A surprising moment.  Watch this; then share! #ad"
    brief = "Exact social caption: " + text
    result = extract(brief)
    profile = validate(result["profile"])
    rule = next(r for r in profile["rules"] if r["target"] == "post.required_caption")
    assert rule["value"] == text
    assert rule["verification"] == "human"
    assert rule["stages"] == ["publish"]
    assert rule["state"] == "proposed"
    assert not {"captions","title","cta","hashtags"}.intersection(r["field"] for r in result["settings"])


@pytest.mark.parametrize("brief",[
    "Social caption: A small surprise",
    "Required post caption for TikTok: A small surprise",
    "Exact social caption: A small surprise or Choose another",
    "Exact social caption: If this is a reaction, use this caption",
    "Exact social caption: A small surprise\n#other #ad",
    "Exact social caption: A small surprise\nSecond unlabelled line",
    "Instagram:\nExact social caption: A surprise",
])
def test_ambiguous_social_copy_requires_manual_review(brief):
    result = extract(brief)
    assert not any(r["target"] == "post.required_caption" for r in result["profile"]["rules"])
    assert any("social caption" in note.lower() for note in result["review"])


def test_different_exact_social_copy_is_a_blocking_conflict():
    result = extract("Exact social caption: First line\nRequired post caption: Second line")
    assert "post_caption" in result["conflicts"]
    assert not any(r["target"] == "post.required_caption" for r in result["profile"]["rules"])


def test_draft_bundle_prefers_exact_post_copy(tmp_path):
    import json
    from zipfile import ZipFile
    from chomp.studio.campaign import bundle, validate

    path = tmp_path / "fixture.mp4"
    path.write_bytes(b"synthetic packaging fixture, not a playable video")
    rows = [dict(index=1,start_ms=0,end_ms=1000,onscreen_title="Rendered title",closing_cta="CTA",warnings=[])]
    for brief, expected in [
        ("Required post caption: A surprising moment.  Watch this; then share! #ad", "A surprising moment.  Watch this; then share! #ad"),
        ("Include #ad", None),
    ]:
        profile = validate(extract(brief)["profile"])
        archive_path = tmp_path / "draft.zip"
        with ZipFile(archive_path,"w") as archive:
            bundle(archive, {"campaign":profile}, rows, [(1,path)])
        with ZipFile(archive_path) as archive:
            post = json.loads(archive.read("draft-001/post.json"))
            report = json.loads(archive.read("draft-001/compliance_report.json"))
        assert post["status"] == "human_review_required"
        assert report["submittable"] is False
        if expected:
            assert post["required_caption"] == post["suggested_caption"] == expected
        else:
            assert "required_caption" not in post
            assert post["suggested_caption"] == "Rendered title CTA #ad"
