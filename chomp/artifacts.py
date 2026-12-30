"""Versioned local artifacts and crash-safe writes."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from functools import wraps
import stat
from hashlib import file_digest, sha256
from pathlib import Path
import json
import os
import tempfile
import time


def json_text(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def digest_file(path: Path) -> str:
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def artifact_key(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


_SOURCE_BINDING = ContextVar("source_binding", default=None)


def _stat_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class _BoundSource:
    def __init__(self, path, handle):
        self.path, self.handle = path, handle
        current = os.fstat(handle.fileno())
        pathname = path.stat(follow_symlinks=False)
        self.identity = _stat_identity(current)
        # Windows Python fstat and stat may expose different creation/change
        # clock semantics. Compare each to itself, not across the two APIs.
        self.ctime = current.st_ctime_ns, pathname.st_ctime_ns
        self.digest = None
        self.invalid = False
        self.verify()

    def matches(self, path):
        return Path(path).expanduser().absolute() == self.path

    def verify(self):
        if self.invalid:
            raise ValueError("Protected source identity changed during processing")
        try:
            current = os.fstat(self.handle.fileno())
            pathname = self.path.stat(follow_symlinks=False)
            if (not stat.S_ISREG(current.st_mode) or not current.st_ino
                    or _stat_identity(current) != self.identity
                    or _stat_identity(pathname) != self.identity
                    or (current.st_ctime_ns,pathname.st_ctime_ns) != self.ctime
                    or getattr(pathname,"st_file_attributes",0) & 0x400):
                raise ValueError("Protected source identity changed during processing")
        except (OSError,ValueError):
            # A renderer may catch ValueError and attempt a fallback. Once
            # protected binding is uncertain, never publish this invocation.
            self.invalid = True
            self.digest = None
            raise

    def identity_digest(self):
        self.verify()
        if self.digest is None:
            self.handle.seek(0)
            self.digest = "sha256:" + file_digest(self.handle, "sha256").hexdigest()
            self.verify()
        return self.digest


@contextmanager
def _windows_bound_source(path):
    """Use mandatory Windows sharing, not timestamp-only or persistent caching."""
    import ctypes
    from ctypes import wintypes as w
    import msvcrt

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
    create.restype = w.HANDLE
    close = k.CloseHandle
    close.argtypes, close.restype = [w.HANDLE], w.BOOL
    drive_type = k.GetDriveTypeW
    drive_type.argtypes, drive_type.restype = [w.LPCWSTR], w.UINT
    attrs = k.GetFileAttributesW
    attrs.argtypes, attrs.restype = [w.LPCWSTR], w.DWORD
    final = k.GetFinalPathNameByHandleW
    final.argtypes, final.restype = [w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD], w.DWORD
    volume = k.GetVolumeInformationByHandleW
    volume.argtypes = [w.HANDLE,w.LPWSTR,w.DWORD,ctypes.POINTER(w.DWORD),
                       ctypes.POINTER(w.DWORD),ctypes.POINTER(w.DWORD),w.LPWSTR,w.DWORD]
    volume.restype = w.BOOL
    invalid = ctypes.c_void_p(-1).value
    path = Path(path).expanduser().resolve(strict=True)
    if drive_type(path.anchor) != 3 or not path.is_file():
        raise OSError("Source is not a local fixed-drive regular file")

    def open_handle(target, access, sharing, flags):
        handle = create(str(target),access,sharing,None,3,flags,None)
        if handle == invalid:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def check_path(handle,target):
        # Reject junctions, symlinks and other removable namespace indirection.
        attr = attrs(str(target))
        if attr == 0xffffffff or attr & 0x400:
            raise OSError("Reparse source path cannot be protected")
        buf = ctypes.create_unicode_buffer(32768)
        length = final(handle,buf,len(buf),0)
        if not 0 < length < len(buf):
            raise OSError("Cannot resolve protected source handle")
        actual = Path(buf.value.removeprefix(chr(92)*2+"?"+chr(92)))
        if actual != target:
            raise OSError("Protected source handle differs from path")

    with ExitStack() as guards:
        # Prevent ancestor directory rename/delete while the source is bound.
        for directory in reversed(path.parents):
            if directory == Path(path.anchor):
                continue
            h = open_handle(directory,0x80,3,0x02000000 | 0x00200000)
            guards.callback(close,h)
            check_path(h,directory)
        h = open_handle(path,0x80000000,1,0x00200000 | 0x08000000)
        try:
            check_path(h,path)
            filesystem = ctypes.create_unicode_buffer(64)
            if not volume(h,None,0,None,None,None,filesystem,len(filesystem)) or filesystem.value != "NTFS":
                raise OSError("Source filesystem has no verified NTFS sharing semantics")
            fd = msvcrt.open_osfhandle(h,os.O_RDONLY | os.O_BINARY)
        except BaseException:
            close(h)
            raise
        try:
            f = os.fdopen(fd,"rb")
        except BaseException:
            os.close(fd)
            raise
        with f:
            yield _BoundSource(path,f)


@contextmanager
def source_identity_scope(path):
    """A single process invocation can reuse a digest only while its file is protected."""
    with ExitStack() as guards:
        bound = None
        if os.name == "nt":
            try:
                bound = guards.enter_context(_windows_bound_source(path))
            except (OSError,ValueError,AttributeError):
                pass
        token = _SOURCE_BINDING.set(bound)
        try:
            yield bound is not None
        finally:
            _SOURCE_BINDING.reset(token)


def bind_source_process(function):
    @wraps(function)
    def wrapped(media,*args,**kwargs):
        with source_identity_scope(media):
            return function(media,*args,**kwargs)
    return wrapped


def verify_protected_source(path):
    bound = _SOURCE_BINDING.get()
    if bound is not None and bound.matches(path):
        bound.verify()


def source_identity(path: Path) -> str:
    bound = _SOURCE_BINDING.get()
    if bound is not None and bound.matches(path):
        return bound.identity_digest()
    before = path.stat()
    digest = digest_file(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Source changed while it was being read")
    return "sha256:" + digest


@contextmanager
def staged_file(destination: Path):
    """Yield an adjacent staging path so a successful promotion is atomic."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=destination.parent, prefix=".staged-", suffix=destination.suffix)
    os.close(fd)
    temporary = Path(name)
    try:
        yield temporary
    finally:
        temporary.unlink(missing_ok=True)


def write_text(path: Path, value: str, *, exclusive: bool = False) -> None:
    with staged_file(path) as pending:
        pending.write_text(value, encoding="utf-8")
        if exclusive:
            promote_new(pending, path)
        else:
            pending.replace(path)


def promote_new(pending: Path, destination: Path) -> None:
    """Publish a complete artifact without ever replacing an existing name."""
    if os.name == "nt":
        # Windows rename is exclusive and works without hard link privileges.
        pending.rename(destination)
    else:
        os.link(pending, destination)


def write_json(path: Path, value: object, *, exclusive: bool = False) -> None:
    write_text(path, json_text(value), exclusive=exclusive)


@contextmanager
def artifact_lock(path: Path, *, timeout: float = 30):
    """Lock one artifact across processes. The OS releases locks on exit."""
    if os.name == "nt":
        import msvcrt

        def lock(handle):
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

        def unlock(handle):
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        def lock(handle):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def unlock(handle):
            fcntl.flock(handle, fcntl.LOCK_UN)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        deadline = time.monotonic() + timeout
        while True:
            try:
                lock(handle)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Another process is working on {path.stem}") from exc
                time.sleep(.1)
        try:
            yield
        finally:
            unlock(handle)
