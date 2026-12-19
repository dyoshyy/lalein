"""Voicevox pitch / intonation: sent as pitchScale / intonationScale, changeable live."""

from test_tts_speed import _wav, engine  # noqa: F401  (same mocked engine)

from lalein.voice.tts import Voicevox


async def test_synth_sends_pitch_and_intonation_scales():
    seen = []
    vv = Voicevox(speaker_id=13, pitch=0.08, intonation=1.3, transport=engine(seen))
    try:
        await vv.synth("やあ")
        body = seen[1][2]
        assert body["pitchScale"] == 0.08 and body["intonationScale"] == 1.3
    finally:
        await vv.aclose()


async def test_pitch_and_intonation_default_to_the_engine_neutral_and_change_live():
    seen = []
    vv = Voicevox(speaker_id=13, transport=engine(seen))
    try:
        assert (vv.pitch, vv.intonation) == (0.0, 1.0)
        await vv.synth("a")
        assert seen[-1][2]["pitchScale"] == 0.0 and seen[-1][2]["intonationScale"] == 1.0
        vv.pitch, vv.intonation = -0.1, 0.7
        await vv.synth("b")
        assert seen[-1][2]["pitchScale"] == -0.1 and seen[-1][2]["intonationScale"] == 0.7
    finally:
        await vv.aclose()
