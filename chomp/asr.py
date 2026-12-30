"""Bounded local transcription on the same selected-track clock as FFmpeg."""
from __future__ import annotations

from functools import cached_property, lru_cache
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import os
import sys

from .artifacts import artifact_key, artifact_lock, digest_file, write_json
from .media import decode_audio_window
from .signals import read_transcript

_CHUNK_MS = 8 * 60 * 1000
_OVERLAP_MS = 2000
_SCHEMA = "source-clock-asr/2"

# Official llama.cpp b13099 CUDA 12.4 companion and NVIDIA CUDA12 cuDNN
# 9.10.2.21 Windows wheel, pinned and verified at project-local installation.
_GPU_RUNTIME_ROOT = Path(__file__).resolve().parents[1]/"outputs"/"gpu-runtime"
_GPU_DLLS = {
    "llama/b13099/bin": {
        "cublas64_12.dll": "e40202fe4223c1cd2d2dce7beec59e1ed61c7801bd827309183be9b50e358f4c",
        "cublasLt64_12.dll": "2a896460bef60ed57ef32b0875812f355a6984e671d638bb632f5e8c1d7a831f",
        "cudart64_12.dll": "d28e42265da7462162a54da6b7a99ea4fa2caf8139d862bb500db875d0b32dfc",
    },
    "asr/cudnn-9.10.2.21/nvidia/cudnn/bin": {
        "cudnn64_9.dll": "9edbcdff73b0af070eb160b2ce66e59feca04aa017351d8eedcc5e8e149967d2",
        "cudnn_adv64_9.dll": "f202e8ff36209ac4292fe2ef79d4539487495b3b948f0c978cc63298f43a1850",
        "cudnn_cnn64_9.dll": "3f03dec3b81f137f049e1d1c06ff469248eef54ff9424b3b9045fc0f69559d1a",
        "cudnn_engines_precompiled64_9.dll": "ebc2c1f74366b029a4350f7f9a3b109ccd5aa9b4ae02527950793dd29f7b74fb",
        "cudnn_engines_runtime_compiled64_9.dll": "93ab6351ca0f2b6ca842f83d284e56c427525778c14657229801a13cf8121bd8",
        "cudnn_graph64_9.dll": "a933efeb280a3252297f92d79f7e83003bcbc6f665872d11645d1dbbab9cb598",
        "cudnn_heuristic64_9.dll": "458175f12771a35de0ea39c04250d727c2424d42a7ffe0bc987ae81204748fba",
        "cudnn_ops64_9.dll": "851d8f4191a24b322b0be738d191a3159455f0da4db47a19f5cc7ad6e55edf61",
    },
}


def _project_cuda_enabled():
    return sys.platform == "win32" and os.getenv("CHOMP_ASR_GPU_RUNTIME") == "1"


@lru_cache(maxsize=1)
def _register_project_cuda():
    """Verify all pinned components, then register only their in-project dirs.

    Handles retained by this cache keep the secure directories active for the
    worker process. The PATH prefix is process-local for cuDNN's lazy loader;
    no user/system PATH or untrusted caller-supplied directories are changed.
    """
    root = _GPU_RUNTIME_ROOT.resolve()
    if root != _GPU_RUNTIME_ROOT:
        raise ValueError("Project-local GPU runtime root was redirected")
    dirs = []
    for relative, files in _GPU_DLLS.items():
        folder = root / relative
        if folder.resolve() != folder or not folder.is_dir():
            raise ValueError(f"Missing or redirected GPU runtime directory: {relative}")
        for name, expected in files.items():
            dll = folder/name
            if dll.resolve() != dll or not dll.is_file() or digest_file(dll) != expected:
                raise ValueError(f"Missing or checksum-mismatched GPU runtime component: {name}")
        dirs.append(str(folder))
    handles = []
    try:
        for folder in dirs:
            handles.append(os.add_dll_directory(folder))
    except BaseException:
        for handle in handles:
            handle.close()
        raise
    old = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join([*dirs,old])
    return tuple(handles)


