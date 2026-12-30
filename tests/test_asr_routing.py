"""Offline regression for capability-based ASR routing/provenance."""
import sys
from types import SimpleNamespace

import pytest

from chomp import asr


def test_cuda_library_probe_does_not_retry_legacy_dll_search(monkeypatch):
    import ctypes

    calls=[]
    def unavailable(name, **kw):
        calls.append((name,kw))
        raise OSError("DLL missing")
    monkeypatch.setattr(ctypes,"WinDLL",unavailable,raising=False)
    assert not asr._win_library_available("cublas64_12.dll")
    assert calls==[("cublas64_12.dll",{})]


def test_ct2_windows_cuda_dll_probe_checks_beyond_device_inventory(monkeypatch):
    fake=SimpleNamespace(__version__="4.9.1", get_cuda_device_count=lambda:1,
                         get_supported_compute_types=lambda _:{"float16"})
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    monkeypatch.setattr(asr, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(asr, "_win_library_available", lambda name: name != "cublas64_12.dll")
    assert "cublas64_12.dll" in asr._cuda_blocker()
    monkeypatch.setattr(asr, "_win_library_available", lambda _:True)
    assert asr._cuda_blocker() is None
    fake.get_cuda_device_count=lambda:0
    assert "no CUDA device" in asr._cuda_blocker()
    fake.get_cuda_device_count=lambda:1
    fake.get_supported_compute_types=lambda _:{"float32"}
    assert "float16" in asr._cuda_blocker()


def test_fallback_uses_cpu_engine_and_existing_cpu_transcript_cache(tmp_path, monkeypatch):
    monkeypatch.delenv("CHOMP_ASR_CPU_THREADS",raising=False)
    model=tmp_path/"model"
    model.mkdir()
    (model/"tokenizer.json").write_text("{}")
    (model/"model.bin").write_bytes(b"weights")
    monkeypatch.setattr(asr, "_cuda_blocker", lambda:"Missing cuBLAS")
    created=[]
    def create(path, **kw):
        created.append(kw)
        return object()
    fake=SimpleNamespace(WhisperModel=create)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    cpu=asr.LocalTranscriber(str(model),"cpu")
    fallback=asr.LocalTranscriber(str(model),"cuda")
    cpu.model_path=fallback.model_path=model
    assert fallback.fingerprint["device"]=="cpu"
    assert fallback.fingerprint["requested_device"]=="cuda"
    assert fallback.fingerprint["fallback_reason"]=="Missing cuBLAS"
    assert cpu.fingerprint["device"]=="cpu" and "fallback_reason" not in cpu.fingerprint
    assert fallback.engine is fallback.engine
    assert created==[{"device":"cpu","local_files_only":True,"compute_type":"int8"}]
    rows=[dict(start_ms=100,end_ms=200,text="Hello")]
    monkeypatch.setattr(cpu,"transcribe",lambda *a, **kw:rows)
    first,key=cpu.cached(tmp_path/"cache",tmp_path/"media","source",1000,0)
    def unexpected(*a, **kw):
        raise AssertionError("Fallback should use the existing CPU transcript")
    monkeypatch.setattr(fallback,"transcribe",unexpected)
    second,other=fallback.cached(tmp_path/"cache",tmp_path/"media","source",1000,0)
    assert key==other and first==second and fallback.last_cache_hit


def test_healthy_cuda_route_is_not_forced_to_cpu(monkeypatch):
    monkeypatch.setattr(asr,"_cuda_blocker",lambda:None)
    transcriber=asr.LocalTranscriber("small","cuda")
    assert transcriber.device=="cuda"
    assert transcriber.fallback_reason is None


@pytest.mark.parametrize("value",["0","-1","1.5","100","auto"," 4","99999999999"])
def test_cpu_threads_override_is_strictly_bounded(monkeypatch,value):
    monkeypatch.setenv("CHOMP_ASR_CPU_THREADS",value)
    monkeypatch.setattr(asr.os,"cpu_count",lambda:12)
    with pytest.raises(ValueError,match="CHOMP_ASR_CPU_THREADS"):
        _=asr.LocalTranscriber("small","cpu").cpu_threads


def test_cpu_threads_override_reaches_engine_and_cache_identity(tmp_path,monkeypatch):
    monkeypatch.setattr(asr.os,"cpu_count",lambda:12)
    monkeypatch.delenv("CHOMP_ASR_CPU_THREADS",raising=False)
    baseline=asr.LocalTranscriber("small","cpu")
    baseline.model_path=tmp_path
    monkeypatch.setenv("CHOMP_ASR_CPU_THREADS","4")
    override=asr.LocalTranscriber("small","cpu")
    override.model_path=tmp_path
    (tmp_path/"tokenizer.json").write_text("{}")
    assert baseline.cpu_threads==4  # Resolution is intentionally lazy.
    monkeypatch.delenv("CHOMP_ASR_CPU_THREADS",raising=False)
    stock=asr.LocalTranscriber("small","cpu")
    stock.model_path=tmp_path
    assert stock.cpu_threads==0
    monkeypatch.setenv("CHOMP_ASR_CPU_THREADS","4")
    assert override.fingerprint["cpu_threads"]==4
    assert "cpu_threads" not in stock.fingerprint
    created=[]
    monkeypatch.setitem(sys.modules,"faster_whisper",SimpleNamespace(
        WhisperModel=lambda path,**kw:created.append(kw)))
    _=override.engine
    assert created[0]["cpu_threads"]==4
    for transcriber in (stock,override):
        monkeypatch.setattr(transcriber,"transcribe",lambda *a,**kw:[])
    _,a=stock.cached(tmp_path/"cache",tmp_path/"media","source",1000,0)
    _,b=override.cached(tmp_path/"cache",tmp_path/"media","source",1000,0)
    assert a!=b
    monkeypatch.setattr(asr,"_cuda_blocker",lambda:None)
    assert asr.LocalTranscriber("small","cuda").cpu_threads==0


def test_project_cuda_runtime_verifies_before_registering_paths(tmp_path,monkeypatch):
    from hashlib import sha256
    folder=tmp_path/"runtime"
    folder.mkdir()
    dll=folder/"cublas64_12.dll"
    dll.write_bytes(b"verified")
    monkeypatch.setattr(asr,"_GPU_RUNTIME_ROOT",tmp_path)
    monkeypatch.setattr(asr,"_GPU_DLLS",{"runtime":{"cublas64_12.dll":sha256(b"verified").hexdigest()}})
    monkeypatch.setenv("PATH","original-path")
    opened=[]
    monkeypatch.setattr(asr.os,"add_dll_directory",lambda path:opened.append(path) or object(),raising=False)
    asr._register_project_cuda.cache_clear()
    try:
        dll.write_bytes(b"wrong")
        with pytest.raises(ValueError,match="checksum-mismatched"):
            asr._register_project_cuda()
        assert opened==[] and asr.os.environ["PATH"]=="original-path"
        dll.write_bytes(b"verified")
        handles=asr._register_project_cuda()
        assert len(handles)==1 and opened==[str(folder)]
        assert asr.os.environ["PATH"]==str(folder)+asr.os.pathsep+"original-path"
        assert asr._register_project_cuda() is handles
        assert opened==[str(folder)]
    finally:
        asr._register_project_cuda.cache_clear()


def test_project_cuda_runtime_is_opt_in_and_registers_before_ct2(monkeypatch):
    fake=SimpleNamespace(__version__="4.9.1",get_cuda_device_count=lambda:1,
                         get_supported_compute_types=lambda _:{"float16"})
    monkeypatch.setitem(sys.modules,"ctranslate2",fake)
    monkeypatch.setattr(asr,"sys",SimpleNamespace(platform="win32"))
    monkeypatch.setattr(asr,"_win_library_available",lambda _:True)
    registered=[]
    monkeypatch.setattr(asr,"_register_project_cuda",lambda:registered.append(True))
    monkeypatch.delenv("CHOMP_ASR_GPU_RUNTIME",raising=False)
    assert asr._cuda_blocker() is None and registered==[]
    monkeypatch.setenv("CHOMP_ASR_GPU_RUNTIME","1")
    assert asr._cuda_blocker() is None and registered==[True]
