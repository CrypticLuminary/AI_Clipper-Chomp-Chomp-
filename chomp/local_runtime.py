"""One verified local vision server per active Studio job."""
from contextlib import contextmanager, ExitStack
from hashlib import file_digest
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {
    "4b": {
        "Qwen3VL-4B-Instruct-Q4_K_M.gguf": "66358cb18bb6b3b1b6675aa412c7a88ef01d228f481184d13668e5201c730a0a",
        "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf": "30ba2c7dd3127a4561b6cba9d13d0f711c91bdb38742e2f56d73c8cb596bd06d",
    },
    "9b": {
        "Qwen3.5-9B-Q4_K_M.gguf": "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8",
        "mmproj-F16.gguf": "f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f",
    },
}


def verify(path, expected):
    if not path.is_file():
        raise ValueError(f"Missing {path.name} in {path.parent}")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Model SHA-256 mismatch for {path.name}. Existing files were preserved.")


def server_path():
    return Path(os.getenv("CHOMP_LLAMA_SERVER") or shutil.which("llama-server") or (
        ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe"))


def installed():
    root = Path(os.getenv("CHOMP_STORY_MODELS") or ROOT/"models"/"story")
    return {"runtime":server_path().is_file(),
            "models":{size:all((root/name).is_file() for name in pair) for size,pair in PAIRS.items()}}


def cpu_server_path():
    return Path(os.getenv("CHOMP_LLAMA_CPU_SERVER") or
                ROOT.parent.parent/"r02-1-checkpoint"/"llama"/"llama-server.exe")


def gpu_layers(size, server):
    runtime = ROOT/"outputs"/"gpu-runtime"/"llama"/"b13099"
    if Path(server).resolve() != (runtime/"bin"/"llama-server.exe").resolve():
        raise ValueError("GPU runtime is not the verified project-local executable.")
    try:
        marker = json.loads((runtime/"gpu-ready.json").read_text(encoding="utf-8"))
        model = marker["models"][size]
        expected = {"4b": "all", "9b": "16"}[size]
        if (marker["release"] != "b13099" or marker["context"] != 12288 or
                model["status"] != "verified" or str(model["layers"]) != expected):
            raise ValueError("GPU model routing has not passed its local smoke test.")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("GPU model routing has not passed its local smoke test.") from exc
    return expected


def command(model, vision, port, server=None, *, layers=None):
    server = server or server_path()
    if not Path(server).is_file():
        raise ValueError("Set CHOMP_LLAMA_SERVER to a recent llama-server executable.")
    args = [str(server), "--host", "127.0.0.1", "--port", str(port), "--model", str(model),
            "--mmproj", str(vision), "--ctx-size", "12288", "--parallel", "1", "--threads", "5",
            "--reasoning", "off", "--no-webui", "--no-warmup", "--image-max-tokens", "900",
            "--no-mmproj-offload"]
    if layers is not None:
        if str(layers) not in {"0", "16", "all"}:
            raise ValueError("Unverified GPU layer budget")
        args.extend(("--n-gpu-layers", str(layers), "--device", "none" if str(layers)=="0" else "CUDA0",
                     "--fit", "off", "--log-verbosity", "4"))
    return args


class AdaptiveDirector:
    """Switch at most once. Releasing the first server before starting the next keeps RAM bounded."""
    timeline = True
    ranker = None

    def __init__(self, cfg, folder, tick, stack):
        self.cfg, self.folder, self.tick, self.stack = cfg, folder, tick, stack
        self.current = None
        self.size = "4b"
        self.history = []
        # Actual adaptive placement can change after this fingerprint is consumed
        # (CPU fallback or promotion). Do not reuse another GPU job's decisions.
        self._gpu_scope = uuid4().hex if os.getenv("CHOMP_LLAMA_GPU_RUNTIME") == "1" else None

    @property
    def fingerprint(self):
        base = {"provider":"adaptive-llama.cpp", "version":2, "models":PAIRS}
        if self._gpu_scope:
            base.update(runtime_policy="b13099-cuda-12.4-4b-all-9b-16-cpu-fallback", gpu_job_scope=self._gpu_scope)
        return base

    def promote(self, reason):
        if self.size == "9b":
            return False
        self.stack.close()
        self.current = None
        self.size = "9b"
        self.history.append(reason)
        self.tick("switching_to_9b", reason=reason)
        return True

    def _load(self):
        from .story_provider import LocalDirector
        config = self.stack.enter_context(editor({**self.cfg,"local_model":self.size},self.folder,self.tick))
        backend = config.get("_runtime_backend")
        self.current = LocalDirector(config["_port"], **(
            {"runtime_backend":backend,"runtime_executable":config.get("_runtime_executable")}
            if backend in {"cpu","cuda"} else {}))

    def complete_structured_frames(self, prompt, contract, images, *, timeout):
        from .director.provider import Response
        deadline = time.monotonic()+timeout
        if self.current is None:
            try:
                self._load()
            except InterruptedError:
                raise
            except (ValueError,RuntimeError,OSError):
                if not self.promote("4B startup failed"):
                    raise
                self._load()
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            return Response("timeout")
        self.tick("running_story_editor", model=self.size)
        return self.current.complete_structured_frames(prompt,contract,images,timeout=remaining)


@contextmanager
def editor(cfg, folder, tick):
    size = cfg.get("local_model")
    if not size:
        yield cfg
        return
    if size == "auto" and cfg.get("local_director"):
        with ExitStack() as stack:
            adaptive = AdaptiveDirector(cfg,folder,tick,stack)
            yield {**cfg,"_adaptive":adaptive}
        return
    if not cfg.get("local_director") or size not in PAIRS:
        raise ValueError("Invalid local editor selection")
    tick("verifying_model", model=size)
    root = Path(os.getenv("CHOMP_STORY_MODELS") or ROOT/"models"/"story").resolve()
    model, vision = [root / name for name in PAIRS[size]]
    for path in (model, vision):
        verify(path, PAIRS[size][path.name])
    with ExitStack() as stack:
        if os.getenv("CHOMP_LLAMA_GPU_RUNTIME") == "1":
            try:
                executable = server_path()
                layers = gpu_layers(size, executable)
                managed = stack.enter_context(_serve(cfg, folder, tick, model, vision, executable, layers, "cuda"))
            except InterruptedError:
                raise
            except (OSError, RuntimeError, ValueError):
                tick("local_editor_cpu_fallback", model=size, reason="GPU unavailable or failed verified startup")
                managed = stack.enter_context(_serve(cfg, folder, tick, model, vision, cpu_server_path(), "0", "cpu"))
        else:
            managed = stack.enter_context(_serve(cfg, folder, tick, model, vision, server_path(), None, "default"))
        # Only startup failures trigger fallback, never errors from the caller's active edit.
        yield managed


@contextmanager
def _serve(cfg, folder, tick, model, vision, executable, layers, backend):
    from .story_provider import LocalDirector
    size = cfg["local_model"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    tick("loading_model", model=size, **({"backend": backend, "gpu_layers": layers} if layers is not None else {}))
    client = LocalDirector(port)
    log_path = folder / (f"local-editor-{size}.log" if backend == "default" else f"local-editor-{size}-{backend}.log")
    with log_path.open("wb") as log:
        server = subprocess.Popen(command(model, vision, port, server=executable, layers=layers),
                                  stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            deadline = time.monotonic()+120
            while time.monotonic() < deadline and server.poll() is None:
                try:
                    if client.request("/health", 2)["status"] == "ok":
                        if Path(client.fingerprint["model"]).name != model.name:
                            raise ValueError("Unexpected model served by local runtime")
                        break
                except OSError:
                    pass
                time.sleep(.35)
            else:
                raise ValueError(f"Qwen {size} could not start. Check {log_path.name} in the job folder.")
            if backend == "cuda":
                details = log_path.read_text(encoding="utf-8", errors="replace")
                offload = re.search(r"offloaded (\d+)/(\d+) layers to GPU", details)
                if not offload or "CUDA0" not in details:
                    raise ValueError("The GPU server did not confirm CUDA layer placement")
                actual, total = map(int, offload.groups())
                if (actual <= 0 or (layers == "all" and actual != total) or
                        (layers != "all" and actual != int(layers))):
                    raise ValueError("Actual CUDA layer placement differs from the verified budget")
                tick("local_editor_backend", model=size, backend="cuda", gpu_layers=actual, total_layers=total)
            elif backend == "cpu":
                tick("local_editor_backend", model=size, backend="cpu", gpu_layers=0)
            yield {**cfg, "_port": port, "_runtime_backend": backend, "_runtime_executable": str(executable)}
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()

