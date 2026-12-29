from __future__ import annotations

from pathlib import Path

import pytest

from chomp.batch import Cut, plan, reserves, schedule, split_pauses
from chomp.batch_director import parse
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.evolution import EvolutionConfig
from chomp.models import TimedWord, TranscriptSegment
from chomp.streambridge.acquire import acquire
from chomp.streambridge.source import BridgeError
from chomp.studio.server import _PATTERN
from chomp.yolox import disruptions


@pytest.mark.parametrize("count", [1, 5, 10, 20, 100, 200, 500])
def test_exact_pack_even_without_evidence(count):
    req = ClipControl(clips=count, mode="EXACT")
    pool = list(reserves(515, 515+count*6000, 6000, 22000, req))
    selected = sorted(schedule(pool, count), key=lambda c: c.start)
    assert len(selected) == count
    assert selected[0].start == 515
    assert all(c.end == d.start for c, d in zip(selected, selected[1:]))


def test_schedule_avoids_greedy_trap_and_never_duplicates_interval():
    options = [Cut(a,b,a,score,"test","") for a,b,score in [(0,10,4),(10,20,5),(5,15,20)]]
    assert {c.start for c in schedule(options, 2)} == {0,10}
    assert len(schedule(options, 5)) == 2
    assert len(schedule(options*2, 5, True)) == 3
    assert len(schedule(options, 0)) == 0
    assert _PATTERN.fullmatch("/api/jobs/" + "a"*32 + "/clips/500/play")
    assert not _PATTERN.fullmatch("/api/jobs/" + "a"*32 + "/clips/501/play")


def test_words_split_across_silence():
    line = TranscriptSegment(0, 15500, "Wait. Done.", words=(
        TimedWord(0, 500, "Wait."), TimedWord(15000, 15500, "Done.")))
    assert [(s.start_ms,s.end_ms) for s in split_pauses([line])] == [(0,500),(15000,15500)]


def test_yolox_stability_requires_reappearance():
    subject = [[0,.91,.2,.2,.3,.5]]
    frames = [(i*500, subject if i!=7 else []) for i in range(12)]
    assert list(disruptions(frames)) == [(3500,0,7)]
    assert not list(disruptions([(t, boxes if t<3500 else []) for t, boxes in frames]))


def test_cited_director_bounds():
    row = dict(setup="T1", turn="F0", payoff="T2", end="T2", quality=5, reason="A response")
    refs = {"T1":[1000,3500],"F0":[4000,4001],"T2":[4200,5400]}
    args = (refs, (0,8000), (0,9000), ClipControl())
    cut = parse(row, *args)
    assert cut.start <= 1000 and cut.end >= 5400 and cut.end-cut.start==6000
    for changes in ({"turn":"F7"}, {"turn":"T2","payoff":"F0"}, {"quality":True}, {"end":None}):
        with pytest.raises(ValueError):
            parse({**row,**changes}, *args)


def test_director_and_exclusions(monkeypatch, tmp_path):
    from chomp import batch_vision
    monkeypatch.setattr(batch_vision, "scan", lambda *a: {"frames": [],"sampling":"test","detector":None})

    class Provider:
        fingerprint = {"name":"fake"}
        def complete_structured_frames(self, prompt, schema, images, timeout):
            assert "T0" in prompt and "T1" in prompt and not images
            return Response("response_received",decision={"stories":[
                dict(setup="T0", turn="T1", payoff="T1", end="T1", quality=5, reason="Answer"),
                dict(setup="F10", turn="T1", payoff="T1", end="T1", quality=4, reason="Bad citation")]})

    args = dict(source=Path("not-used"),source_id="synthetic",duration=20000,cache=tmp_path,
                transcript=[TranscriptSegment(1000,4500,"Question?"),TranscriptSegment(4700,7200,"Answer"),
                            TranscriptSegment(8000,14000,"excluded")], observations=[],
                requirements=ClipControl(mode="EXACT", clips=3, excluded_topics=("excluded",)),
                config=EvolutionConfig(), provider=Provider(), tick=lambda *a,**k: None)
    _, selected, report = plan(**args)
    assert len(selected) == 2
    assert selected[0].ranking_method == "batch_director"
    assert all(c.end_ms<=8000 or c.start_ms>=14000 for c in selected)
    assert "invalid_story" in report["reasoning"]["errors"]


def test_completed_youtube_transfer_and_cache(monkeypatch, tmp_path):
    from chomp.streambridge import youtube
    from importlib import import_module
    module = import_module("chomp.streambridge.acquire")
    monkeypatch.setattr(module, "inspect", lambda s, **kwargs: (s,None))
    monkeypatch.setattr(module, "verify_local", lambda path, remote: {"duration_ms":30000})
    monkeypatch.setattr(youtube.importlib.util, "find_spec", lambda name: True)
    commands = []
    class Process:
        returncode = 0
        def __init__(self, args, cwd, **kwargs):
            commands.append(args)
            Path(cwd, "recording.mkv").write_bytes(b"video")
            Path(cwd, "done.txt").write_text("recording.mkv")
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def poll(self): return 0
    monkeypatch.setattr(youtube.subprocess, "Popen", Process)
    url = "https://youtu.be/M7lc1UVf-VE?list=ignored"
    args = dict(rights_ref="fixture",confirmed=True,youtube_download=True)
    first = acquire(url,tmp_path,**args)
    assert first.path.read_bytes()==b"video"
    assert acquire(url,tmp_path,**args).cache_hit
    assert len(commands)==1 and commands[0][-1]=="https://www.youtube.com/watch?v=M7lc1UVf-VE"
    assert "--no-playlist" in commands[0] and "--ignore-config" in commands[0]
    with pytest.raises(BridgeError,match="authorization"):
        acquire(url,tmp_path,**{**args,"confirmed":False})
    with pytest.raises(BridgeError,match="one acquisition"):
        acquire(url,tmp_path,media_file=first.path,**args)
    with pytest.raises(BridgeError,match="digest"):
        acquire(url,tmp_path,expected_sha256="0"*64,**args)


