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
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np

from lalein.core.config import SttFilterConfig
from lalein.voice.stt import Transcription
from lalein.voice.text import _strip_punct

SAMPLE_RATE = 16000
FRAME = 512  # 32 ms, as in the endpointer

# Short stock phrases Whisper emits from silence and noise (the habit its training subtitles left),
# plus the ones seen in this assistant's own logs ("ありがとうございました", "ごめん").
STOCK_PHRASES = frozenset({
    "ありがとうございました", "ありがとうございます", "ごめん", "ごめんなさい", "すみません",
    "ご視聴ありがとうございました", "ご視聴ありがとうございます",
    "チャンネル登録よろしくお願いします", "チャンネル登録お願いします",
    "ご清聴ありがとうございました", "最後までご視聴いただきありがとうございました",
    "最後までご視聴いただきありがとうございます", "高評価とチャンネル登録お願いします",
    "字幕は自動生成されています", "字幕視聴ありがとうございました",
    "またお会いしましょう", "次の動画でお会いしましょう", "おやすみなさい",
})
# "おやすみなさい" is real speech when said to Lalein, so it only counts with weak evidence: see
# SttFilter._weak.
_NEEDS_WEAK_EVIDENCE = frozenset({"おやすみなさい", "すみません"})

_ECHO_MIN_CHARS = 3  # a shorter match ("はい") is a coincidence, not an echo
_RECENT = 8  # spoken sentences remembered


class SpeechTracker:
    """When Lalein was speaking, and what it said (fed by the speak path)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._open: float | None = None
        self._spans: deque[tuple[float, float | None]] = deque(maxlen=_RECENT)
        self._texts: deque[str] = deque(maxlen=_RECENT)

    def started(self, text: str) -> None:
        if self._open is not None:
            self.ended()
        now = self._clock()
        self._open = now
        self._spans.append((now, None))
        self._texts.append(text)

    def ended(self) -> None:
        if self._open is None:
            return
        self._spans[-1] = (self._open, self._clock())
        self._open = None

    def active_since(self, t: float, tail_s: float) -> bool:
        """Was it speaking at any time from ``t`` until now, or within ``tail_s`` before ``t``?"""
        return any(end is None or end + tail_s > t for _, end in self._spans)

    @property
    def recent_texts(self) -> list[str]:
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
    if len(heard) >= _ECHO_MIN_CHARS and heard in spoken:
        return 1.0
    return difflib.SequenceMatcher(None, heard, spoken).ratio()


class SttFilter:
    def __init__(self, config: SttFilterConfig, tracker: SpeechTracker,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._cfg = config
        self._tracker = tracker
        self._clock = clock
        self._phrases = frozenset(_strip_punct(p) for p in config.extra_phrases) | STOCK_PHRASES

    def reject(self, audio: Any, result: Transcription) -> str | None:
        c = self._cfg
        if not c.enabled:
            return None
        core = _strip_punct(result.text)
        if not core:
            return None
        weak = self._weak(result)
        if core in self._phrases and len(core) <= c.phrase_max_chars:
            if core not in _NEEDS_WEAK_EVIDENCE or weak:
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
        if c.echo_guard and self._near_speech(audio):
            if result.avg_logprob is not None and result.avg_logprob < c.echo_avg_logprob_min:
                return "low_confidence"
            if self._echo(core):
                return "echo"
        return None

    def _weak(self, r: Transcription) -> bool:
        """Some evidence against the transcript, for phrases that can also be real speech."""
        return ((r.no_speech_prob is not None and r.no_speech_prob > 0.5)
                or (r.avg_logprob is not None and r.avg_logprob < -0.8))

    def _near_speech(self, audio: Any) -> bool:
        seconds = len(audio) / SAMPLE_RATE if isinstance(audio, np.ndarray) else 0.0
        return self._tracker.active_since(self._clock() - seconds, self._cfg.echo_tail_s)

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
        result = detailed(audio) if detailed else Transcription.of(transcriber.transcribe(audio))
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
