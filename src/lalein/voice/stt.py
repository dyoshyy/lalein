"""Local Japanese speech-to-text: mlx-whisper on Apple Silicon (Mac), faster-whisper on CUDA or
else the CPU (Linux and Windows).

Windows: the cuBLAS/cuDNN DLLs come from the ``nvidia-cublas-cu12`` / ``nvidia-cudnn-cu12`` wheels
(``site-packages/nvidia/*/bin``). CTranslate2 loads them by name at run time, so those
directories go on the DLL search path (``os.add_dll_directory``) and on PATH (a plain
``LoadLibrary``, and cuBLAS loading cuBLASLt, only search PATH) before ctranslate2 is imported.
CTranslate2's Windows wheel ships its own ``cudnn64_9.dll`` (9.10.2.21), which loads the cuDNN
sub-libraries from PATH and refuses ones of another version: pyproject pins ``nvidia-cudnn-cu12``
to that version on Windows. A PC without an NVIDIA GPU (no CUDA device), or one where CUDA
fails to run a first, silent transcription, gets the CPU with int8 weights and one thread per
physical core (about): slower, but it works.
"""

import ctypes
import glob
import logging
import os
import sys
import sysconfig
import types
from collections.abc import Callable, Iterable, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

FASTER_WHISPER_MODEL = "large-v3-turbo"
MLX_MODEL = "mlx-community/whisper-large-v3-turbo"
FASTER_WHISPER_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"  # what faster-whisper fetches


def _preload_cuda_libs() -> None:
    """Load pip-installed cuBLAS/cuDNN so LD_LIBRARY_PATH is not needed (Linux only)."""
    if sys.platform != "linux":
        return
    root = os.path.join(sysconfig.get_paths()["purelib"], "nvidia")
    for pkg, names in (
        ("cublas", ("libcublasLt.so.12", "libcublas.so.12")),
        ("cudnn", ("libcudnn.so.9",)),
    ):
        for name in names:
            for path in glob.glob(os.path.join(root, pkg, "lib", name)):
                try:
                    ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)
                except OSError as e:  # a PC without CUDA: speech recognition runs on the CPU
                    log.debug("cannot preload %s (%s)", path, e)


def cuda_dll_dirs(purelib: str) -> list[str]:
    """Windows: the existing ``bin`` directories of the pip-installed cuBLAS and cuDNN."""
    root = os.path.join(purelib, "nvidia")
    return [d for pkg in ("cublas", "cudnn") if os.path.isdir(d := os.path.join(root, pkg, "bin"))]


_DLL_DIRS: list[Any] = []  # add_dll_directory handles: the directory leaves the path when closed


def add_cuda_dll_dirs(purelib: str | None = None,
                      add_dll_directory: Callable[[str], Any] | None = None,
                      environ: MutableMapping[str, str] = os.environ) -> list[str]:
    """Windows: put the cuBLAS/cuDNN ``bin`` directories on the DLL search path and in front of
    PATH (once); returns the directories."""
    dirs = cuda_dll_dirs(purelib or sysconfig.get_paths()["purelib"])
    add = add_dll_directory or os.add_dll_directory  # type: ignore[attr-defined]
    path = environ.get("PATH", "")
    for d in dirs:
        try:
            _DLL_DIRS.append(add(d))
        except OSError:
            log.debug("add_dll_directory(%s) failed", d, exc_info=True)
    known = {p.lower() for p in path.split(os.pathsep) if p}
    new = [d for d in dirs if d.lower() not in known]
    if new:
        environ["PATH"] = os.pathsep.join(new + ([path] if path else []))
    return dirs


_preload_cuda_libs()
if sys.platform == "win32":
    add_cuda_dll_dirs()


_SEGMENT_KEYS = ("text", "no_speech_prob", "avg_logprob", "compression_ratio")


@dataclass(frozen=True)
class Transcription:
    """What the recognizer heard, with Whisper's own opinion of it (None: the backend has none)."""

    text: str
    no_speech_prob: float | None = None  # 1.0: it thinks nobody spoke
    avg_logprob: float | None = None  # mean token log-probability; lower = guessing
    compression_ratio: float | None = None  # high = repeating itself


