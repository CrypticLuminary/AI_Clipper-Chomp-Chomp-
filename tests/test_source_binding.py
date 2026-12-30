"""Windows local source identity protection (no protected-media fixtures)."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import time

import pytest
from chomp import artifacts
from chomp.clipcontrol import ClipControl
from chomp.media import exec_checked
from chomp.pipeline import process


@pytest.mark.skipif(os.name!="nt",reason="Windows mandatory file sharing required")
def test_scope_protects_bytes_and_path_without_copy(tmp_path,monkeypatch):
    folder=tmp_path/"source"
    folder.mkdir()
    source=folder/"source.dat"
    source.write_bytes(b"original")
    alternate=tmp_path/"alternate.dat"
    alternate.write_bytes(b"alternate")
    replacement=tmp_path/"replacement.dat"
    replacement.write_bytes(b"replacement")
    time.sleep(.05)
    original=artifacts.file_digest
    reads=[]
    def counted(handle,*args):
        reads.append(os.fstat(handle.fileno()).st_ino)
        return original(handle,*args)
    monkeypatch.setattr(artifacts,"file_digest",counted)
    with pytest.raises(RuntimeError,match="stop"):
        with artifacts.source_identity_scope(source) as active:
            assert active
            for operation in (lambda:source.write_bytes(b"changed"),lambda:replacement.replace(source),
                              lambda:source.rename(folder/"renamed"),lambda:folder.rename(tmp_path/"moved")):
                with pytest.raises(OSError):
                    operation()
            outside=subprocess.run([sys.executable,"-B","-c","from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b'bad')",str(source)],capture_output=True)
            assert outside.returncode!=0 and b"PermissionError" in outside.stderr
            expected="sha256:"+sha256(b"original").hexdigest()
            assert artifacts.source_identity(source)==expected
            assert artifacts.source_identity(source)==expected
            assert artifacts.source_identity(alternate)=="sha256:"+sha256(b"alternate").hexdigest()
            assert source.read_bytes()==b"original"
            assert sorted(p.name for p in folder.iterdir())==["source.dat"]
            assert len(reads)==2
            raise RuntimeError("stop")
    # Lock and memoized digest disappear on failure; even same-size edits are rehashed.
    old=source.stat()
    source.write_bytes(b"modified")
    os.utime(source,ns=(old.st_atime_ns,old.st_mtime_ns))
    assert artifacts.source_identity(source)=="sha256:"+sha256(b"modified").hexdigest()
    assert len(reads)==3


@pytest.mark.skipif(os.name!="nt",reason="Windows mandatory file sharing required")
def test_scope_falls_back_when_writer_is_already_open(tmp_path,monkeypatch):
    source=tmp_path/"source.dat"
    source.write_bytes(b"original")
    original=artifacts.file_digest
    reads=[]
    def counted(handle,*args):
        reads.append(1)
        return original(handle,*args)
    monkeypatch.setattr(artifacts,"file_digest",counted)
    with source.open("r+b") as writer:
        with artifacts.source_identity_scope(source) as active:
            assert not active
            first=artifacts.source_identity(source)
            writer.seek(0);writer.write(b"modified");writer.flush()
            assert artifacts.source_identity(source)!=first
    assert len(reads)==2


@pytest.mark.skipif(os.name!="nt",reason="Windows mandatory file sharing required")
def test_established_binding_mismatch_fails_closed_and_releases(tmp_path,monkeypatch):
    source=tmp_path/"source.dat"
    source.write_bytes(b"original")
    time.sleep(.05)
    original_stat=Path.stat
    hashes=[]
    original_digest=artifacts.file_digest
    def counted(handle,*args):
        hashes.append(1)
        return original_digest(handle,*args)
    monkeypatch.setattr(artifacts,"file_digest",counted)
    with pytest.raises(ValueError,match="Protected source identity changed"):
        with artifacts.source_identity_scope(source) as active:
            assert active
            artifacts.source_identity(source)
            # Simulate a conflicting path identity from the filesystem API
            # without trying to bypass its actual mandatory sharing protection.
            def mismatched_path(path,*args,**kwargs):
                result=original_stat(path,*args,**kwargs)
                if path==source:
                    return SimpleNamespace(st_dev=result.st_dev,st_ino=result.st_ino+1,
                        st_size=result.st_size,st_mtime_ns=result.st_mtime_ns,st_ctime_ns=result.st_ctime_ns,
                        st_file_attributes=result.st_file_attributes)
                return result
            with monkeypatch.context() as changed:
                changed.setattr(Path,"stat",mismatched_path)
                with pytest.raises(ValueError,match="Protected source identity changed"):
                    artifacts.source_identity(source)
            artifacts.verify_protected_source(source)
    assert hashes==[1]
    source.write_bytes(b"modified")
    assert artifacts.source_identity(source)=="sha256:"+sha256(b"modified").hexdigest()


@pytest.mark.skipif(os.name!="nt" or not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="Windows and FFmpeg required")
def test_pipeline_render_protected_source_equivalent_to_full_hash(tmp_path,monkeypatch):
    source=tmp_path/"source.mp4"
    exec_checked(["ffmpeg","-v","error","-f","lavfi","-i","color=s=540x960:r=12:d=14",
                  "-f","lavfi","-i","sine=duration=14","-shortest","-c:v","libx264","-c:a","aac",str(source)])
    transcript=tmp_path/"words.json"
    transcript.write_text(json.dumps({"segments":[{"start_ms":1000,"end_ms":10000,
      "text":"I finally realized why the library keeps blue envelopes in different books. What matters is the note that connects the reader with the author."}]}))
    inode=source.stat().st_ino
    original=artifacts.file_digest
    source_reads=[]
    def counted(handle,*args):
        if os.fstat(handle.fileno()).st_ino==inode:
            source_reads.append(1)
        return original(handle,*args)
    monkeypatch.setattr(artifacts,"file_digest",counted)
    layout=tmp_path/"layout.json"
    layout.write_text(json.dumps({"segments":[{"start_ms":0,"end_ms":14000,"layout":"gameplay-only"}]}))
    control=ClipControl.parse({"mode":"TARGET","clips":1,"min_ms":6000,"max_ms":12000,
                              "layout":"shorts","resolution":540,"aspect":"9:16","captions":False,
                              "onscreen_title":False})
    time.sleep(.05)
    start=time.perf_counter()
    optimized=process(source,tmp_path/"optimized",rights_ref="synthetic",transcript_path=transcript,
                      requirements=control,render=True,layout_plan=layout)
    optimized_time=time.perf_counter()-start
    optimized_reads=len(source_reads)
    @contextmanager
    def fallback(_):
        raise OSError("test unsupported binding")
        yield
    monkeypatch.setattr(artifacts,"_windows_bound_source",fallback)
    source_reads.clear()
    start=time.perf_counter()
    baseline=process(source,tmp_path/"baseline",rights_ref="synthetic",transcript_path=transcript,
                     requirements=control,render=True,layout_plan=layout)
    baseline_time=time.perf_counter()-start
    print(f"tiny fixture: protected={optimized_reads} full hashes / {optimized_time:.3f}s; baseline={len(source_reads)} / {baseline_time:.3f}s")
    assert optimized_reads==1 and len(source_reads)>optimized_reads
    assert optimized["source_id"]==baseline["source_id"]
    assert optimized["count_result"]==baseline["count_result"]
    assert len(optimized["clips"])==len(baseline["clips"])==1
    left,right=optimized["clips"][0],baseline["clips"][0]
    assert left["visual_renderer"]==right["visual_renderer"]=="shotcomposer"
    for key in ("start_ms","end_ms","width","height","visual_disposition"):
        assert left.get(key)==right.get(key)
    assert left["artifact_sha256"]["preview"]==right["artifact_sha256"]["preview"]
