"""Deterministic gate on a transcript: drop what the recognizer made up.

Whisper invents stock phrases ("ありがとうございました", "ごめん") from silence, noise and the speaker's
own voice coming back into the mic. ``SttFilter.reject`` says why a transcript should be thrown
away (None: keep it), from four independent checks, each switchable in ``SttFilterConfig``:

1. phrase: a short utterance that is only a known stock phrase;
2. metrics: Whisper's ``no_speech_prob`` / ``avg_logprob`` / ``compression_ratio``;
3. audio: too little voiced signal (RMS of 32 ms frames);
4. echo: while Lalein speaks and shortly after (``SpeechTracker``), text that matches what it
   said, or low-confidence text. Different, confident words pass: barge-in stays possible.
"""

import difflib
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np

from lalein.core.config import SttFilterConfig
from lalein.voice.stt import Transcription
from lalein.voice.text import HALLUCINATION_PHRASES, _strip_punct

SAMPLE_RATE = 16000
FRAME = 512  # 32 ms, as in the endpointer

# Always noise: the text.py list (ご視聴/チャンネル登録/字幕...) plus the two seen in this
# assistant's own logs as hallucinations on silence and echo.
STOCK_PHRASES = HALLUCINATION_PHRASES | {"ありがとうございました", "ごめん"}
# Everyday words that are real speech when said to Lalein: dropped only with weak evidence
# (``SttFilterConfig.weak_*``) or with ``strict_phrases``.
EVERYDAY_PHRASES = frozenset({"ありがとうございます", "ごめんなさい", "すみません", "おやすみなさい"})

_ECHO_MIN_CHARS = 5  # a shorter heard text ("止めて", "待って") is a command, not an echo
_ECHO_MIN_SHARE = 0.5  # and a slice of a sentence counts only when it is this much of it
_RECENT = 8  # spoken sentences remembered


