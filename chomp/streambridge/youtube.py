"""Opt-in single completed YouTube recording import via a local yt-dlp installation."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from .source import BridgeError, resolve
from ..artifacts import digest_file


def command(url, limits):
    if importlib.util.find_spec("yt_dlp"):
        cmd = [sys.executable, "-I", "-m", "yt_dlp"]
    elif exe := shutil.which("yt-dlp"):
        cmd = [exe]
    else:
        raise BridgeError("missing_downloader", "Install yt-dlp with the YouTube setup script or attach the original file.")
    if not shutil.which("deno") and shutil.which("node"):
        cmd += ["--js-runtimes", "node"]
    return cmd + [
        "--ignore-config", "--no-plugin-dirs", "--no-playlist", "--no-cache-dir",
        "--no-progress", "--no-simulate", "--abort-on-unavailable-fragments",
        "--match-filters", "live_status=not_live", "--match-filters", "live_status=was_live",
        "--socket-timeout", str(int(limits.timeout_seconds)), "--retries", str(limits.retries),
        "--fragment-retries", str(limits.retries), "--max-filesize", str(limits.max_bytes),
        "-f", "bv[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mkv",
        "-o", "recording.%(ext)s", "--print-to-file", "after_move:%(filepath)s", "done.txt",
        "--", url,
    ]


def download(source, dest, limits, expected, progress, cancel):
    canonical = resolve(source.canonical_url)
    if canonical.platform != "youtube" or canonical.source_id != source.source_id:
        raise BridgeError("invalid_source", "Choose one YouTube video.")
    if source.live_status in {"live", "upcoming"}:
        raise BridgeError("media_unavailable", "Wait for the completed recording or use a permitted live feed.")
    args = command(canonical.canonical_url, limits)
    deadline = monotonic() + limits.total_seconds
    with TemporaryDirectory(dir=dest.parent, ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve()
        with subprocess.Popen(args, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as job:
            try:
                last = 0
                while job.poll() is None:
                    cancel()
                    if monotonic() > deadline:
                        raise BridgeError("timeout", "YouTube import timed out. Try an authorized local recording.")
                    sizes = []
                    for item in root.glob("recording.*"):
                        try:
                            sizes.append(item.stat().st_size)
                        except FileNotFoundError:
                            pass
                    size = sum(sizes)
                    if size > 2 * limits.max_bytes or shutil.disk_usage(root).free < limits.min_free_bytes:
                        raise BridgeError("storage_limit", "Insufficient space for download and audio/video merge.")
                    if size > last + 1024**2:
                        progress(size, None)
                        last = size
                    try:
                        job.wait(timeout=.5)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if job.poll() is None:
                    job.kill()
                    job.wait()
        cancel()
        receipt = root / "done.txt"
        if job.returncode or not receipt.is_file():
            raise BridgeError("media_unavailable", "Could not import this completed YouTube video. Check network, access, "
                              "size limits, current yt-dlp and Deno or Node. You can attach the original file instead.")
        lines = receipt.read_text(encoding="utf-8").splitlines()
        if len(lines) != 1:
            raise BridgeError("invalid_media", "Expected exactly one downloaded recording.")
        path = (root / lines[0]).resolve()
        if path.parent != root or path.stem != "recording" or not path.is_file():
            raise BridgeError("invalid_media", "Missing downloaded media.")
        if not 0 < path.stat().st_size <= limits.max_bytes:
            raise BridgeError("storage_limit", "The recording exceeds the download limit.")
        actual = digest_file(path)
        if expected and actual != expected:
            raise BridgeError("integrity_error", "The recording SHA-256 did not match the supplied digest.")
        path.replace(dest)
        progress(dest.stat().st_size, dest.stat().st_size)
        return actual
