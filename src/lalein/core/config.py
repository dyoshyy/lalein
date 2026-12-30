"""User config loaded from ~/.config/lalein/config.toml.

``update_config`` writes keys back (the settings window, ``laleinctl set``) without
rewriting the file: a top-level ``key = value`` line is replaced in place, a missing key is
added after the last top-level line (before the first ``[table]``), ``None`` removes the
line. Comments, other keys, unknown keys and tables are kept as they are. The result is
checked with ``tomllib`` before it atomically replaces the file.

``[confirm] allow`` (tool calls that run without a spoken question, see ``lalein.core.allowlist``)
is read by ``load_allow`` on every call and re-parsed only when the file changed, so an edit
applies at once; a bad value or file means no allow list, never a crash and never less asking.
``update_config_table`` writes a key inside a table.
"""

import json
import logging
import math
import os
import re
import shutil
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Literal, get_args

from lalein.core import allowlist, platform

log = logging.getLogger(__name__)

CONFIG_PATH = platform.config_dir() / "config.toml"
LEGACY_CONFIG_PATH = Path.home() / ".config" / "jarvis" / "config.toml"  # before the rename
DEFAULT_MODEL = "sonnet"
MODELS = ("sonnet", "opus", "haiku")  # what the settings window / control socket accept
DEFAULT_SPEED = 1.2  # VOICEVOX speedScale; a little faster than the engine's 1.0
SPEED_MIN = 0.8
SPEED_MAX = 2.0
DEFAULT_PITCH = 0.0  # VOICEVOX pitchScale; 0 is the engine's own voice, + is higher
PITCH_MIN = -0.15
PITCH_MAX = 0.15
DEFAULT_INTONATION = 1.0  # VOICEVOX intonationScale; 1 is the engine's own, < 1 flatter, > 1 livelier
INTONATION_MIN = 0.5
INTONATION_MAX = 1.5
Duplex = Literal["auto", "full", "half"]
DUPLEXES: tuple[str, ...] = get_args(Duplex)
STT_BACKENDS = ("whisper", "reazonspeech", "sensevoice")
DEFAULT_STT_BACKEND = "sensevoice"
LANGUAGES = ("ja", "en")  # the display language (lalein.core.i18n); speech follows the speaker


@dataclass(frozen=True)
class SttFilterConfig:
    """Deterministic gate on what the speech recognizer returns (``[stt_filter]`` in the toml).

    Defaults err on the side of keeping real speech: each metric cut-off sits well past what a
    clear utterance produces. Set a threshold to an extreme (``avg_logprob_min = -99``) to
    switch that one check off, or ``enabled = false`` for all of them."""

    enabled: bool = True
    # 1. stock phrases ("ありがとうございました", "ごめん"...) dropped when the whole utterance is at
    # most this many characters (punctuation and spaces not counted)
    phrase_max_chars: int = 24
    extra_phrases: tuple[str, ...] = ()
    # Stock phrases that are only ever noise ("ありがとうございました", "ごめん", ご視聴/チャンネル登録/
    # 字幕...) always go. Everyday words a person says to Lalein ("ありがとうございます",
    # "ごめんなさい", "すみません", "おやすみなさい") go only with weak evidence: no_speech_prob above
    # weak_no_speech_prob or avg_logprob below weak_avg_logprob (never when the backend gives no
    # metrics). strict_phrases = true drops those unconditionally too.
    strict_phrases: bool = False
    weak_no_speech_prob: float = 0.5
    weak_avg_logprob: float = -0.8
    # 2. Whisper segment metrics (omitted by a backend that has none: then never a reason to drop)
    no_speech_prob_max: float = 0.85  # above: every segment thought it was not speech
    avg_logprob_min: float = -1.5  # below: the model was guessing (Whisper's own cut is -1.0)
    compression_ratio_max: float = 2.4  # above: repeating itself (Whisper's own cut)
    # 3. audio: 32 ms frames louder than frame_rms_min (RMS, full scale 1.0) count as voiced
    frame_rms_min: float = 0.005
    min_voiced_s: float = 0.15
    # 4. while Lalein speaks and echo_tail_s after: a heard text that matches what it said
    # (similarity >= echo_similarity) is dropped, and avg_logprob must reach echo_avg_logprob_min.
    # Different words in the user's own voice are never dropped for speaking (barge-in stays).
    echo_guard: bool = True
    echo_tail_s: float = 1.5
    echo_similarity: float = 0.6
    echo_avg_logprob_min: float = -1.0
    # the stricter avg_logprob applies only when speaking covered at least this share of the
    # utterance (a long utterance that merely began over the tail of a reply is judged normally)
    echo_min_overlap: float = 0.5


