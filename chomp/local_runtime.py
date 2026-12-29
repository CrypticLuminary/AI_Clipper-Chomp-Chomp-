"""One verified local vision server per active Studio job."""
from contextlib import contextmanager, ExitStack
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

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


def command(model, vision, port, server=None):
    server = server or server_path()
    if not Path(server).is_file():
        raise ValueError("Set CHOMP_LLAMA_SERVER to a recent llama-server executable.")
    return [str(server), "--host", "127.0.0.1", "--port", str(port), "--model", str(model),
            "--mmproj", str(vision), "--ctx-size", "12288", "--parallel", "1", "--threads", "5",
            "--reasoning", "off", "--no-webui", "--no-warmup", "--image-max-tokens", "900",
            "--no-mmproj-offload"]


class AdaptiveDirector:
    """Switch at most once. Releasing the first server before starting the next keeps RAM bounded."""
    timeline = True
    ranker = None

    def __init__(self, cfg, folder, tick, stack):
        self.cfg, self.folder, self.tick, self.stack = cfg, folder, tick, stack
        self.current = None
        self.size = "4b"
        self.history = []

    @property
    def fingerprint(self):
        return {"provider":"adaptive-llama.cpp", "version":2, "models":PAIRS}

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
        self.current = LocalDirector(config["_port"])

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
    from .story_provider import LocalDirector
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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    tick("loading_model", model=size)
    client = LocalDirector(port)
    with (folder/f"local-editor-{size}.log").open("wb") as log:
        server = subprocess.Popen(command(model, vision, port), stdin=subprocess.DEVNULL, stdout=log,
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
                raise ValueError(f"Qwen {size} could not start. Check local-editor-{size}.log in the job folder.")
            yield {**cfg, "_port": port}
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()

