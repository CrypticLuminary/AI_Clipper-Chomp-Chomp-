from contextlib import nullcontext
from io import StringIO
from pathlib import Path

import pytest

from chomp.artifacts import write_json
from chomp.streambridge import live as stream
from chomp.streambridge.source import resolve
from chomp.studio import worker

YT = "https://www.youtube.com/watch?v=M7lc1UVf-VE"
RIGHTS = "synthetic fixture"


@pytest.mark.parametrize("diagnostic_limit", [1, 24])
def test_framing_diagnostic_uses_separate_budget(tmp_path, monkeypatch, diagnostic_limit):
    monkeypatch.setattr(stream, "MAX_FRAMING_DIAGNOSTICS", diagnostic_limit)
    buffer = stream.RollingBuffer(tmp_path, resolve(YT),
                                  stream.LiveOptions(max_clips=1, context_seconds=30, render=True), RIGHTS)
    attempted, assembled = [], []

    def assemble(_self, _rows, _work, joined):
        assembled.append(joined)
        joined.write_bytes(b"stub")

    def analysis(_path, out, **_kwargs):
        start = 10_000 if len(buffer.rows) == 2 else 0
        ledger = out / "job" / "candidates.json"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        write_json(ledger, {"candidates": [{"decision": "selected",
                                           "candidate": {"start_ms": start, "end_ms": start + 8000}}]})
        return {"candidate_ledger": str(ledger)}

    def render(_joined, _output, *, start_s, **_kwargs):
        attempted.append(start_s)
        return {"review_page": "review.html", "preview": "preview.mp4", "review_manifest": "manual_review.json",
                "visual_disposition": "NEEDS_FRAMING" if start_s == 0 else "NEEDS_REVIEW"}

    monkeypatch.setattr(stream, "process", analysis)
    monkeypatch.setattr(stream, "probe", lambda _: {"duration_ms": 20_000})
    monkeypatch.setattr(stream.RollingBuffer, "_window", assemble)
    monkeypatch.setattr(stream, "render_manual_preview", render)
    buffer.rows.append({"start_ms": 0, "end_ms": 10_000, "epoch": 0, "sequence": 0, "sha256": "one"})
    buffer.analyze(ended=True)
    assert not buffer.ready
    (diagnostic,) = buffer.framing_diagnostics
    assert diagnostic["status"] == "framing_diagnostic"
    assert diagnostic["visual_disposition"] == "NEEDS_FRAMING"
    assert diagnostic["review_manifest"] == "manual_review.json"
    assert (diagnostic["start_ms"], diagnostic["end_ms"], diagnostic["epoch"]) == (0, 8000, 0)

    buffer.analyze(ended=True)
    assert attempted == [0]
    assert len(buffer.framing_diagnostics) == 1

    buffer.rows.append({"start_ms": 10_000, "end_ms": 20_000, "epoch": 0, "sequence": 1, "sha256": "two"})
    buffer.analyze(ended=True)
    ledger = Path(diagnostic["candidate_ledger"])
    assert ledger.is_file()
    assert not (ledger.parents[2] / "context.mp4").exists()
    if diagnostic_limit == 1:
        assert attempted == [0] and not buffer.ready
        assert len(assembled) == 1
    else:
        assert attempted == [0, 10]
        assert len(assembled) == 3
        (ready,) = buffer.ready
        assert (ready["start_ms"], ready["end_ms"], ready["visual_disposition"]) == (10_000, 18_000, "NEEDS_REVIEW")
        assert ready["candidate_id"] != diagnostic["candidate_id"]
        ready_ledger = Path(ready["candidate_ledger"])
        assert (ready_ledger.parents[2] / "context.mp4").is_file()


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("qualified", [False, True])
def test_studio_live_target_counts_only_qualifying_drafts(tmp_path, monkeypatch, legacy, qualified):
    store = worker.Store(tmp_path)
    job_id = "a" * 32
    job = store.folder(job_id)
    job.mkdir(parents=True)
    write_json(job / "request.json", {"kind": "live", "source": YT, "rights_ref": RIGHTS,
                                     "transcribe": False, "requirements": {"mode": "TARGET", "clips": 1}})
    preview = store.root / "preview.mp4"
    preview.write_bytes(b"stub")
    write_json(preview.with_name("manual_review.json"), {"preview": str(preview),
                                                         "visual_disposition": "NEEDS_FRAMING"})
    item = {"start_ms": 1000, "end_ms": 9000, "window_start_ms": 1000, "preview": str(preview),
            "candidate_id": "diag1", "epoch": 2}
    if not legacy:
        item["visual_disposition"] = "NEEDS_FRAMING"
    ready = [item] if legacy else []
    if qualified:
        valid_preview = store.root / "valid" / "preview.mp4"
        valid_preview.parent.mkdir()
        valid_preview.write_bytes(b"stub")
        write_json(valid_preview.with_name("manual_review.json"), {"preview": str(valid_preview),
                                                                   "visual_disposition": "NEEDS_REVIEW"})
        ready.append({**item, "candidate_id": "ready1", "preview": str(valid_preview),
                      "start_ms": 12_000, "end_ms": 20_000, "visual_disposition": "NEEDS_REVIEW"})
    running = {"status": "running", "ready": ready,
               "framing_diagnostics": [] if legacy else [item], "clock_ms": 22_000}
    capture_counts = []

    def fake_live(*_args, progress, **_kwargs):
        progress(running)
        capture_counts.append(store.status(job_id)["progress"]["produced"])
        return {**running, "status": "ended"}

    monkeypatch.setattr(worker, "editor", lambda cfg, *_: nullcontext(cfg))
    monkeypatch.setattr(worker.sys, "stdin", StringIO("{}"))
    monkeypatch.setattr(worker, "run_live", fake_live)
    assert worker.main(tmp_path, job_id) == 0
    state = store.status(job_id)
    manifest = worker.read(job / "live-review.json")
    assert state["status"] == ("completed" if qualified else "partial")
    assert state["produced"] == int(qualified) and state["count_result"]["shortfall"] == int(not qualified)
    assert state["count_result"]["framing_diagnostics"] == 1
    assert manifest["candidate_count"] == 1 + int(qualified)
    assert [clip["candidate_id"] for clip in manifest["clips"]] == (["ready1"] if qualified else [])
    (diagnostic,) = manifest["framing_diagnostics"]
    assert (diagnostic["candidate_id"], diagnostic["epoch"]) == ("diag1", 2)
    assert (diagnostic["visual_disposition"], diagnostic["preview"]) == ("NEEDS_FRAMING", str(preview))
    assert not diagnostic["source_window_retained"]
    if not legacy:
        assert capture_counts == [int(qualified)]
