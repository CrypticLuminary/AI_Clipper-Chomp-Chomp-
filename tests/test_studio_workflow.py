"""Regression coverage for opening a recording in place and reviewing a batch."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Thread
from urllib.error import HTTPError
from zipfile import ZipFile
from io import BytesIO
from urllib.request import Request, urlopen

import pytest

from chomp.media import exec_checked
from chomp.studio import local_recording
from chomp.studio.jobs import Manager
from chomp.studio.server import StudioServer
from chomp.studio.worker import prepare_media


def test_caption_corrections_are_verified_text_only(tmp_path):
    from hashlib import sha256
    from chomp.studio.jobs import corrected_srt
    srt = tmp_path / "original.srt"
    original = "1\n00:00:00,100 --> 00:00:01,900\nFirst\n\n2\n00:00:02,000 --> 00:00:02,900\nLast\n"
    srt.write_bytes(original.replace("\n", "\r\n").encode())
    clip = {"captions_srt":str(srt), "artifact_sha256":{"captions_srt":sha256(srt.read_bytes()).hexdigest()}}
    assert corrected_srt(tmp_path, clip, {"2":"Corrected!"}) == original.replace("Last", "Corrected!")
    for edits in ({"1":""}, {"0":"Bad"}, {"3":"Bad"}, {"1":"{\\pos(1,2)}"}, {"1":"New\n\n2"},
                  {"1":"<i>Bad</i>"}, {"1":"too much text " * 5 + "!"}):
        with pytest.raises(ValueError):
            corrected_srt(tmp_path, clip, edits)
    srt.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        corrected_srt(tmp_path, clip, {"1":"New"})


def test_only_selected_unchanged_videos_are_available(tmp_path,monkeypatch):
    manager=Manager(tmp_path/"jobs")
    path=tmp_path/"episode.mp4"
    path.write_bytes(b"abc")
    chooser=local_recording.LocalRecordings()
    monkeypatch.setattr(local_recording,"choose",lambda:None)
    assert chooser.pick() is None
    monkeypatch.setattr(local_recording,"choose",lambda:str(path))
    receipt=chooser.pick()
    assert set(receipt)=={"name","bytes","key"}
    selected=chooser.lookup(receipt["key"])
    with pytest.raises(ValueError):
        local_recording.LocalRecordings().lookup(receipt["key"])
    spec={"confirmed":True,"rights_ref":"test"}
    for extra in ({"local_file":"untrusted"},{"local_spool":"x"},{"local_transcript":"x"},
                  {"media_url":"https://example.org/file"},{"kind":"live"},{"original_identity":[]},
                  {"asr_model":"other"}):
        with pytest.raises(ValueError):
            manager._prepare({**spec,**extra},selection=selected)
    cfg,_=manager._prepare(spec,selection=selected)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError,match="changed"):
        chooser.lookup(receipt["key"])
    with pytest.raises(ValueError,match="changed"):
        prepare_media(manager.store,"",cfg,{},lambda *args:None)


@pytest.mark.skipif(os.name!="nt" or not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="Windows Studio and FFmpeg required")
def test_open_original_through_studio_http(tmp_path, monkeypatch):
    video=tmp_path/"Private folder"/"My episode.mp4"
    video.parent.mkdir()
    exec_checked(["ffmpeg","-v","error","-f","lavfi","-i","color=s=160x90:r=12:d=14",
                  "-f","lavfi","-i","sine=duration=14","-shortest","-c:v","libx264","-c:a","aac",str(video)])
    original=video.read_bytes()
    monkeypatch.setattr(local_recording,"choose",lambda:str(video))
    with StudioServer(0,tmp_path/"studio") as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        root=f"http://127.0.0.1:{server.server_port}"
        def read(url,body=None,token=""):
            req=Request(root+url,data=None if body is None else json.dumps(body).encode(),
                        headers={"X-Chomp-Local":token,"Content-Type":"application/json"})
            with urlopen(req,timeout=20) as reply:
                return json.load(reply)
        try:
            token=read("/api/session")["token"]
            with pytest.raises(HTTPError) as exc:
                read("/api/choose-recording",{})
            assert exc.value.code==403
            with pytest.raises(HTTPError):
                read("/api/choose-recording",{"path":"x"},token)
            picked=read("/api/choose-recording",{},token)["recording"]
            assert picked["name"]==video.name
            transcript={"segments":[{"start_ms":1000,"end_ms":10000,
                "text":"I finally realized why the library keeps blue envelopes in different books. What matters is the note that connects the reader with the author."}]}
            req=Request(root+"/api/uploads",data=json.dumps(transcript).encode(),
                headers={"X-Chomp-Local":token,"X-Filename":"words.json","Content-Type":"application/octet-stream"})
            with urlopen(req,timeout=20) as response:
                upload=json.load(response)["id"]
            spec={"confirmed":True,"rights_ref":"synthetic","original_key":picked["key"],
                  "transcript_upload":upload,
                  "requirements":{"mode":"TARGET","clips":1,"min_ms":6000,"max_ms":12000,
                                  "layout":"fit","aspect":"1:1","captions":True}}
            job=read("/api/jobs",spec,token)
            result=server.manager.wait(job["id"])
            assert result["status"]=="completed",result.get("count_result")
            assert video.read_bytes()==original
            assert not list((tmp_path/"studio"/"uploads").rglob("*.mp4"))
            history=read("/api/jobs")
            assert "Private folder" not in json.dumps(history)
            assert history["jobs"][0]["label"]==video.name and history["jobs"][0]["produced"]==1
            base="/api/jobs/"+job["id"]+"/clips"
            with pytest.raises(HTTPError):
                read(base+"/1/feedback",{"decision":"approve","revision":"stale"},token)
            read(base+"/1/feedback",{"decision":"uncertain","note":"Check opening","revision":None},token)
            row=read(base)["clips"][0]
            assert row["feedback"]["note"]=="Check opening"
            assert row["feedback"]["decision"]=="uncertain"
            download="/api/jobs/"+job["id"]+"/approved-zip"
            with pytest.raises(HTTPError):
                read(download)
            read(base+"/1/feedback",{"decision":"approve","revision":None},token)
            with urlopen(root+download,timeout=20) as response:
                with ZipFile(BytesIO(response.read())) as archive:
                    assert archive.namelist()==["chomp-clip-01.mp4"]
                    assert archive.testzip() is None
            read(base+"/1/feedback",{"decision":"reject","revision":None},token)
            with pytest.raises(HTTPError):
                read(download)
            edits = dict(start_ms=row["start_ms"],end_ms=row["end_ms"],revision=None,
                         caption_edits={"1":"A corrected line."})
            revise = base+"/1/revise"
            with pytest.raises(HTTPError):
                read(revise, {**edits, "start_ms":row["start_ms"]+1}, token)
            revision = read(revise, edits, token)
            done = server.manager.wait(revision["id"])
            assert done["status"] == "completed", done.get("error")
            updated = read(base)["clips"][0]
            assert updated["caption_lines"][0]["text"] == "A corrected line."
            def clocks(item):
                return [(c["at_ms"], c["until_ms"]) for c in item["caption_lines"]]
            assert clocks(updated) == clocks(row)
            with pytest.raises(HTTPError):
                read(revise, edits, token)
            def change(current, **changes):
                request = dict(start_ms=current["start_ms"], end_ms=current["end_ms"],
                               revision=current["revision"])
                response = read(revise, {**request, **changes}, token)
                result = server.manager.wait(response["id"])
                assert result["status"] == "completed", result.get("error")
                return read(base)["clips"][0]
            styled = change(updated, caption_position="upper")
            assert styled["caption_lines"] == updated["caption_lines"]
            hidden = change(styled, captions=False)
            assert hidden["has_caption_edits"] and not hidden["captions"]
            assert not hidden.get("caption_lines")
            with pytest.raises(HTTPError) as exc:
                change(hidden, start_ms=hidden["start_ms"]+1)
            assert b"Reset corrected captions" in exc.value.read()
            restored = change(hidden, captions=True)
            assert restored["caption_lines"] == updated["caption_lines"]
            assert restored["has_caption_edits"]
            reset = change(restored, reset_caption_edits=True)
            assert not reset["has_caption_edits"]
            assert reset["caption_lines"] == row["caption_lines"]
        finally:
            server.shutdown()
            thread.join()
            server.manager.shutdown()


@pytest.mark.skipif(not shutil.which("node"),reason="Node required for UI component test")
def test_review_controls_and_campaign(tmp_path):
    from chomp.studio.campaign_import import extract_documents
    brief=extract_documents([("review.txt",b"Episode Clips (priority format)\nFast-moving, subtitled, social-first.\n")])
    job=dict(id="a"*32,label="Episode.mp4",status="completed",stage="completed",kind="recording",
             events=[],created_at="2026-01-01T00:00:00+00:00",
             stage_started_at="2026-01-01T00:02:30+00:00",produced=5)
    timeline=[dict(text="test",at_ms=300,until_ms=450,flagged=True)]
    rows=[dict(index=i,has_video=True,captions=True,caption_lines=timeline,start_ms=i*12000,end_ms=i*12000+11000,
               video_review=dict(checks={"captions":"on" if i==5 else "check timing",
                 "creator":"matched" if i==1 else "verify name"},notes=[],
                 timing=dict(flagged=1,count=1,at_ms=300))) for i in range(1,6)]
    alternatives=extract_documents([("sources.txt",b"Approved recordings:\nhttps://www.youtube.com/watch?v=abcdefghijk\nhttps://www.youtube.com/watch?v=zyxwvutsrqp\n")])
    assert len(alternatives["profile"]["sources"])==2
    payload=dict(job=job,history=[job],recording={"name":job["label"],"key":"selected","bytes":18_000_000_000},
                 results={"clips":rows},brief=brief,alternatives=alternatives)
    p=subprocess.run(["node","tests/studio_workflow.cjs"],input=json.dumps(payload).encode(),
                     cwd=Path(__file__).parents[1],timeout=20,capture_output=True)
    assert p.returncode==0,p.stderr.decode(errors="replace")
    assert json.loads(p.stdout)["submitted"]["requirements"]["captions"]
