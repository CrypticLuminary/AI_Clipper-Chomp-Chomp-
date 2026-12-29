"""One Windows entry point for the installed project and extracted source copies."""
import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Thread
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
INSTALLED = Path(os.getenv("CHOMP_HOME") or r"D:\AI _Clipper\chomp-chomp\recovery-r01-framecraft")
ROOTS = tuple(dict.fromkeys((ROOT, INSTALLED)))
sys.path.insert(0, str(ROOT))


def ensure_environment():
    modules = ("av", "numpy", "cv2", "onnxruntime", "tokenizers", "jsonschema", "faster_whisper")
    if all(find_spec(name) for name in modules):
        return
    if "--prepared" in sys.argv:
        raise RuntimeError("Some Studio dependencies failed to install. Check the installer log above.")
    print("Preparing a private Python environment for Studio. The first run may download packages.",flush=True)
    folder = ROOT / "outputs" / "studio-env"
    python = folder / "Scripts" / "python.exe"
    uv = shutil.which("uv")
    if not python.is_file():
        create = [uv,"venv","--python",sys.executable] if uv else [sys.executable,"-m","venv"]
        subprocess.run([*create,str(folder)],check=True)
    pip = [uv,"pip","install","--python",str(python)] if uv else [str(python),"-m","pip","install"]
    subprocess.run([*pip,".[batch,asr,director,youtube]"],check=True)
    raise SystemExit(subprocess.call([str(python),"-I",__file__,"--prepared",*sys.argv[1:]]))


def discover():
    from chomp.local_runtime import PAIRS
    def locate(key, candidates):
        if not os.getenv(key):
            found = next((path for path in candidates if path.exists()),None)
            if found:
                os.environ[key] = str(found)
    locate("CHOMP_STUDIO_MINILM", (r.parent/"cycle3-evolution/models/minilm" for r in ROOTS
                                  if (r.parent/"cycle3-evolution/models/minilm/tokenizer.json").is_file()))
    locate("CHOMP_YOLOX", (p for r in ROOTS for p in (r/"models/yolox_s.onnx",
            r.parent.parent/"multiclip-research/repos/OpenClipper/src-tauri/resources/models/clipper-vision/yolox_s.onnx")))
    if not shutil.which("llama-server"):
        locate("CHOMP_LLAMA_SERVER",(p for r in ROOTS for p in (
            r/"llama/llama-server.exe", r.parent.parent/"r02-1-checkpoint/llama/llama-server.exe")))
    if not os.getenv("CHOMP_STORY_MODELS"):
        folders = [r/"models/story" for r in ROOTS]
        def available(folder):
            return sum(all((folder/f).is_file() for f in pair) for pair in PAIRS.values())
        os.environ["CHOMP_STORY_MODELS"] = str(max(folders,key=available))
    bins = [r/"outputs/youtube/Scripts" for r in ROOTS]
    bins.extend([r/"ffmpeg/bin" for r in ROOTS])
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        bins.extend(Path(os.getenv("LOCALAPPDATA","." )).glob("Microsoft/WinGet/Packages/Gyan.FFmpeg_*/ffmpeg-*/bin"))
    os.environ["PATH"] = os.pathsep.join([str(b) for b in bins if b.is_dir()]+[os.environ["PATH"]])


def smoke_test():
    from chomp.studio.server import StudioServer
    with StudioServer(0, ROOT/"outputs/full") as server:
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            with urlopen(url+"/api/session",timeout=10) as reply:
                print("Studio capabilities", json.load(reply)["capabilities"])
            with urlopen(url,timeout=10) as reply:
                if b'id="captions"' not in reply.read():
                    raise RuntimeError("Studio could not load its interface.")
        finally:
            server.shutdown()
            thread.join()
    print("Studio startup and local HTTP check passed.")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--prepared", action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true",help="Verify the local installation and exit")
    parser.add_argument("--verify-models",action="store_true",help="Also check GGUF hashes")
    args=parser.parse_args()
    os.chdir(ROOT)
    ensure_environment()
    discover()
    from chomp.local_runtime import PAIRS, installed, verify
    print("Python",sys.executable)
    if find_spec("pypdf"):
        print("Campaign PDF reader found")
    else:
        print("PDF import unavailable. Install the director extra for PDF files. Text briefs still work.")
    missing = [name for name in ("ffmpeg","ffprobe") if not shutil.which(name)]
    if missing:
        raise RuntimeError("Missing "+", ".join(missing)+". Install FFmpeg or place its tools in ffmpeg/bin.")
    info = installed()
    for size, present in info["models"].items():
        print("Qwen",size.upper(),"and visual encoder", "found" if present else "unavailable")
        if present and args.verify_models:
            for name,digest in PAIRS[size].items():
                verify(Path(os.environ["CHOMP_STORY_MODELS"])/name,digest)
            print(size.upper(),"hashes verified")
    if not info["runtime"] or not any(info["models"].values()):
        print("Story mode needs llama-server and a Qwen pair. Other editing modes remain available.")
    if args.check:
        smoke_test()
        return
    from chomp.studio.desktop import main as launch
    launch()


if __name__ == "__main__":
    try:
        main()
    except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Studio setup failed. {exc}") from exc

