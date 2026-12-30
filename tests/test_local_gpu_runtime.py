from contextlib import contextmanager
import json

import pytest

from chomp import local_runtime as runtime


@pytest.fixture
def portable(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    root = tmp_path/"outputs"/"gpu-runtime"/"llama"/"b13099"
    server = root/"bin"/"llama-server.exe"
    server.parent.mkdir(parents=True)
    server.touch()
    marker = {"release":"b13099","context":12288,
              "models":{"4b":{"status":"verified","layers":"all"},"9b":{"status":"verified","layers":"16"}}}
    (root/"gpu-ready.json").write_text(json.dumps(marker),encoding="utf-8")
    monkeypatch.setenv("CHOMP_LLAMA_SERVER",str(server))
    cpu = tmp_path/"cpu.exe"
    cpu.touch()
    monkeypatch.setenv("CHOMP_LLAMA_CPU_SERVER",str(cpu))
    monkeypatch.delenv("CHOMP_LLAMA_GPU_RUNTIME",raising=False)
    monkeypatch.setattr(runtime,"verify",lambda *_:None)
    return server,cpu


def test_verified_model_specific_layer_commands(portable):
    server,cpu = portable
    assert runtime.gpu_layers("4b",server)=="all"
    assert runtime.gpu_layers("9b",server)=="16"
    with pytest.raises(ValueError):
        runtime.gpu_layers("9b",cpu)
    stock=runtime.command("model","vision",1234,server=cpu)
    assert "--n-gpu-layers" not in stock
    for size,expected in [("4b","all"),("9b","16")]:
        args=runtime.command("model","vision",1234,server=server,layers=runtime.gpu_layers(size,server))
        assert args[args.index("--n-gpu-layers")+1]==expected
        assert args[args.index("--ctx-size")+1]=="12288"
        assert args[args.index("--device")+1]=="CUDA0"
        assert "--no-mmproj-offload" in args
    fallback=runtime.command("model","vision",1234,server=cpu,layers="0")
    assert fallback[fallback.index("--device")+1]=="none"


@pytest.mark.parametrize("opt_in,fail_start,expected",[(False,False,["default"]),(True,False,["cuda"]),
                                                         (True,True,["cuda","cpu"])])
def test_opt_in_startup_fallback_only(portable,tmp_path,monkeypatch,opt_in,fail_start,expected):
    calls=[]
    @contextmanager
    def fake_serve(cfg,folder,tick,model,vision,exe,layers,backend):
        calls.append(backend)
        if backend=="cuda" and fail_start:
            raise ValueError("synthetic CUDA startup failure")
        yield {**cfg,"_runtime_backend":backend}

    monkeypatch.setattr(runtime,"_serve",fake_serve)
    if opt_in:
        monkeypatch.setenv("CHOMP_LLAMA_GPU_RUNTIME","1")
    with pytest.raises(RuntimeError,match="caller"):
        with runtime.editor({"local_director":True,"local_model":"9b"},tmp_path,lambda *a,**k:None) as cfg:
            assert cfg["_runtime_backend"]==expected[-1]
            # A failure after editor startup must not run the edit again on CPU.
            raise RuntimeError("caller edit failure")
    assert calls==expected


def test_gpu_adaptive_fingerprint_does_not_reuse_unresolved_backend(portable,tmp_path,monkeypatch):
    from contextlib import ExitStack
    a=runtime.AdaptiveDirector({},tmp_path,lambda *a,**k:None,ExitStack())
    b=runtime.AdaptiveDirector({},tmp_path,lambda *a,**k:None,ExitStack())
    assert a.fingerprint==b.fingerprint
    monkeypatch.setenv("CHOMP_LLAMA_GPU_RUNTIME","1")
    gpu_a=runtime.AdaptiveDirector({},tmp_path,lambda *a,**k:None,ExitStack())
    gpu_b=runtime.AdaptiveDirector({},tmp_path,lambda *a,**k:None,ExitStack())
    assert gpu_a.fingerprint==gpu_a.fingerprint
    assert gpu_a.fingerprint!=gpu_b.fingerprint
    assert "9b-16" in gpu_a.fingerprint["runtime_policy"]