class SpeechTracker:
    """When Lalein was speaking, and what it said (fed by the speak path). Thread-safe: the
    filter reads it on a worker thread while the event loop writes."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._depth = 0  # overlapping speak calls: speaking until the last one ends
        self._since = 0.0
        self._spans: deque[tuple[float, float]] = deque(maxlen=_RECENT)  # closed spans
        self._texts: deque[str] = deque(maxlen=_RECENT)

    def started(self, text: str) -> None:
        with self._lock:
            if self._depth == 0:
                self._since = self._clock()
            self._depth += 1
            self._texts.append(text)

    def ended(self) -> None:
        with self._lock:
            if self._depth == 0:
                return
            self._depth -= 1
            if self._depth == 0:
                self._spans.append((self._since, self._clock()))

    def _spans_now(self) -> list[tuple[float, float | None]]:
        with self._lock:
            spans: list[tuple[float, float | None]] = list(self._spans)
            if self._depth:
                spans.append((self._since, None))
            return spans

    def active_since(self, t: float, tail_s: float) -> bool:
        """Was it speaking at any time from ``t`` until now, or within ``tail_s`` before ``t``?"""
        return any(end is None or end + tail_s > t for _, end in self._spans_now())

    def overlap_s(self, t: float, tail_s: float) -> float:
        """Seconds of ``[t, now]`` it was speaking or within ``tail_s`` after."""
        now = self._clock()
        covered = 0.0
        last = t
        for start, end in sorted(self._spans_now(), key=lambda span: span[0]):
            lo = max(start, last)
            hi = min(now if end is None else end + tail_s, now)
            if hi > lo:
                covered += hi - lo
                last = hi
        return covered

    @property
    def recent_texts(self) -> list[str]:
        with self._lock:
            return list(self._texts)


def _voiced_frames(audio: np.ndarray, rms_min: float) -> int:
    n = len(audio) // FRAME + (1 if len(audio) % FRAME else 0)
    count = 0
    for i in range(n):
        chunk = audio[i * FRAME : (i + 1) * FRAME]
        if float(np.sqrt(np.mean(np.square(chunk, dtype=np.float64)))) >= rms_min:
            count += 1
    return count


def _similar(heard: str, spoken: str) -> float:
    if len(heard) < _ECHO_MIN_CHARS:
        return 0.0
    if heard in spoken and len(heard) >= _ECHO_MIN_SHARE * len(spoken):
        return 1.0
    return difflib.SequenceMatcher(None, heard, spoken).ratio()


class SttFilter:
    def __init__(self, config: SttFilterConfig, tracker: SpeechTracker,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._cfg = config
        self._tracker = tracker
        self._clock = clock
        self._phrases = frozenset(_strip_punct(p) for p in config.extra_phrases) | STOCK_PHRASES
        self._everyday = frozenset() if config.strict_phrases else EVERYDAY_PHRASES
        if config.strict_phrases:
            self._phrases |= EVERYDAY_PHRASES

    def reject(self, audio: Any, result: Transcription) -> str | None:
        c = self._cfg
        if not c.enabled:
            return None
        core = _strip_punct(result.text)
        if not core:
            return None
        if len(core) <= c.phrase_max_chars and (
                core in self._phrases or (core in self._everyday and self._weak(result))):
            return "phrase"
        if isinstance(audio, np.ndarray) and audio.size:
            voiced = _voiced_frames(audio, c.frame_rms_min)
            if voiced == 0:
                return "too_quiet"
            if voiced * FRAME / SAMPLE_RATE < c.min_voiced_s:
                return "too_short"
        if result.no_speech_prob is not None and result.no_speech_prob > c.no_speech_prob_max:
            return "no_speech"
        if result.avg_logprob is not None and result.avg_logprob < c.avg_logprob_min:
            return "low_confidence"
        if result.compression_ratio is not None and result.compression_ratio > c.compression_ratio_max:
            return "repetition"
        if c.echo_guard:
            seconds = len(audio) / SAMPLE_RATE if isinstance(audio, np.ndarray) else 0.0
            start = self._clock() - seconds
            if self._tracker.active_since(start, c.echo_tail_s):
                if (result.avg_logprob is not None and result.avg_logprob < c.echo_avg_logprob_min
                        and self._tracker.overlap_s(start, c.echo_tail_s) >= c.echo_min_overlap * seconds):
                    return "echo_low_confidence"
                if self._echo(core):
                    return "echo"
        return None

    def _weak(self, r: Transcription) -> bool:
        c = self._cfg
        return ((r.no_speech_prob is not None and r.no_speech_prob > c.weak_no_speech_prob)
                or (r.avg_logprob is not None and r.avg_logprob < c.weak_avg_logprob))

    def _echo(self, core: str) -> bool:
        texts = [_strip_punct(t) for t in self._tracker.recent_texts]
        candidates = [*texts, "".join(texts)]
        return any(t and _similar(core, t) >= self._cfg.echo_similarity for t in candidates)


def filtered_transcribe(transcriber: Any, filt: SttFilter,
                        on_drop: Callable[[str], None] = lambda why: None) -> Callable[[Any], str]:
    """A ``transcribe(audio) -> str`` that returns "" for what ``filt`` rejects (the rest of the
    pipeline already treats "" as nothing heard). A transcriber without metrics still works."""

    def run(audio: Any) -> str:
        detailed = getattr(transcriber, "transcribe_detailed", None)
        result = detailed(audio) if detailed else Transcription(transcriber.transcribe(audio))
        why = filt.reject(audio, result)
        if why is not None:
            on_drop(why)
            return ""
        return result.text

    return run


def tracked_speak(speak: Callable[[str], Awaitable[bool]],
                  tracker: SpeechTracker) -> Callable[[str], Awaitable[bool]]:
    async def wrapped(text: str) -> bool:
        tracker.started(text)
        try:
            return await speak(text)
        finally:
            tracker.ended()

    return wrapped
