"""Regression tests for campaign quotes and byte-identical Studio delivery."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pytest

from chomp.artifacts import write_json
from chomp.cast import campaign_title
from chomp.models import TimedWord, TranscriptSegment
from chomp.studio.server import StudioHandler, StudioServer
from chomp.studio.cli import command


def test_title_is_a_whole_grounded_sentence():
    segment = TranscriptSegment(0, 3200, "I never said it was over. What happened next?")
    assert campaign_title([segment], 0, 3200, None, "It was over") in {
        "I never said it was over.", "What happened next?"}
    for text in ("I think the one who really", "That was totally...", "You know what I mean?",
                 "Look, look, look!", "A motherfucking great vibe."):
        assert campaign_title([TranscriptSegment(0, 3000, text)], 0, 3200, None, text) is None


def test_title_does_not_amplify_uncertain_words_in_otherwise_clean_audio():
    words = tuple(TimedWord(i*300, (i+1)*300, t, .12 if i==2 else .98)
                  for i,t in enumerate("Did you win? We had another chance!".split()))
    segment = TranscriptSegment(0, 2100, "Did you win? We had another chance!", words=words)
    segment.validate(2100)
    assert campaign_title([segment], 0, 2100, None, "Did you win?") == "We had another chance!"


@pytest.fixture
def studio(tmp_path):
    with StudioServer(0, tmp_path) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            store = server.manager.store
            job = "a" * 32
            store.folder(job).mkdir(parents=True)
            video = tmp_path / "preview.mp4"
            video.write_bytes(b"original")
            manifest = tmp_path / "manifest.json"
            write_json(manifest, {"clips": [{"preview": str(video), "start_ms": 0, "end_ms": 8000,
                      "artifact_sha256": {"preview": sha256(video.read_bytes()).hexdigest()}}]})
            store.update(job, status="completed", stage="completed", manifest=str(manifest))
            yield store, job, video, f"http://127.0.0.1:{server.server_port}/api/jobs/{job}"
        finally:
            server.shutdown()
            thread.join()
            server.manager.shutdown()


def test_corrupt_cached_zip_of_same_length_is_rebuilt(studio):
    store, job, video, _ = studio
    path = StudioHandler.zip(job, store)
    contents = path.read_bytes()
    path.write_bytes(contents.replace(b"original", b"modified"))
    with ZipFile(StudioHandler.zip(job, store)) as archive:
        assert archive.testzip() is None
        assert archive.read("chomp-clip-01.mp4") == video.read_bytes()


def test_changed_preview_cannot_be_approved_or_downloaded(studio, tmp_path):
    store, job, video, base = studio
    with urlopen(base + "/clips/1/download", timeout=5) as response:
        assert response.read() == b"original"
    video.write_bytes(b"modified")
    with pytest.raises(ValueError, match="changed"):
        store.feedback(job, 1, "approve")
    for endpoint in ("/clips/1/download", "/zip"):
        with pytest.raises(HTTPError) as exc:
            urlopen(base + endpoint, timeout=5)
        assert exc.value.code == 400
    target = tmp_path / "saved.mp4"
    assert command("job", ["--store", str(tmp_path), "download", job, "1", "--out", str(target)]) == 1
    assert not target.exists()


def mark_framing_diagnostic(store, job):
    manifest = Path(store.status(job)["manifest"])
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["clips"][0]["visual_disposition"] = "NEEDS_FRAMING"
    write_json(manifest, payload)


def feedback_request(base, decision):
    with urlopen(base.rsplit("/jobs/", 1)[0] + "/session", timeout=5) as response:
        token = json.load(response)["token"]
    return Request(base + "/clips/1/feedback", json.dumps({"decision": decision}).encode(),
                   headers={"X-Chomp-Local": token, "Content-Type": "application/json"})


def test_framing_diagnostic_cannot_be_approved_via_studio(studio):
    store, job, _, base = studio
    mark_framing_diagnostic(store, job)
    with pytest.raises(HTTPError) as exc:
        urlopen(feedback_request(base, "approve"), timeout=5)
    assert exc.value.code == 400
    assert "Reframe" in json.load(exc.value)["error"]["message"]
    assert not (store.folder(job) / "feedback-1.json").exists()
    for decision in ("uncertain", "reject"):
        with urlopen(feedback_request(base, decision), timeout=5) as response:
            assert response.status == 201
            assert json.load(response)["decision"] == decision


def test_legacy_diagnostic_approval_is_not_exported_via_studio(studio):
    store, job, video, base = studio
    # Older clips without a disposition remain approvable.
    with urlopen(feedback_request(base, "approve"), timeout=5) as response:
        assert response.status == 201
    with urlopen(base + "/approved-zip", timeout=5) as response:
        with ZipFile(BytesIO(response.read())) as archive:
            assert archive.read("chomp-clip-01.mp4") == video.read_bytes()

    # Simulate a diagnostic with an approval recorded by a previous Studio.
    mark_framing_diagnostic(store, job)
    with urlopen(base + "/clips", timeout=5) as response:
        assert json.load(response)["clips"][0]["feedback"] is None
    with pytest.raises(HTTPError) as exc:
        urlopen(base + "/approved-zip", timeout=5)
    assert exc.value.code == 400
    with urlopen(base + "/zip", timeout=5) as response:
        with ZipFile(BytesIO(response.read())) as archive:
            assert archive.read("chomp-clip-01.mp4") == video.read_bytes()