def _win_library_available(name):
    """Use Python's secure default DLL search, including registered directories.

    Do not fall back to bare legacy PATH/current-directory loading. A runtime
    available only through untrusted search locations must be configured in
    a vetted process-local DLL directory before CUDA is enabled.
    """
    from ctypes import WinDLL
    try:
        WinDLL(name)
        return True
    except OSError:
        return False


def _cuda_blocker():
    """Reject known-unusable CUDA requests before assigning the ASR cache key.

    Device enumeration and supported types do not exercise the cuBLAS kernels.
    Passing this check is not proof of GPU inference; existing execution-time
    fallback paths must still handle later failures.
    """
    try:
        if _project_cuda_enabled():
            _register_project_cuda()
        import ctranslate2 as ct
        if not ct.get_cuda_device_count():
            return "CTranslate2 detected no CUDA device"
        if "float16" not in ct.get_supported_compute_types("cuda"):
            return "CTranslate2 CUDA float16 is unavailable"
        # faster-whisper's documented CTranslate2 4.5+ runtime requires CUDA 12.
        # Do not assume the same library ABI for unknown or older major versions.
        if sys.platform == "win32":
            try:
                major, minor = map(int, ct.__version__.split(".")[:2])
            except (ValueError, AttributeError):
                major, minor = 0, 0
            if major == 4 and minor >= 5:
                for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
                    if not _win_library_available(dll):
                        return f"Required CUDA library {dll} is not found or cannot be loaded"
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError) as exc:
        return f"CTranslate2 CUDA preflight failed: {exc}"
    return None


