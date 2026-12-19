"""config.toml: pitch (-0.15..0.15, default 0) and intonation (0.5..1.5, default 1)."""

import pytest

from lalein.core.config import (
    DEFAULT_INTONATION,
    DEFAULT_PITCH,
    load_config,
    update_config,
    valid_intonation,
    valid_pitch,
)


def test_defaults_are_the_engine_neutral(tmp_path):
    assert (DEFAULT_PITCH, DEFAULT_INTONATION) == (0.0, 1.0)
    cfg = load_config(tmp_path / "missing.toml")
    assert (cfg.pitch, cfg.intonation) == (0.0, 1.0)
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.pitch, cfg.intonation) == (0.0, 1.0)


def test_pitch_and_intonation_are_read_and_bad_values_fall_back(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("pitch = 0.1\nintonation = 1.2\n", encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.pitch, cfg.intonation) == (0.1, 1.2)
    p.write_text("pitch = -0.15\nintonation = 1\n", encoding="utf-8")  # edge and int are fine
    cfg = load_config(p)
    assert (cfg.pitch, cfg.intonation) == (-0.15, 1.0)
    for bad in ("pitch = 0.5", "pitch = -1", 'pitch = "high"', "pitch = true",
                "intonation = 3.0", "intonation = 0.1", 'intonation = "x"', "intonation = false"):
        p.write_text(bad + "\n", encoding="utf-8")
        cfg = load_config(p)
        assert (cfg.pitch, cfg.intonation) == (0.0, 1.0), bad


@pytest.mark.parametrize("value, want", [(0, 0.0), (0.15, 0.15), (-0.15, -0.15), (0.051, 0.05)])
def test_valid_pitch_accepts_the_range(value, want):
    assert valid_pitch(value) == want


@pytest.mark.parametrize("value", [0.16, -0.16, float("nan"), float("inf"), True, "0", None])
def test_valid_pitch_rejects(value):
    assert valid_pitch(value) is None


def test_valid_intonation_range():
    assert valid_intonation(0.5) == 0.5 and valid_intonation(1.5) == 1.5 and valid_intonation(1) == 1.0
    for bad in (0.49, 1.51, float("nan"), True, "1", None):
        assert valid_intonation(bad) is None


def test_update_config_writes_pitch_and_intonation_keeping_the_rest(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('# mine\nspeed = 1.3\nunknown = 1\n', encoding="utf-8")
    update_config({"pitch": 0.1, "intonation": 1.2}, p)
    text = p.read_text(encoding="utf-8")
    assert "# mine" in text and "unknown = 1" in text
    cfg = load_config(p)
    assert (cfg.speed, cfg.pitch, cfg.intonation) == (1.3, 0.1, 1.2)