def _stt_filter_config(data: dict[str, Any]) -> SttFilterConfig:
    """``[stt_filter]``: a value of the wrong type is warned about and replaced by the default."""
    table = data.get("stt_filter")
    if not isinstance(table, dict):
        return SttFilterConfig()
    default = SttFilterConfig()
    out: dict[str, Any] = {}
    for f in fields(SttFilterConfig):
        if f.name not in table:
            continue
        value, want = table[f.name], getattr(default, f.name)
        if f.name == "extra_phrases":
            good = isinstance(value, list) and all(isinstance(v, str) for v in value)
            value = tuple(value) if good else None
        elif isinstance(want, bool):
            good = isinstance(value, bool)
        else:
            good = isinstance(value, (int, float)) and not isinstance(value, bool)
            value = float(value) if good and isinstance(want, float) else value
            good = good and (isinstance(want, float) or isinstance(value, int))
        if value is None or not good:
            log.warning("config: stt_filter.%s %r is not valid; using %r", f.name, table[f.name], want)
            continue
        out[f.name] = value
    return SttFilterConfig(**out)


@dataclass
class Config:
    # None -> resolve 青山龍星 (ノーマル) at startup
    speaker_id: int | None = None
    # None -> follow the OS default input; else a PipeWire source name on Linux
    # ("zundamon_jarvis_aec_source" when echo cancellation is installed), a CoreAudio input
    # device name on a Mac, or a PortAudio device index
    mic_device: str | int | None = None
    # Claude model for the voice session; None (or "" in the toml) inherits the CLI default
    model: str | None = DEFAULT_MODEL
    # VOICEVOX speedScale, SPEED_MIN..SPEED_MAX
    speed: float = DEFAULT_SPEED
    # VOICEVOX pitchScale (PITCH_MIN..PITCH_MAX) and intonationScale (INTONATION_MIN..INTONATION_MAX)
    pitch: float = DEFAULT_PITCH
    intonation: float = DEFAULT_INTONATION
    # cwd of the Claude session (its CLAUDE.md / .claude/ settings load from here)
    workdir: Path = field(default_factory=Path.home)
    # optional knowledge base given to the session as an extra directory (its CLAUDE.md loads too)
    knowledge_dir: Path | None = None
    # "half": the mic is ignored while Lalein speaks (no barge-in), for a mic that hears
    # the speaker; "full": always listening; "auto": half only on a Mac playing through its
    # built-in speakers, full otherwise (always on Linux). Auto goes by the output PortAudio
    # saw when the daemon started: after switching outputs restart it, or set "half"
    duplex: Duplex = "auto"
    # display language of the windows, menus and setup: "ja" or "en"; None follows the OS
    # (what Lalein *says* follows the language you speak, not this)
    language: str | None = None
    stt_filter: SttFilterConfig = field(default_factory=SttFilterConfig)
    # speech recognizer: "sensevoice" (the default) or "reazonspeech", run by sherpa-onnx on the
    # CPU, or "whisper" (faster-whisper on CUDA or the CPU, mlx-whisper on a Mac: slower).
    # reazonspeech hears Japanese only and writes no punctuation; sensevoice is fixed to ja too
    stt_backend: str = DEFAULT_STT_BACKEND