def test_download_rejects_abandoned_and_invalid_results(monkeypatch,tmp_path):
    from chomp.streambridge import youtube
    from chomp.streambridge.acquire import Limits
    from chomp.streambridge.source import resolve
    source = resolve("https://youtu.be/M7lc1UVf-VE")
    monkeypatch.setattr(youtube,"command",lambda url,limits: ["fake"])
    class Process:
        returncode=0
        def __init__(self,*args,cwd,**kwargs):
            Path(cwd, "done.txt").write_text("../recording.mp4")
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def poll(self): return 0
    monkeypatch.setattr(youtube.subprocess,"Popen",Process)
    with pytest.raises(BridgeError,match="Missing"):
        youtube.download(source,tmp_path/"dest",Limits(),None,lambda *a:None,lambda:None)
    assert not (tmp_path/"dest").exists()


def test_youtube_quality_selection_and_cache_isolation(monkeypatch, tmp_path):
    from chomp.streambridge import youtube
    from chomp.streambridge.acquire import Limits
    from importlib import import_module

    monkeypatch.setattr(youtube.importlib.util, "find_spec", lambda _: True)
    for quality in ("360", "720", "1080", "1440", "2160"):
        cmd = youtube.command("https://youtu.be/M7lc1UVf-VE", Limits(), quality)
        assert cmd[cmd.index("-f") + 1] == f"bv[height<={quality}]+ba/b[height<={quality}]"
    assert youtube.command("https://youtu.be/M7lc1UVf-VE", Limits(), "best")[
        youtube.command("https://youtu.be/M7lc1UVf-VE", Limits(), "best").index("-f") + 1] == "bv*+ba/b"
    with pytest.raises(BridgeError):
        youtube.command("https://youtu.be/M7lc1UVf-VE", Limits(), "1080/evil")

    module = import_module("chomp.streambridge.acquire")
    monkeypatch.setattr(module, "inspect", lambda source, **kwargs: (source, None))
    monkeypatch.setattr(module, "verify_local", lambda path, remote: {"duration_ms": 30000})
    calls = []
    def fake_download(source, dest, limits, expected, progress, cancel, quality):
        from hashlib import sha256
        calls.append(quality)
        data = quality.encode()
        dest.write_bytes(data)
        return sha256(data).hexdigest()
    monkeypatch.setattr(youtube, "download", fake_download)
    common = {"rights_ref": "fixture", "confirmed": True, "youtube_download": True}
    for quality in ("720", "1080", "720"):
        acquire("https://youtu.be/M7lc1UVf-VE", tmp_path, youtube_quality=quality, **common)
    assert calls == ["720", "1080"]


def test_exact_cli_renders_and_reuses_verified_media(tmp_path, capsys):
    import json
    import shutil
    import subprocess

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg unavailable")
    from chomp.cli import main

    video = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=160x90:rate=24:duration=6", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=6", "-c:v", "libx264", "-c:a", "aac", str(video)], check=True)
    argv = ["--input", str(video), "--output", str(tmp_path/"runs"), "--rights-ref", "synthetic",
            "--acknowledge-permission", "--clips", "3", "--layout", "fit", "--evolution-min-ms", "2000",
            "--evolution-max-ms", "2000"]
    assert main(argv) == 0
    info = json.loads(capsys.readouterr().out)
    manifest = json.loads(Path(info["review_queue"]).read_text(encoding="utf8"))
    assert info["count_result"]["produced"] == 3
    assert sorted((c["candidate"]["start_ms"], c["candidate"]["end_ms"]) for c in manifest["clips"]) == [
        (0,2000),(2000,4000),(4000,6000)]
    assert all(Path(c["preview"]).stat().st_size and c["audio_mean_dbfs"] > -50 for c in manifest["clips"])
    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out)["reused_job"]
    Path(manifest["clips"][0]["preview"]).write_bytes(b"corrupt")
    assert main(argv) == 1
    assert "artifacts changed" in json.loads(capsys.readouterr().out)["error"]


def test_story_packet_samples_the_interruption_between_overview_frames(monkeypatch):
    from chomp import batch_director
    times = []
    box = [[0, .9, .4, .3, .2, .4]]
    vision = {"detector": "YOLOX-S", "frames": [
        [i*500, 0, 0, [] if i == 16 else box] for i in range(180)]}

    def sheet(path, stamps, end):
        times.extend(stamps)
        return {}, []

    class Offline:
        fingerprint = {"provider": "test"}

    monkeypatch.setattr(batch_director, "sheet", sheet)
    batch_director.direct(Offline(), None, (0,90000), [], vision, ClipControl(mode="EXACT"),
                          [], lambda *a,**k: None, lambda c: False)
    assert {7750, 8000, 8250} <= set(times)
    assert len(set(times)) <= 120
