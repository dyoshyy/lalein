"""``set pitch|intonation``: validated, live on the Voicevox, saved to config.toml."""

import pytest
from test_live_settings import env  # noqa: F401  (the same fixture)

from lalein.assistant.live_settings import parse_intonation, parse_pitch
from lalein.core.config import load_config


@pytest.mark.parametrize("raw, want", [("0", 0.0), ("0.1", 0.1), ("-0.15", -0.15), ("+0.05", 0.05),
                                       (" 0.15 ", 0.15), ("-.1", -0.1)])
def test_parse_pitch_accepts_signed_values_in_range(raw, want):
    assert parse_pitch(raw) == want


@pytest.mark.parametrize("raw", ["0.16", "-0.16", "1", "nan", "inf", "-inf", "", "high", "1e400", "0,1"])
def test_parse_pitch_rejects(raw):
    with pytest.raises(ValueError):
        parse_pitch(raw)


@pytest.mark.parametrize("raw, want", [("0.5", 0.5), ("1", 1.0), ("1.5", 1.5), (" 1.25 ", 1.25)])
def test_parse_intonation_accepts_the_range(raw, want):
    assert parse_intonation(raw) == want


@pytest.mark.parametrize("raw", ["0.49", "1.51", "-1", "nan", "inf", "", "flat", "1e400", "1,2"])
def test_parse_intonation_rejects(raw):
    with pytest.raises(ValueError):
        parse_intonation(raw)


def test_snapshot_reports_pitch_intonation_and_their_ranges(env):  # noqa: F811
    live, *_ = env
    s = live.snapshot()
    assert (s["pitch"], s["intonation"]) == (0.0, 1.0)
    assert (s["pitch_min"], s["pitch_max"]) == (-0.15, 0.15)
    assert (s["intonation_min"], s["intonation_max"]) == (0.5, 1.5)


async def test_set_pitch_applies_live_and_persists(env):  # noqa: F811
    live, cfg, vv, *_, path = env
    resp = await live.set("pitch", "0.1")
    assert resp["settings"]["pitch"] == 0.1 and resp["saved"] is True
    assert vv.pitch == 0.1 and cfg.pitch == 0.1
    assert load_config(path).pitch == 0.1 and load_config(path).mic_device == "x"
    assert "unknown = 1" in path.read_text(encoding="utf-8")


async def test_set_intonation_applies_live_and_persists(env):  # noqa: F811
    live, cfg, vv, *_, path = env
    resp = await live.set("intonation", "1.3")
    assert resp["settings"]["intonation"] == 1.3 and resp["saved"] is True
    assert vv.intonation == 1.3 and cfg.intonation == 1.3
    assert load_config(path).intonation == 1.3


async def test_out_of_range_pitch_and_intonation_change_nothing(env):  # noqa: F811
    live, cfg, vv, *_, path = env
    before = path.read_text(encoding="utf-8")
    for key, raw in [("pitch", "0.5"), ("pitch", "x"), ("intonation", "3"), ("intonation", "0")]:
        assert "error" in await live.set(key, raw), (key, raw)
    assert (cfg.pitch, cfg.intonation, vv.pitch, vv.intonation) == (0.0, 1.0, 0.0, 1.0)
    assert path.read_text(encoding="utf-8") == before


def test_parse_intonation_takes_the_same_notation_as_parse_pitch():
    assert parse_intonation(".8") == 0.8 and parse_intonation("+1.2") == 1.2
    for bad in ("-1", "-.8", "+", "."):
        with pytest.raises(ValueError):
            parse_intonation(bad)