def valid_speed(value: Any) -> float | None:
    """The speed as a float if it is a number in range, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or not SPEED_MIN - 1e-9 <= value <= SPEED_MAX + 1e-9:
        return None
    return round(value, 2)


def _valid_in_range(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or not low - 1e-9 <= value <= high + 1e-9:
        return None
    return round(value, 2)


def valid_pitch(value: Any) -> float | None:
    """The pitch as a float if it is a number in PITCH_MIN..PITCH_MAX, else None."""
    pitch = _valid_in_range(value, PITCH_MIN, PITCH_MAX)
    return None if pitch is None else pitch + 0.0  # no -0.0


def valid_intonation(value: Any) -> float | None:
    """The intonation as a float if it is a number in INTONATION_MIN..INTONATION_MAX, else None."""
    return _valid_in_range(value, INTONATION_MIN, INTONATION_MAX)


def valid_mic_device(value: Any) -> str | int | None:
    """A mic name (a PipeWire source on Linux, a CoreAudio input device on a Mac) or a
    PortAudio device index, else None (blank, wrong type)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        return value.strip() or None
    return None


def _dir_setting(data: dict[str, Any], key: str) -> Path | None:
    """An existing directory from ``key`` (``~`` expanded), else None (warned when set but bad)."""
    raw = data.get(key)
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        path = Path.home() / raw[2:] if raw.startswith("~/") else Path(raw)
        if raw == "~":
            path = Path.home()
        if path.is_dir():
            return path
    log.warning("config: %s %r is not an existing directory; ignoring it", key, raw)
    return None


def migrate_legacy_config(path: Path, legacy: Path | None = None) -> bool:
    """Copy the pre-rename config to ``path`` when only the old one exists. True if copied."""
    legacy = LEGACY_CONFIG_PATH if legacy is None else legacy
    if path.exists() or not legacy.is_file():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy, path)
    log.info("config: copied %s to %s", legacy, path)
    return True


def load_config(path: Path = CONFIG_PATH) -> Config:
    if path == CONFIG_PATH:
        migrate_legacy_config(path)
    if not path.exists():
        return Config()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    speed = valid_speed(data.get("speed", DEFAULT_SPEED))
    if speed is None:
        log.warning("config: speed %r is not a number in %g..%g; using %g",
                    data.get("speed"), SPEED_MIN, SPEED_MAX, DEFAULT_SPEED)
        speed = DEFAULT_SPEED
    pitch = valid_pitch(data.get("pitch", DEFAULT_PITCH))
    if pitch is None:
        log.warning("config: pitch %r is not a number in %g..%g; using %g",
                    data.get("pitch"), PITCH_MIN, PITCH_MAX, DEFAULT_PITCH)
        pitch = DEFAULT_PITCH
    intonation = valid_intonation(data.get("intonation", DEFAULT_INTONATION))
    if intonation is None:
        log.warning("config: intonation %r is not a number in %g..%g; using %g",
                    data.get("intonation"), INTONATION_MIN, INTONATION_MAX, DEFAULT_INTONATION)
        intonation = DEFAULT_INTONATION
    mic = valid_mic_device(data.get("mic_device"))
    if mic is None and "mic_device" in data:
        log.warning("config: mic_device %r is not a source name or device index; "
                    "following the OS default input", data["mic_device"])
    duplex = data.get("duplex", "auto")
    if duplex not in DUPLEXES:
        log.warning("config: duplex %r is not one of %s; using auto", duplex, "/".join(DUPLEXES))
        duplex = "auto"
    language = data.get("language") or None
    if language is not None and language not in LANGUAGES:
        log.warning("config: language %r is not one of %s; following the OS", language, "/".join(LANGUAGES))
        language = None
    stt_backend = data.get("stt_backend", DEFAULT_STT_BACKEND)
    if stt_backend not in STT_BACKENDS:
        log.warning("config: stt_backend %r is not one of %s; using %s",
                    stt_backend, "/".join(STT_BACKENDS), DEFAULT_STT_BACKEND)
        stt_backend = DEFAULT_STT_BACKEND
    return Config(
        speaker_id=data.get("speaker_id"),
        mic_device=mic,
        model=data.get("model", DEFAULT_MODEL) or None,
        speed=speed,
        pitch=pitch,
        intonation=intonation,
        workdir=_dir_setting(data, "workdir") or Path.home(),
        knowledge_dir=_dir_setting(data, "knowledge_dir"),
        duplex=duplex,
        language=language,
        stt_filter=_stt_filter_config(data),
        stt_backend=stt_backend,
    )


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"not a finite number: {value!r}")
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)  # a valid TOML basic string
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    raise TypeError(f"unsupported config value: {value!r}")


