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