def summarize_segments(segments: Iterable[Any]) -> Transcription:
    """One ``Transcription`` from Whisper segments (objects or dicts with ``text``, ``no_speech_prob``, ``avg_logprob``,
    ``compression_ratio``). It blames little: no-speech only if *every* segment says so (the
    minimum), the repetition of the worst segment, the mean log-probability."""
    segs = [types.SimpleNamespace(**{k: s.get(k) for k in _SEGMENT_KEYS}) if isinstance(s, dict) else s
            for s in segments]
    if not segs:
        return Transcription("", no_speech_prob=1.0)

    def values(name: str) -> list[float]:
        return [v for s in segs if isinstance(v := getattr(s, name, None), (int, float))]

    nsp, lp, cr = values("no_speech_prob"), values("avg_logprob"), values("compression_ratio")
    return Transcription(
        "".join(s.text for s in segs).strip(),
        no_speech_prob=min(nsp) if nsp else None,
        avg_logprob=sum(lp) / len(lp) if lp else None,
        compression_ratio=max(cr) if cr else None,
    )


class Transcriber:
    def __init__(
        self,
        model: str = FASTER_WHISPER_MODEL,
        device: str = "cuda",
        compute_type: str = "float16",
        cpu_threads: int = 0,
    ) -> None:
        from faster_whisper import WhisperModel

        self._model = WhisperModel(model, device=device, compute_type=compute_type,
                                   cpu_threads=cpu_threads)

    def transcribe_detailed(self, audio: np.ndarray) -> Transcription:
        """audio: 16 kHz mono float32."""
        segments, _ = self._model.transcribe(
            audio,
            language="ja",
            vad_filter=False,
            condition_on_previous_text=False,
        )
        return summarize_segments(segments)

    def transcribe(self, audio: np.ndarray) -> str:
        return self.transcribe_detailed(audio).text


class MlxTranscriber:
    def __init__(self, model: str = MLX_MODEL) -> None:
        import mlx_whisper

        self._mlx = mlx_whisper
        self._model = model
        self.transcribe(np.zeros(16000, np.float32))  # load/warm the model once

    def transcribe_detailed(self, audio: np.ndarray) -> Transcription:
        """audio: 16 kHz mono float32."""
        result = self._mlx.transcribe(
            np.asarray(audio, dtype=np.float32),
            path_or_hf_repo=self._model,
            language="ja",
            condition_on_previous_text=False,
        )
        t = summarize_segments(result.get("segments") or [])
        return Transcription(result["text"].strip(), t.no_speech_prob, t.avg_logprob, t.compression_ratio)

    def transcribe(self, audio: np.ndarray) -> str:
        return self.transcribe_detailed(audio).text


def _cuda_device_count() -> int:
    import ctranslate2

    return ctranslate2.get_cuda_device_count()


