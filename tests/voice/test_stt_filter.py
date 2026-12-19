import types

import numpy as np
import pytest

from lalein.core.config import SttFilterConfig
from lalein.voice.stt import Transcription, summarize_segments
from lalein.voice.stt_filter import SpeechTracker, SttFilter

SR = 16000


def tone(seconds: float, amp: float = 0.1) -> np.ndarray:
    return np.full(int(SR * seconds), amp, np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SR * seconds), np.float32)


def ok(text: str = "明日の予定を教えて", **kw) -> Transcription:
    base = dict(text=text, no_speech_prob=0.05, avg_logprob=-0.2, compression_ratio=1.2)
    return Transcription(**{**base, **kw})


class Rig:
    def __init__(self, **cfg) -> None:
        self.now = 100.0
        self.tracker = SpeechTracker(clock=lambda: self.now)
        self.filter = SttFilter(SttFilterConfig(**cfg), self.tracker, clock=lambda: self.now)

    def reject(self, audio, result) -> str | None:
        return self.filter.reject(audio, result)


# ---- segment metrics from the STT layer ----

def seg(text, nsp, lp, cr):
    return types.SimpleNamespace(text=text, no_speech_prob=nsp, avg_logprob=lp, compression_ratio=cr)


def test_summarize_segments_is_conservative_about_what_it_blames():
    t = summarize_segments([seg("こん", 0.9, -2.0, 1.0), seg("にちは", 0.1, -0.2, 3.0)])
    assert t.text == "こんにちは"
    assert t.no_speech_prob == pytest.approx(0.1)  # nonspeech only if every segment says so
    assert t.avg_logprob == pytest.approx(-1.1)
    assert t.compression_ratio == 3.0  # the repetitive segment decides


def test_summarize_no_segments_is_nothing_said():
    t = summarize_segments([])
    assert t.text == "" and t.no_speech_prob == 1.0


def test_transcription_of_plain_text_has_no_metrics():
    t = Transcription.of("はい")
    assert t.no_speech_prob is None and t.avg_logprob is None


# ---- 1. phrases ----

@pytest.mark.parametrize("t", ["ありがとうございました", "ありがとうございました。", "ごめん", "ごめん。",
                               "ご視聴ありがとうございました"])
def test_phrase_hallucinations_are_dropped(t):
    assert Rig().reject(tone(2), ok(t)) == "phrase"


def test_phrase_in_a_longer_sentence_is_kept():
    r = Rig()
    assert r.reject(tone(3), ok("ありがとうございました、それで明日の予定は")) is None


def test_phrase_filter_only_short_utterances():
    r = Rig(phrase_max_chars=5)
    assert r.reject(tone(2), ok("ありがとうございました")) is None
    assert Rig(phrase_max_chars=5).reject(tone(2), ok("ごめん")) == "phrase"


def test_extra_phrases_from_config():
    assert Rig(extra_phrases=("またね",)).reject(tone(2), ok("またね")) == "phrase"


def test_real_short_speech_is_kept():
    for t in ["はい", "うん", "おやすみなさい", "よし、それでいくか。", "追記しといて"]:
        assert Rig().reject(tone(2), ok(t)) is None, t


# ---- 2. segment metrics ----

def test_no_speech_prob_cutoff():
    assert Rig().reject(tone(2), ok(no_speech_prob=0.95)) == "no_speech"
    assert Rig().reject(tone(2), ok(no_speech_prob=0.5)) is None


def test_avg_logprob_cutoff():
    assert Rig().reject(tone(2), ok(avg_logprob=-2.0)) == "low_confidence"
    assert Rig().reject(tone(2), ok(avg_logprob=-0.9)) is None


def test_compression_ratio_cutoff():
    assert Rig().reject(tone(2), ok(compression_ratio=3.5)) == "repetition"


def test_missing_metrics_never_drop():
    assert Rig().reject(tone(2), Transcription.of("明日の予定を教えて")) is None


def test_thresholds_are_configurable():
    assert Rig(avg_logprob_min=-3.0).reject(tone(2), ok(avg_logprob=-2.0)) is None
    assert Rig(no_speech_prob_max=0.3).reject(tone(2), ok(no_speech_prob=0.4)) == "no_speech"


# ---- 3. length / energy ----

def test_silent_audio_is_dropped_even_if_text_looks_fine():
    assert Rig().reject(silence(2), ok()) == "too_quiet"


def test_very_short_burst_is_dropped():
    audio = np.concatenate([silence(1), tone(0.06), silence(1)])
    assert Rig().reject(audio, ok()) == "too_short"


def test_speech_with_padding_is_kept():
    audio = np.concatenate([silence(1), tone(0.8), silence(1.5)])
    assert Rig().reject(audio, ok()) is None