_TABLE = re.compile(r"^\s*\[")


def update_config(updates: dict[str, Any], path: Path = CONFIG_PATH) -> None:
    """Set (or, with None, remove) top-level keys, keeping the rest of the file as it is."""
    if path == CONFIG_PATH:
        migrate_legacy_config(path)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    tomllib.loads(text)  # a broken file is left alone (TOMLDecodeError is a ValueError)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    top = next((i for i, line in enumerate(lines) if _TABLE.match(line)), len(lines))
    for key, value in updates.items():
        pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
        at = next((i for i in range(top) if pattern.match(lines[i])), None)
        if value is None:
            if at is not None:
                del lines[at]
                top -= 1
            continue
        new = f"{key} = {_toml_value(value)}\n"
        if at is not None:
            lines[at] = new
            continue
        last = max((i for i in range(top) if lines[i].strip()), default=-1)
        lines.insert(last + 1, new)
        top += 1
    out = "".join(lines)
    data = tomllib.loads(out)
    for key, value in updates.items():
        if data.get(key) != value:
            raise ValueError(f"could not write {key} to {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(out, encoding="utf-8")
    os.replace(tmp, path)


_allow_cache: dict[Path, tuple[tuple[int, int], tuple[str, ...]]] = {}


def _parse_allow(path: Path) -> tuple[str, ...]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:  # a broken file asks more, it does not fail the daemon
        log.warning("config: cannot read the allow list from %s (%s); allowing nothing", path, e)
        return ()
    table = data.get("confirm")
    if table is None:
        return ()
    raw = table.get("allow") if isinstance(table, dict) else None
    if not isinstance(raw, list):
        log.warning("config: [confirm] allow must be a list of strings; allowing nothing")
        return ()
    kept = []
    for item in raw:
        why = "not a string" if not isinstance(item, str) else allowlist.problem(item)
        if why:
            log.warning("config: ignoring allow entry %r (%s)", item, why)
        else:
            kept.append(item)
    return tuple(kept)


def load_allow(path: Path = CONFIG_PATH) -> tuple[str, ...]:
    """The ``[confirm] allow`` patterns, () when there are none or the file cannot be used."""
    try:
        st = path.stat()
    except OSError:
        _allow_cache.pop(path, None)
        return ()
    sig = (st.st_mtime_ns, st.st_size)
    cached = _allow_cache.get(path)
    if cached is None or cached[0] != sig:
        cached = _allow_cache[path] = (sig, _parse_allow(path))
    return cached[1]


def update_config_table(table: str, key: str, value: list[str], path: Path = CONFIG_PATH) -> None:
    """Set ``key = value`` inside ``[table]`` (added at the end when missing), keeping the rest of the file."""
    if path == CONFIG_PATH:
        migrate_legacy_config(path)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    tomllib.loads(text)  # a broken file is left alone
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    new = f"{key} = {_toml_value(value)}\n"
    header = re.compile(rf"^\s*\[\s*{re.escape(table)}\s*\]\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\n"))), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("\n")
        lines += [f"[{table}]\n", new]
    else:
        end = next((i for i in range(start + 1, len(lines)) if _TABLE.match(lines[i])), len(lines))
        pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
        at = next((i for i in range(start + 1, end) if pattern.match(lines[i])), None)
        if at is None:
            last = max((i for i in range(start + 1, end) if lines[i].strip()), default=start)
            lines.insert(last + 1, new)
        else:
            stop = at  # a multi-line array runs until the lines parse on their own
            while stop < end:
                try:
                    tomllib.loads("".join(lines[at:stop + 1]))
                    break
                except ValueError:
                    stop += 1
            lines[at:stop + 1] = [new]
    out = "".join(lines)
    if tomllib.loads(out).get(table, {}).get(key) != value:
        raise ValueError(f"could not write {table}.{key} to {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(out, encoding="utf-8")
    os.replace(tmp, path)