def cpu_threads(cpu_count: Callable[[], int | None] = os.cpu_count) -> int:
    """Threads for Whisper on the CPU: about one per physical core (half the logical CPUs), at
    least 4 (CTranslate2's own default) and at most 8 (more barely helps one short utterance)."""
    return min(8, max(4, (cpu_count() or 0) // 2))


def device_transcriber(factory: Callable[..., Any] = Transcriber,
                       cuda_device_count: Callable[[], int] = _cuda_device_count) -> Any:
    """Linux and Windows: CUDA (float16) when there is a CUDA device and it transcribes a second
    of silence (cuBLAS/cuDNN are loaded on the first run, not with the model), else the CPU."""
    try:
        count = cuda_device_count()
    except Exception as e:  # noqa: BLE001 -- no driver, a broken install: the CPU still works
        log.warning("cannot count CUDA devices (%s)", e)
        count = 0
    if count > 0:
        try:
            t = factory(device="cuda", compute_type="float16")
            t.transcribe(np.zeros(16000, np.float32))
            return t
        except Exception as e:  # noqa: BLE001 -- e.g. a cuBLAS/cuDNN library that will not load
            log.warning("speech recognition on CUDA failed (%s); using the CPU (int8)", e)
    else:
        log.info("no CUDA device; speech recognition runs on the CPU (int8)")
    return factory(device="cpu", compute_type="int8", cpu_threads=cpu_threads())


# sherpa-onnx backends (the optional ``sherpa`` extra): the Hugging Face repo and the int8 files.
SHERPA_MODELS: dict[str, dict[str, Any]] = {
    "reazonspeech": {  # ReazonSpeech k2 v2, Apache-2.0, Japanese only, no punctuation
        "repo": "reazon-research/reazonspeech-k2-v2",
        "files": {"encoder": "encoder-epoch-99-avg-1.int8.onnx",
                  "decoder": "decoder-epoch-99-avg-1.int8.onnx",
                  "joiner": "joiner-epoch-99-avg-1.int8.onnx", "tokens": "tokens.txt"},
        "pad": 0.5,  # without silence around the speech k2 can drop the start of the audio
    },
    "sensevoice": {  # SenseVoice-Small (FunASR model license), zh/en/ja/ko/yue, punctuation
        "repo": "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17",
        "files": {"model": "model.int8.onnx", "tokens": "tokens.txt"},
        "pad": 0.0,
    },
}
SHERPA_THREADS = 4


class SherpaTranscriber:
    """ReazonSpeech k2 or SenseVoice through sherpa-onnx (CPU, int8). On silence and noise they
    returned 1 to 5 characters in tests (SenseVoice always the same one), not a stock phrase."""

    def __init__(self, backend: str) -> None:
        import sherpa_onnx
        from huggingface_hub import hf_hub_download

        spec = SHERPA_MODELS[backend]
        path = {k: hf_hub_download(spec["repo"], f) for k, f in spec["files"].items()}
        if backend == "reazonspeech":
            self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=path["encoder"], decoder=path["decoder"], joiner=path["joiner"],
                tokens=path["tokens"], num_threads=SHERPA_THREADS, sample_rate=16000,
                decoding_method="greedy_search")
        else:
            self._rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=path["model"], tokens=path["tokens"], num_threads=SHERPA_THREADS,
                use_itn=True, language="ja")
        self._pad = np.zeros(int(spec["pad"] * 16000), np.float32)
        self.transcribe(np.zeros(16000, np.float32))  # warm up

    def transcribe_detailed(self, audio: np.ndarray) -> Transcription:
        """audio: 16 kHz mono float32. sherpa-onnx gives no confidence, so every metric is None
        and the filter's metric checks pass; its phrase, voiced-time and echo checks still apply."""
        audio = np.concatenate([self._pad, np.asarray(audio, dtype=np.float32), self._pad])
        stream = self._rec.create_stream()
        stream.accept_waveform(16000, audio)
        self._rec.decode_stream(stream)
        return Transcription(stream.result.text.strip())

    def transcribe(self, audio: np.ndarray) -> str:
        return self.transcribe_detailed(audio).text


def fetch_missing_model(backend: str, run: Callable[..., Any] | None = None,
                        cached: Callable[[str], bool] | None = None) -> bool:
    """Fetch ``backend``'s model when it is not in the cache yet; True when it is there after.
    An install updated from 0.7 (Whisper was the default) has no SenseVoice model, and the
    Linux unit sets ``HF_HUB_OFFLINE=1``, which huggingface_hub reads once at import: so the
    download runs in a child Python without it. No network (at login, say): False, and the
    caller falls back to Whisper until the next start."""
    import subprocess

    def in_cache(b: str) -> bool:
        try:
            download_model(local_only=True, backend=b)
            return True
        except Exception:  # noqa: BLE001 -- not cached (LocalEntryNotFoundError) or no hub
            return False

    is_cached = cached or in_cache
    if is_cached(backend):
        return True
    log.info("the %s model is not downloaded yet; fetching it", backend)
    env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")}
    code = f"from lalein.voice.stt import download_model; download_model(backend={backend!r})"
    try:
        r = (run or subprocess.run)([sys.executable, "-c", code], env=env, capture_output=True,
                                    text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        log.error("fetching the %s model failed (%s)", backend, e)
        return False
    if r.returncode != 0:
        log.error("fetching the %s model failed: %s", backend, (r.stderr or "").strip()[-500:])
        return False
    return is_cached(backend)


def make_transcriber(system: str | None = None, backend: str = "sensevoice"):
    """The recognizer for ``backend``: a sherpa-onnx one (``sensevoice``, the default, or
    ``reazonspeech``), or Whisper, which is also what a sherpa model that will not load falls
    back to. A sherpa model that is not downloaded yet is fetched first (``fetch_missing_model``)."""
    from lalein.core.platform import system as _system

    if backend in SHERPA_MODELS:
        try:
            if not fetch_missing_model(backend):
                raise RuntimeError("its model is not downloaded (no network?)")
            return SherpaTranscriber(backend)
        except ImportError:
            log.error("stt_backend %r needs sherpa-onnx (reinstall lalein); using Whisper", backend)
        except Exception as e:  # noqa: BLE001 -- offline, a bad download: Whisper still works
            log.error("stt_backend %r failed to load (%s); using Whisper", backend, e)
    sys_ = system or _system()
    if sys_ == "mac":
        return MlxTranscriber()
    return device_transcriber()


# What faster_whisper.utils.download_model fetches of FASTER_WHISPER_REPO (its allow_patterns):
# fetching the same files ourselves fills the cache WhisperModel(FASTER_WHISPER_MODEL) reads.
FASTER_WHISPER_FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json",
                        "vocabulary.*")


