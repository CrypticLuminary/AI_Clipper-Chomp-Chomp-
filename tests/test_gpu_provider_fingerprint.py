from chomp.story_provider import LocalDirector
from chomp.studio.worker import models
from chomp.clipcontrol import ClipControl


def test_managed_editor_runtime_backend_separates_fingerprint_and_dialogue_cache(tmp_path, monkeypatch):
    executable = tmp_path / "llama-server.exe"
    executable.write_bytes(b"same wrapper binary")
    def fake_request(self, path, timeout, payload=None):
        assert path == "/v1/models"
        return {"data": [{"id": "same-model.gguf"}]}
    monkeypatch.setattr(LocalDirector, "request", fake_request)
    cpu = LocalDirector(runtime_backend="cpu", runtime_executable=executable)
    gpu = LocalDirector(runtime_backend="cuda", runtime_executable=executable)
    normal = LocalDirector()
    assert "managed_runtime" not in normal.fingerprint
    assert cpu.fingerprint["managed_runtime"]["backend"] == "cpu"
    assert gpu.fingerprint["managed_runtime"]["backend"] == "cuda"
    assert cpu.fingerprint != gpu.fingerprint
    for provider in (cpu, gpu, normal):
        provider.source_id = "sha256:source"
        provider.cache_dialogue(tmp_path / "decisions", "4b", executable)
    assert len({p._decision_path({"prompt": "same"}) for p in (cpu, gpu, normal)}) == 3


def test_managed_story_provider_uses_effective_fallback_executable(tmp_path):
    executable = tmp_path / "cpu-server.exe"
    executable.write_bytes(b"cpu runtime")
    _, provider = models({"local_director": True, "local_model": "4b", "_port": 19000,
                          "_runtime_backend": "cpu", "_runtime_executable": str(executable)}, ClipControl())
    assert provider.runtime_identity["backend"] == "cpu"
    assert provider.runtime_executable == executable
