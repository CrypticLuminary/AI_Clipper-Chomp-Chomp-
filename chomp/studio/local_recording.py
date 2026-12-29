"""Read an explicitly selected original in place. No file paths from HTTP."""
from collections import OrderedDict
from pathlib import Path
import json
import os
import secrets
import subprocess
import sys
from threading import Lock

VIDEO = (".mp4",".mov",".mkv",".webm",".ts",".avi",".m4v")


def choose():
    # Isolate Tk's event loop from the threaded server. Never interpolate user input.
    try:
        p = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())],
                           capture_output=True, check=True, timeout=300)
        return json.loads(p.stdout)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        raise ValueError("Could not open the desktop picker. Try again or copy the file into Studio.") from exc


def identity(path):
    try:
        stat = path.stat()
        if not path.is_file() or not stat.st_size or path.suffix.lower() not in VIDEO:
            raise ValueError("Choose a nonempty recording in a supported video format.")
        return [stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]
    except OSError as exc:
        raise ValueError("Recording unavailable. Reconnect the drive and select the original again.") from exc


class LocalRecordings:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = Lock()
        self.dialog = Lock()

    def pick(self):
        if not self.dialog.acquire(blocking=False):
            raise ValueError("A file picker is already open. Finish choosing the recording.")
        try:
            selected = choose()
            if not selected:
                return None
            path = Path(selected)
            if not path.is_absolute() or str(path).startswith("\\\\"):
                raise ValueError("Choose a recording on a local drive.")
            path = path.resolve()
            signature = identity(path)
            token = secrets.token_urlsafe(24)
            with self.lock:
                self.entries[token] = (path,signature)
                if len(self.entries)>64:
                    self.entries.popitem(last=False)
            return {"key":token,"name":path.name,"bytes":signature[2]}
        finally:
            self.dialog.release()

    def lookup(self, key):
        with self.lock:
            entry = self.entries.get(key) if isinstance(key,str) else None
        if not entry:
            raise ValueError("Choose the original recording again in this Studio session.")
        path,signature = entry
        if identity(path)!=signature:
            raise ValueError("The selected recording changed. Choose it again.")
        return path,signature


if __name__=="__main__":
    from tkinter import Tk, filedialog
    root=Tk()
    root.withdraw()
    try:
        if os.name=="nt":
            root.attributes("-topmost",True)
        selected=filedialog.askopenfilename(parent=root,title="Open original in Chomp-Chomp Studio",
                        filetypes=[("Video recordings"," ".join("*"+ext for ext in VIDEO))])
        print(json.dumps(selected or None))
    finally:
        root.destroy()