class _NullFile:
    def write(self, _s: str) -> None:
        pass

    def flush(self) -> None:
        pass


def byte_progress_tqdm(report) -> type:
    """A ``tqdm_class`` for ``snapshot_download`` that draws nothing and calls ``report`` with
    the bytes so far. huggingface_hub (1.x and later) makes its byte bars (unit "B": bytes
    received and bytes written, totals grown as each file starts) and a file-count bar from
    this class and updates them from its worker threads; the furthest byte bar is reported.
    An older hub that only counts files with it reports nothing (the page shows "in progress")."""
    import threading

    from tqdm.std import tqdm

    lock = threading.Lock()
    bars: list = []

    class _Bytes(tqdm):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kw) -> None:
            kw.pop("name", None)
            kw["disable"] = False
            kw["file"] = _NullFile()
            super().__init__(*args, **kw)
            if self.unit == "B":
                with lock:
                    bars.append(self)

        def update(self, n: float | None = 1) -> bool | None:
            out = super().update(n)
            if self.unit == "B":
                with lock:
                    total = max((int(b.total or 0) for b in bars), default=0)
                    done = max((int(b.n) for b in bars), default=0)
                report(min(done, total) if total else done, total or None)
            return out

    return _Bytes


def download_model(system: str | None = None, *, progress=None, local_only: bool = False,
                   backend: str | None = None) -> str:
    """Fetch the speech model of ``backend`` (None: the one in config.toml) into the Hugging Face
    cache (no GPU, nothing loaded); returns its path.

    ``progress(done, total)`` gets the bytes of the whole model as they arrive (the setup page's
    bar; total None until the sizes are known). ``local_only`` only looks in the cache: it
    returns the path when the model is completely there and raises otherwise (the "is it there
    already" check, no network)."""
    from huggingface_hub import snapshot_download

    from lalein.core.platform import system as _system

    kw: dict = {"local_files_only": local_only}
    if progress is not None:
        kw["tqdm_class"] = byte_progress_tqdm(progress)
    if backend is None:
        from lalein.core.config import load_config

        backend = load_config().stt_backend
    if backend in SHERPA_MODELS:  # the files SherpaTranscriber asks hf_hub_download for
        spec = SHERPA_MODELS[backend]
        return snapshot_download(spec["repo"], allow_patterns=list(spec["files"].values()), **kw)
    if (system or _system()) == "mac":
        return snapshot_download(MLX_MODEL, **kw)  # what mlx_whisper loads (the whole repo)
    return snapshot_download(FASTER_WHISPER_REPO, allow_patterns=list(FASTER_WHISPER_FILES), **kw)


def model_cache_dir(system: str | None = None) -> Path:
    """Where ``download_model`` puts the model (the Hugging Face hub cache layout)."""
    from lalein.core.platform import system as _system

    env = os.environ
    hub = (Path(env["HF_HUB_CACHE"]) if env.get("HF_HUB_CACHE")
           else Path(env["HF_HOME"]) / "hub" if env.get("HF_HOME")
           else Path.home() / ".cache" / "huggingface" / "hub")
    repo = MLX_MODEL if (system or _system()) == "mac" else FASTER_WHISPER_REPO
    return hub / ("models--" + repo.replace("/", "--"))
