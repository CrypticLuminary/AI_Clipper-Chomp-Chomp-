"""Static review is provisional, escaped and source-clock bounded."""
from chomp.clipwork import review_page
from chomp.models import TranscriptSegment, TimedWord


def fixture():
    return {
        "candidate":{"start_ms":2000,"end_ms":5000,"ranking_method":"batch_story",
                     "rationale":"<script>unverified_claim()</script>",
                     "transcript_excerpt":"DO_NOT_TREAT_STORED_EXCERPT_AS_TIMED"},
        "boundary":{"method":"story","start_ms":2000,"end_ms":5000,
                    "citations":[["T20",2000,3000],["T20",2000,3000],["F999",1900,1901],["T998",4800,4700]]},
        "title":"Grounded quote remains",
        "preview":"clip.mp4","captions_srt":"clip.srt","edit_spec":"clip.edit.json",
        "warnings":[]}


def test_static_review_separates_unverified_reason_refs_and_incut_asr(tmp_path):
    clip=fixture()
    transcript=[
        TranscriptSegment(100,1999,"outside earlier"),
        TranscriptSegment(1900,2200,"straddled untimed before"),
        TranscriptSegment(2200,3000,"Exact & <quoted> dialogue"),
        TranscriptSegment(4300,5500,"insideWord outsideWord",words=(
            TimedWord(4300,4500,"insideWord"),TimedWord(5000,5500,"outsideWord"))),
        TranscriptSegment(5200,5500,"outside later")]
    path=tmp_path/"review.html"
    review_page(path,[clip],"Review & test",transcript=transcript)
    page=path.read_text(encoding="utf-8")
    assert "<summary>Unverified model notes</summary>" in page
    assert "&lt;script&gt;unverified_claim()&lt;/script&gt;" in page
    assert "<script>unverified_claim()" not in page
    assert "<h2>Grounded quote remains</h2>" in page
    assert 'href="clip.srt"' in page
    assert "<summary>Model-selected boundary references</summary>" in page
    assert "Setup: T20 (speech), 2.000-3.000 s" in page
    assert "Turning point: T20 (speech), 2.000-3.000 s" in page
    assert "F999" not in page and "T998" not in page
    assert "proposed roles are not independently verified" in page
    assert "<summary>Dialogue evidence (ASR, approximate)</summary>" in page
    assert "2.200-3.000 s: Exact &amp; &lt;quoted&gt; dialogue" in page
    assert "4.300-4.500 s: insideWord" in page
    assert all(x not in page for x in ("outside earlier","straddled untimed before","outsideWord","outside later",
                                       "DO_NOT_TREAT_STORED_EXCERPT_AS_TIMED"))
    assert "<h2>unverified_claim" not in page


def test_stale_or_malformed_references_do_not_display_as_evidence(tmp_path):
    clip=fixture()
    clip["boundary"]["start_ms"]=1999
    path=tmp_path/"review.html"
    review_page(path,[clip],"Review")
    page=path.read_text(encoding="utf-8")
    assert "Unverified model notes" in page
    assert "Model-selected boundary references" not in page
    assert "Dialogue evidence" not in page
    clip["boundary"]["start_ms"]=2000
    clip["boundary"]["citations"]=[["<img>",2000,2200],["T1",True,3000],
                                  ["T2",2200.0,3000],["F3",5000,5001]]
    review_page(path,[clip],"Review")
    page=path.read_text(encoding="utf-8")
    assert "Model-selected boundary references" not in page
    assert "<img>" not in page


def test_manual_and_legacy_review_are_compatible(tmp_path):
    path=tmp_path/"review.html"
    review_page(path,[dict(start_ms=2000,end_ms=5000,edit_spec="manual.edit.json",warnings=[])],"Manual")
    page=path.read_text(encoding="utf-8")
    assert "<h2>Clip 1</h2>" in page
    assert "Unverified model notes" not in page
    clip=fixture()
    clip["candidate"]["ranking_method"]="heuristic_provisional"
    review_page(path,[clip],"Legacy")
    assert "Unverified selection notes" in path.read_text(encoding="utf-8")