def test_energy_floor_is_configurable():
    quiet = tone(1, amp=0.003)
    assert Rig().reject(quiet, ok()) == "too_quiet"
    assert Rig(frame_rms_min=0.001).reject(quiet, ok()) is None


def test_non_audio_input_skips_the_energy_check():
    assert Rig().reject("明日の予定を教えて", ok()) is None


# ---- 4. speaking / echo ----

def test_echo_of_what_lalein_just_said_is_dropped():
    r = Rig()
    r.tracker.started("今日の予定は十時から会議です")
    r.now += 3
    r.tracker.ended()
    r.now += 0.5
    assert r.reject(tone(2), ok("十時から会議です")) == "echo"


def test_fuzzy_echo_with_misrecognition_is_dropped():
    r = Rig()
    r.tracker.started("今日の予定は十時から会議です")
    r.now += 3
    r.tracker.ended()
    assert r.reject(tone(2), ok("今日の予定は十時から階段です")) == "echo"


def test_user_interrupting_with_other_words_is_kept():
    r = Rig()
    r.tracker.started("今日の予定は十時から会議です")
    r.now += 2
    assert r.reject(tone(2), ok("ちょっと待って、電気を消して")) is None  # barge-in


def test_similar_text_is_not_echo_long_after_speaking():
    r = Rig()
    r.tracker.started("十時から会議です")
    r.now += 2
    r.tracker.ended()
    r.now += 30
    assert r.reject(tone(2), ok("十時から会議です")) is None


def test_stricter_confidence_while_speaking_and_just_after():
    r = Rig()
    r.tracker.started("今日の予定は十時から会議です")
    r.now += 2
    assert r.reject(tone(2), ok("電気を消して", avg_logprob=-1.2)) == "low_confidence"
    r.tracker.ended()
    r.now += 6
    assert r.reject(tone(2), ok("電気を消して", avg_logprob=-1.2)) is None  # outside the tail


def test_echo_guard_off_keeps_everything_about_speaking():
    r = Rig(echo_guard=False)
    r.tracker.started("十時から会議です")
    r.now += 2
    assert r.reject(tone(2), ok("十時から会議です")) is None


def test_echo_does_not_match_one_or_two_characters():
    r = Rig()
    r.tracker.started("はい、わかりました")
    r.now += 2
    r.tracker.ended()
    assert r.reject(tone(2), ok("はい")) is None


def test_tracker_overlap_window():
    r = Rig()
    r.tracker.started("あ")
    r.now += 5
    r.tracker.ended()
    r.now += 10
    assert r.tracker.active_since(r.now - 12, tail_s=1.0)  # spoke inside the utterance window
    assert not r.tracker.active_since(r.now - 3, tail_s=1.0)


# ---- off switch ----

def test_disabled_filter_passes_everything():
    r = Rig(enabled=False)
    assert r.reject(silence(2), ok("ごめん", no_speech_prob=1.0)) is None


# ---- wiring ----

import asyncio  # noqa: E402

from lalein.voice.stt_filter import filtered_transcribe, tracked_speak  # noqa: E402


class FakeStt:
    def __init__(self, result: Transcription) -> None:
        self.result = result

    def transcribe_detailed(self, audio) -> Transcription:
        return self.result


def test_filtered_transcribe_returns_text_or_nothing():
    r = Rig()
    drops: list[str] = []
    keep = filtered_transcribe(FakeStt(ok("明日の予定を教えて")), r.filter, drops.append)
    assert keep(tone(2)) == "明日の予定を教えて"
    cut = filtered_transcribe(FakeStt(ok("ごめん")), r.filter, drops.append)
    assert cut(tone(2)) == "" and drops == ["phrase"]


def test_filtered_transcribe_accepts_a_plain_text_transcriber():
    class Plain:
        def transcribe(self, audio):
            return "ごめん"

    r = Rig()
    assert filtered_transcribe(Plain(), r.filter)(tone(2)) == ""


def test_tracked_speak_marks_the_speaking_span_and_text():
    r = Rig()

    async def speak(text):
        r.now += 2
        return True

    async def go():
        assert await tracked_speak(speak, r.tracker)("十時から会議です")

    asyncio.run(go())
    assert r.tracker.recent_texts == ["十時から会議です"]
    assert r.tracker.active_since(r.now - 1, tail_s=0.5)
    r.now += 10
    assert not r.tracker.active_since(r.now - 1, tail_s=0.5)


def test_tracked_speak_closes_the_span_when_speaking_fails():
    r = Rig()

    async def speak(text):
        raise RuntimeError("boom")

    async def go():
        with pytest.raises(RuntimeError):
            await tracked_speak(speak, r.tracker)("あ")

    asyncio.run(go())
    r.now += 10
    assert not r.tracker.active_since(r.now - 1, tail_s=0.5)
