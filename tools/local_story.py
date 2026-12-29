"""Install and serve the verified Qwen3-VL pair using an existing llama.cpp runtime."""
import sys
from pathlib import Path
import argparse
import shutil
import subprocess
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/"
if __package__ in (None, ""):
    sys.path.insert(0,str(ROOT))
from chomp.local_runtime import PAIRS, command, verify

FILES = PAIRS["4b"]


def prepare(folder, fetch):
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = folder / name
        if path.exists():
            verify(path, expected)
            continue
        if not fetch:
            raise ValueError(f"Missing {name}. Run with --download once while online.")
        if shutil.disk_usage(folder).free < (3000 if name.startswith("Qwen") else 600) * 1024**2:
            raise ValueError("Insufficient disk space for the next model file.")
        print("Downloading", name, flush=True)
        with urlopen(BASE + name, timeout=60) as response:
            with NamedTemporaryFile(dir=folder, delete=False) as stream:
                pending = Path(stream.name)
                try:
                    shutil.copyfileobj(response, stream, 1024**2)
                except BaseException:
                    stream.close()
                    pending.unlink(missing_ok=True)
                    raise
            try:
                verify(pending, expected)
                pending.rename(path)
            finally:
                pending.unlink(missing_ok=True)
    return [folder / name for name in FILES]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--folder", type=Path, default=ROOT/"models"/"story")
    parser.add_argument("--server", type=Path)
    args = parser.parse_args()
    model, vision = prepare(args.folder.resolve(), args.download)
    if args.check_only:
        return 0
    print("Starting local editor on 127.0.0.1 port 18941. Keep this console open.", flush=True)
    return subprocess.call(command(model, vision, 18941, args.server))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(f"Local editor unavailable. {error}") from error