class LocalTranscriber:
    def __init__(self, model: str = "small", device: str = "cpu", language: str | None = None,
                 *, quiet_gain: bool = False):
        self.model = model
        self.requested_device = device
        self.language = language
        self.quiet_gain = quiet_gain
        self.last_cache_hit = False

    @cached_property
    def fallback_reason(self):
        return _cuda_blocker() if self.requested_device == "cuda" else None

    @cached_property
    def device(self):
        return "cpu" if self.fallback_reason else self.requested_device

    @cached_property
    def cpu_threads(self):
        """Optional process-local CPU budget; leave stock auto mode unchanged."""
        if self.device != "cpu":
            return 0
        raw = os.getenv("CHOMP_ASR_CPU_THREADS")
        if not raw:
            return 0
        maximum = min(64,os.cpu_count() or 1)
        if not (raw.isascii() and raw.isdecimal() and len(raw) <= 2 and 1 <= int(raw) <= maximum):
            raise ValueError(f"CHOMP_ASR_CPU_THREADS must be an integer from 1 to {maximum}")
        return int(raw)

    @cached_property
    def model_path(self) -> Path:
        # Register a verified CUDA runtime before faster-whisper imports CT2.
        _ = self.device
        try:
            from faster_whisper.utils import download_model
        except ImportError as exc:
            raise RuntimeError("Install chomp-chomp[asr] or provide --transcript") from exc
        if Path(self.model).is_dir():
            return Path(self.model).resolve()
        try:
            return Path(download_model(self.model, local_files_only=True)).resolve()
        except (ValueError, OSError) as exc:
            raise RuntimeError(
                f"Local Whisper model {self.model!r} is unavailable. Supply a cached model or --transcript."
            ) from exc

    @cached_property
    def fingerprint(self) -> dict:
        versions = {}
        for name in ("faster-whisper", "ctranslate2"):
            try:
                versions[name] = version(name)
            except PackageNotFoundError:
                versions[name] = None
        files = {}
        for name in ("model.bin", "config.json", "tokenizer.json", "preprocessor_config.json",
                     "vocabulary.json", "vocabulary.txt"):
            path = self.model_path / name
            if path.is_file():
                files[name] = digest_file(path)
        return {"model": self.model, "weights": files, "device": self.device,
                "language": self.language, "versions": versions, "schema": _SCHEMA,
                **({"requested_device": self.requested_device, "fallback_reason": self.fallback_reason}
                   if self.fallback_reason else {}),
                **({"cpu_threads": self.cpu_threads} if self.cpu_threads else {}),
                **({"gpu_runtime": {"cuda_companion": "llama.cpp-b13099-CUDA12.4",
                                    "cudnn": "9.10.2.21",
                                    "dll_sha256": _GPU_DLLS}}
                   if self.device == "cuda" and _project_cuda_enabled() else {}),
                **({"gain": "quiet-local/1"} if self.quiet_gain else {})}

    @cached_property
    def engine(self):
        _ = self.device
        from faster_whisper import WhisperModel

        local_path = self.model_path
        if not (local_path / "tokenizer.json").is_file():
            raise RuntimeError("Local Whisper model directory must include tokenizer.json")
        return WhisperModel(str(local_path), device=self.device, local_files_only=True,
                            compute_type="int8" if self.device == "cpu" else "float16",
                            **({"cpu_threads": self.cpu_threads} if self.cpu_threads else {}))

    def release_idle_cuda_engine(self) -> dict:
        """Release resident model weights after a completed, fully drained ASR phase.

        No engine is created on a cache hit or empty audio. Keep effective
        device, model fingerprint, cache status and the transcriber itself.
        A later explicit transcription can lazily instantiate a new engine.
        This is a model unload, not a claim that CUDA context memory is zero.
        """
        engine = self.__dict__.get("engine")
        if engine is None:
            return {"state": "not_loaded"}
        if self.device != "cuda":
            return {"state": "not_cuda"}
        try:
            model = engine.model
            if model.device != "cuda":
                return {"state": "not_cuda"}
            if model.num_active_batches or model.num_queued_batches:
                return {"state": "busy"}
            loaded = model.model_is_loaded
            if loaded:
                model.unload_model(to_cpu=False)
            if model.model_is_loaded:
                return {"state": "unload_failed", "reason": "CT2 still reports loaded weights"}
            self.__dict__.pop("engine", None)
            return {"state": "unloaded" if loaded else "already_unloaded"}
        except InterruptedError:
            raise
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            # Do not discard a valid transcript or trigger an unrelated ASR
            # fallback solely because the optional memory release failed.
            return {"state": "unload_failed", "reason": str(exc)[:200]}

    def transcribe(self, media: Path, start_ms: int, end_ms: int, audio_stream: int, *, words: bool) -> list[dict]:
        rows = []
        for core_start in range(start_ms, end_ms, _CHUNK_MS):
            core_end = min(end_ms, core_start + _CHUNK_MS)
            begin = max(start_ms, core_start - _OVERLAP_MS)
            finish = min(end_ms, core_end + _OVERLAP_MS)
            raw = decode_audio_window(media, begin, finish, audio_stream=audio_stream)
            for row in self.transcribe_pcm(raw, start_ms=begin, words=words):
                midpoint = (row["start_ms"] + row["end_ms"]) // 2
                if not core_start <= midpoint < core_end:
                    continue
                if rows and row["text"] == rows[-1]["text"] and row["start_ms"] < rows[-1]["end_ms"]:
                    continue
                rows.append(row)
        return rows

    def transcribe_pcm(self, raw: bytes, *, start_ms: int, words: bool) -> list[dict]:
        """Recognize selected-track 16 kHz PCM, offset on the caller's source clock."""
        import numpy as np

        rows = []
        begin = start_ms
        finish = begin + len(raw) // 32
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        if not samples.size or not np.any(np.abs(samples) > .0001):
            return []
        if self.quiet_gain:
            # Boost quiet PCM for recognition while keeping the original recording and its clock.
            size = 16_000
            prior_gain = 1.0
            for start in range(0, samples.size, size):
                block = samples[start:start + size]
                peak = float(np.max(np.abs(block)))
                gain = min(8.0, max(1.0, .18 / max(peak, .003))) if peak >= .003 else 1.0
                ramp = min(400, block.size)
                # Limit the ramp at a sudden transient following a quiet block.
                block[:ramp] *= np.linspace(min(prior_gain, gain), gain, ramp, dtype=np.float32)
                block[ramp:] *= gain
                prior_gain = gain
        segments, _ = self.engine.transcribe(samples, vad_filter=True, beam_size=3,
                                             language=self.language, word_timestamps=words,
                                             condition_on_previous_text=False)
        for segment in segments:
            left = max(begin, begin + round(segment.start * 1000))
            right = min(finish, begin + round(segment.end * 1000))
            if right <= left or not segment.text.strip():
                continue
            row = {"start_ms": left, "end_ms": right, "text": segment.text.strip()}
            if words and segment.words:
                timed_words = []
                for token in segment.words:
                    text = token.word.strip()
                    if not text or token.start is None or token.end is None:
                        continue
                    word_start = max(left, begin + round(token.start * 1000))
                    word_end = min(right, begin + round(token.end * 1000))
                    if word_end > word_start:
                        timed_words.append({"start_ms": word_start, "end_ms": word_end,
                                            "text": text, "confidence": token.probability})
                if timed_words and "".join(w["text"] for w in timed_words).replace(" ", "") == row["text"].replace(" ", ""):
                    row["words"] = timed_words
            rows.append(row)
        return rows

    def cached(self, cache: Path, media: Path, source_id: str, duration_ms: int, audio_stream: int,
               *, start_ms: int = 0, end_ms: int | None = None, words: bool = False, progress=None):
        end_ms = duration_ms if end_ms is None else end_ms
        provenance = {"source_id": source_id, "audio_stream": audio_stream, "range_ms": [start_ms, end_ms],
                      "word_timestamps": words,
                      # A failed GPU request runs the same CPU implementation;
                      # keep route diagnostics in the job fingerprint, not the
                      # transcript key, so existing CPU sections can be reused.
                      "asr": {k: v for k, v in self.fingerprint.items()
                              if k not in {"requested_device", "fallback_reason"}}}
        # Persist bounded, overlapping speech windows independently so an interrupted
        # long VOD resumes with its last unfinished section. Keep the original audio clock.
        if end_ms-start_ms > _CHUNK_MS:
            provenance["window_ms"] = _CHUNK_MS//2
            provenance["overlap_ms"] = _OVERLAP_MS
        key = artifact_key(provenance)
        path = cache / "transcripts" / (key + ".json")
        with artifact_lock(cache / "locks" / (key + ".lock"), timeout=600):
            self.last_cache_hit = path.is_file()
            if not self.last_cache_hit:
                if "window_ms" in provenance:
                    segments = self._resume(cache, media, duration_ms, provenance, progress)
                    self.last_cache_hit = False
                else:
                    segments = self.transcribe(media, start_ms, end_ms, audio_stream, words=words)
                write_json(path, {"provenance": provenance, "segments": segments})
            return read_transcript(path, duration_ms), path


    def _resume(self, cache, media, duration_ms, provenance, progress):
        start, end = provenance["range_ms"]
        size = provenance["window_ms"]
        merged = []
        for left in range(start,end,size):
            right = min(left+size,end)
            interval = [max(start,left-_OVERLAP_MS),min(end,right+_OVERLAP_MS)]
            _, path = self.cached(cache,media,provenance["source_id"],duration_ms,
                                  provenance["audio_stream"],start_ms=interval[0],end_ms=interval[1],
                                  words=provenance["word_timestamps"])
            chunk = json.loads(path.read_text(encoding="utf-8"))
            expected = {k:v for k,v in provenance.items() if k not in ("window_ms","overlap_ms")}
            if chunk["provenance"] != dict(expected,range_ms=interval):
                raise ValueError("Cached transcript section belongs to a different source or range")
            for row in chunk["segments"]:
                if not left <= (row["start_ms"]+row["end_ms"])//2 < right:
                    continue
                if merged and row["start_ms"] < merged[-1]["end_ms"] and row["text"] == merged[-1]["text"]:
                    continue
                merged.append(row)
            if progress is not None:
                progress(right - start, end - start)
        return merged
