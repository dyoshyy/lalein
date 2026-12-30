import tomllib
import json
from pathlib import Path

from lalein.core.config import load_config, update_config


def test_mic_device_defaults_to_the_os_default_input(tmp_path):
    assert load_config(tmp_path / "missing.toml").mic_device is None
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    assert load_config(p).mic_device is None


def test_mic_device_can_switch_to_aec_source(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('mic_device = "zundamon_jarvis_aec_source"\n', encoding="utf-8")
    assert load_config(p).mic_device == "zundamon_jarvis_aec_source"


def test_model_defaults_to_sonnet(tmp_path):
    assert load_config(tmp_path / "missing.toml").model == "sonnet"
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    assert load_config(p).model == "sonnet"


def test_model_can_be_overridden_or_inherited(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('model = "opus"\n', encoding="utf-8")
    assert load_config(p).model == "opus"
    p.write_text('model = ""\n', encoding="utf-8")  # empty: inherit the CLI default
    assert load_config(p).model is None


# ---- speed ----

def test_speed_defaults_to_1_2(tmp_path):
    from lalein.core.config import DEFAULT_SPEED

    assert DEFAULT_SPEED == 1.2
    assert load_config(tmp_path / "missing.toml").speed == 1.2
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    assert load_config(p).speed == 1.2


def test_speed_is_read_and_out_of_range_falls_back(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("speed = 1.5\n", encoding="utf-8")
    assert load_config(p).speed == 1.5
    p.write_text("speed = 1\n", encoding="utf-8")  # an int is fine
    assert load_config(p).speed == 1.0
    for bad in ("speed = 9.0", "speed = 0.1", 'speed = "fast"', "speed = true"):
        p.write_text(bad + "\n", encoding="utf-8")
        assert load_config(p).speed == 1.2, bad


# ---- write-back ----

def test_update_creates_the_file(tmp_path):
    from lalein.core.config import update_config

    p = tmp_path / "lalein" / "config.toml"
    update_config({"speed": 1.3, "speaker_id": 2, "model": "opus"}, p)
    cfg = load_config(p)
    assert (cfg.speed, cfg.speaker_id, cfg.model) == (1.3, 2, "opus")


def test_update_keeps_other_and_unknown_keys_comments_and_tables(tmp_path):
    import tomllib

    from lalein.core.config import update_config

    p = tmp_path / "c.toml"
    original = (
        "# my lalein\n"
        'mic_device = "zundamon_jarvis_aec_source"  # AEC on\n'
        "speed = 1.0\n"
        "future_knob = [1, 2]\n"
        "\n"
        "[extra]\n"
        "speed = 5\n"
    )
    p.write_text(original, encoding="utf-8")
    update_config({"speed": 1.4, "speaker_id": 8}, p)
    text = p.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    assert data["speed"] == 1.4 and data["speaker_id"] == 8
    assert data["mic_device"] == "zundamon_jarvis_aec_source"
    assert data["future_knob"] == [1, 2]
    assert data["extra"] == {"speed": 5}  # a table's key of the same name is not touched
    assert text.startswith("# my lalein\n")
    assert "# AEC on" in text
    assert text.count("speed =") == 2  # replaced in place, not appended


def test_update_writes_readable_values(tmp_path):
    from lalein.core.config import update_config

    p = tmp_path / "c.toml"
    update_config({"model": 'he said "hi"', "speed": 1.2}, p)
    assert 'speed = 1.2\n' in p.read_text(encoding="utf-8")
    assert load_config(p).model == 'he said "hi"'


def test_update_with_none_removes_the_key(tmp_path):
    from lalein.core.config import update_config

    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\nmic_device = \"x\"\n", encoding="utf-8")
    update_config({"speaker_id": None}, p)
    assert load_config(p).speaker_id is None
    assert load_config(p).mic_device == "x"


def test_update_refuses_a_broken_file_and_leaves_it(tmp_path):
    import pytest

    from lalein.core.config import update_config

    p = tmp_path / "c.toml"
    p.write_text("this is = = not toml\n", encoding="utf-8")
    with pytest.raises(ValueError):
        update_config({"speed": 1.3}, p)
    assert p.read_text(encoding="utf-8") == "this is = = not toml\n"


def test_mic_device_accepts_a_device_index(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("mic_device = 3\n", encoding="utf-8")
    assert load_config(p).mic_device == 3


def test_mic_device_blank_or_invalid_falls_back_to_default(tmp_path):
    p = tmp_path / "config.toml"
    for bad in ('""', '"  "', "true", "-1", "1.5", "[1]"):
        p.write_text(f"mic_device = {bad}\n", encoding="utf-8")
        assert load_config(p).mic_device is None, bad


# ---- migration from the pre-rename path ----

def test_migrate_copies_the_legacy_config_when_the_new_one_is_missing(tmp_path):
    from lalein.core.config import migrate_legacy_config

    legacy = tmp_path / "jarvis" / "config.toml"
    legacy.parent.mkdir()
    legacy.write_text("speed = 1.4\n", encoding="utf-8")
    new = tmp_path / "lalein" / "config.toml"
    assert migrate_legacy_config(new, legacy) is True
    assert new.read_text(encoding="utf-8") == "speed = 1.4\n" and legacy.exists()


def test_migrate_never_overwrites_an_existing_config(tmp_path):
    from lalein.core.config import migrate_legacy_config

    legacy = tmp_path / "old.toml"
    legacy.write_text("speed = 1.4\n", encoding="utf-8")
    new = tmp_path / "new.toml"
    new.write_text("speed = 1.1\n", encoding="utf-8")
    assert migrate_legacy_config(new, legacy) is False
    assert new.read_text(encoding="utf-8") == "speed = 1.1\n"


def test_migrate_does_nothing_without_a_legacy_file(tmp_path):
    from lalein.core.config import migrate_legacy_config

    new = tmp_path / "lalein" / "config.toml"
    assert migrate_legacy_config(new, tmp_path / "missing.toml") is False
    assert not new.exists()


def test_load_config_falls_back_to_the_legacy_file_at_the_default_path(tmp_path, monkeypatch):
    from lalein.core import config

    legacy = tmp_path / "jarvis" / "config.toml"
    legacy.parent.mkdir()
    legacy.write_text("speed = 1.4\n", encoding="utf-8")
    new = tmp_path / "lalein" / "config.toml"
    monkeypatch.setattr(config, "CONFIG_PATH", new)
    monkeypatch.setattr(config, "LEGACY_CONFIG_PATH", legacy)
    assert config.load_config(new).speed == 1.4
    assert new.exists()


def test_workdir_defaults_to_home(tmp_path):
    assert load_config(tmp_path / "missing.toml").workdir == Path.home()
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    assert load_config(p).workdir == Path.home()


def test_workdir_from_config(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "notes").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    p = tmp_path / "c.toml"
    p.write_text('workdir = "~/notes"\n', encoding="utf-8")
    assert load_config(p).workdir == home / "notes"


def test_knowledge_dir_optional(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "kb").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    p = tmp_path / "c.toml"
    p.write_text("speaker_id = 3\n", encoding="utf-8")
    assert load_config(p).knowledge_dir is None
    p.write_text('knowledge_dir = "~/kb"\n', encoding="utf-8")
    assert load_config(p).knowledge_dir == home / "kb"


def test_missing_workdir_falls_back_to_home_with_warning(tmp_path, caplog):
    p = tmp_path / "c.toml"
    p.write_text(f'workdir = {json.dumps(str(tmp_path / "nope"))}\n', encoding="utf-8")
    assert load_config(p).workdir == Path.home()
    assert "workdir" in caplog.text


def test_duplex_defaults_to_auto_and_is_validated(tmp_path, caplog):
    assert load_config(tmp_path / "missing.toml").duplex == "auto"
    p = tmp_path / "c.toml"
    for value in ("full", "half", "auto"):
        p.write_text(f'duplex = "{value}"\n', encoding="utf-8")
        assert load_config(p).duplex == value
    p.write_text('duplex = "simplex"\n', encoding="utf-8")
    assert load_config(p).duplex == "auto"
    assert "duplex" in caplog.text


def test_stt_filter_defaults_are_on():
    from lalein.core.config import SttFilterConfig

    c = SttFilterConfig()
    assert c.enabled and c.echo_guard
    assert load_config(Path("/nonexistent/x.toml")).stt_filter == c


def test_stt_filter_table_overrides_and_ignores_bad_values(tmp_path, caplog):
    p = tmp_path / "config.toml"
    p.write_text('[stt_filter]\nenabled = false\nphrase_max_chars = 20\navg_logprob_min = "x"\n'
                 'extra_phrases = ["またね"]\nbogus = 1\n', encoding="utf-8")
    c = load_config(p).stt_filter
    assert c.enabled is False and c.phrase_max_chars == 20
    assert c.avg_logprob_min == -1.5  # the bad value falls back to the default
    assert c.extra_phrases == ("またね",)


def test_update_config_keeps_the_stt_filter_table(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('speed = 1.0\n[stt_filter]\nenabled = false\n', encoding="utf-8")
    update_config({"speed": 1.5}, p)
    assert load_config(p).stt_filter.enabled is False

def test_stt_backend_defaults_to_sensevoice_and_is_validated(tmp_path, caplog):
    assert load_config(tmp_path / "missing.toml").stt_backend == "sensevoice"
    p = tmp_path / "c.toml"
    for value in ("whisper", "reazonspeech", "sensevoice"):
        p.write_text(f'stt_backend = "{value}"\n', encoding="utf-8")
        assert load_config(p).stt_backend == value
    p.write_text('stt_backend = "vosk"\n', encoding="utf-8")
    assert load_config(p).stt_backend == "sensevoice"
    assert "stt_backend" in caplog.text

# ---- [confirm] allow ----

import pytest

from lalein.core.config import load_allow, update_config_table


def write(tmp_path, text):
    p = tmp_path / "c.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_load_allow_missing_file_is_empty(tmp_path):
    assert load_allow(tmp_path / "missing.toml") == ()


def test_load_allow_reads_confirm_table(tmp_path):
    p = write(tmp_path, 'speed = 1.5\n[confirm]\nallow = ["mcp__Neon__run_sql", "Bash:git push *"]\n')
    assert load_allow(p) == ("mcp__Neon__run_sql", "Bash:git push *")


@pytest.mark.parametrize("text", [
    "confirm = 1\n",
    "[confirm]\nallow = \"x\"\n",
    "[confirm]\nallow = [1, 2]\n",
    "[confirm]\nallow = [\"\", \"  \"]\n",
])
def test_load_allow_wrong_types_fall_back_to_empty(tmp_path, text):
    assert load_allow(write(tmp_path, text)) == ()


def test_load_allow_drops_bad_entries_and_bare_shell_patterns(tmp_path):
    p = write(tmp_path, '[confirm]\nallow = ["a__b", 3, "Bash", "Monitor", "Bash:", "Bash:ls *"]\n')
    assert load_allow(p) == ("a__b", "Bash:ls *")


def test_load_allow_drops_allow_everything_patterns(tmp_path):
    p = write(tmp_path, '[confirm]\nallow = ["*", "Bash:*", "mcp__*", "mcp__Neon__*"]\n')
    assert load_allow(p) == ("mcp__Neon__*",)


def test_load_allow_broken_toml_is_empty_and_does_not_raise(tmp_path):
    assert load_allow(write(tmp_path, "[confirm\nallow = [")) == ()


def test_load_allow_picks_up_file_change_without_restart(tmp_path):
    p = write(tmp_path, '[confirm]\nallow = ["a"]\n')
    assert load_allow(p) == ("a",)
    p.write_text('[confirm]\nallow = ["a", "bb"]\n', encoding="utf-8")
    assert load_allow(p) == ("a", "bb")
    p.unlink()
    assert load_allow(p) == ()


def test_update_config_table_adds_confirm_table_keeping_comments(tmp_path):
    p = write(tmp_path, '# my config\nspeed = 1.5  # fast\n\n[other]\nx = 1\n')
    update_config_table("confirm", "allow", ["a", "Bash:ls *"], p)
    text = p.read_text(encoding="utf-8")
    assert text.startswith('# my config\nspeed = 1.5  # fast\n\n[other]\nx = 1\n')
    assert load_allow(p) == ("a", "Bash:ls *")


def test_update_config_table_replaces_existing_allow_line(tmp_path):
    p = write(tmp_path, '[confirm]\n# note\nallow = ["a"]\nother = 2\n')
    update_config_table("confirm", "allow", ["b"], p)
    assert p.read_text(encoding="utf-8") == '[confirm]\n# note\nallow = ["b"]\nother = 2\n'


def test_update_config_table_adds_key_to_existing_table(tmp_path):
    p = write(tmp_path, '[confirm]\nother = 2\n\n[x]\ny = 1\n')
    update_config_table("confirm", "allow", ["b"], p)
    assert tomllib.loads(p.read_text(encoding="utf-8")) == {"confirm": {"other": 2, "allow": ["b"]}, "x": {"y": 1}}


def test_update_config_table_handles_multiline_array(tmp_path):
    p = write(tmp_path, '[confirm]\nallow = [\n  "a",\n  "b",\n]\n[x]\ny = 1\n')
    update_config_table("confirm", "allow", ["c"], p)
    assert tomllib.loads(p.read_text(encoding="utf-8")) == {"confirm": {"allow": ["c"]}, "x": {"y": 1}}


def test_update_config_table_keeps_other_tables_and_toplevel_keys(tmp_path):
    p = write(tmp_path, 'speed = 1.5\n[a]\nk = "v"\n[confirm]\nallow = ["a"]\n[b]\nz = true\n')
    update_config_table("confirm", "allow", ["a", "b"], p)
    assert tomllib.loads(p.read_text(encoding="utf-8")) == {
        "speed": 1.5, "a": {"k": "v"}, "confirm": {"allow": ["a", "b"]}, "b": {"z": True}}


def test_update_config_table_refuses_broken_toml(tmp_path):
    p = write(tmp_path, "[confirm\nallow = [")
    with pytest.raises(ValueError):
        update_config_table("confirm", "allow", ["a"], p)
    assert p.read_text(encoding="utf-8") == "[confirm\nallow = ["


def test_load_config_ignores_confirm_table(tmp_path):
    p = write(tmp_path, 'speed = 1.5\n[confirm]\nallow = ["a"]\n')
    assert load_config(p).speed == 1.5
