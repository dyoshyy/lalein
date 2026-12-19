"""The settings TUI's pitch and intonation rows."""

import pytest
from test_settings_app import Daemon, FakeClient

from lalein.core.config import load_config
from lalein.ui import settings_app as sa


@pytest.mark.parametrize("pitch, delta, want", [
    (0.0, +1, 0.05), (0.0, -1, -0.05), (0.15, +1, 0.15), (-0.15, -1, -0.15),
    (0.1, +1, 0.15), (0.12, 0, 0.10), (-0.05, +1, 0.0), (0.0, +10, 0.15),
])
def test_step_pitch_moves_on_a_0_05_grid_within_the_range(pitch, delta, want):
    assert sa.step_pitch(pitch, delta) == want


@pytest.mark.parametrize("value, delta, want", [
    (1.0, +1, 1.1), (1.0, -1, 0.9), (1.5, +1, 1.5), (0.5, -1, 0.5), (0.97, 0, 1.0),
])
def test_step_intonation_moves_in_tenths_within_the_range(value, delta, want):
    assert sa.step_intonation(value, delta) == want


def test_view_reads_pitch_and_intonation_from_the_daemon_and_the_config(tmp_path):
    v = sa.View.from_reply({"state": "listening", "text": "L",
                            "settings": {"speed": 1.2, "pitch": 0.1, "intonation": 1.3}})
    assert (v.pitch, v.intonation) == (0.1, 1.3)
    v = sa.View.from_reply({"state": "listening", "text": "L", "settings": {"speed": 1.2}})
    assert (v.pitch, v.intonation) == (0.0, 1.0)  # an older daemon
    p = tmp_path / "c.toml"
    p.write_text("pitch = -0.05\nintonation = 0.8\n", encoding="utf-8")
    v = sa.View.from_config(load_config(p))
    assert (v.pitch, v.intonation) == (-0.05, 0.8)


def test_client_set_pitch_online_goes_to_the_daemon_and_offline_to_the_file(tmp_path):
    d = Daemon()
    path = tmp_path / "c.toml"
    c = sa.SettingsClient(request=d.request, config_path=path)
    view, msg = c.set("pitch", 0.1)
    assert d.sent == ["set pitch 0.1"] and msg is None and not path.exists()
    d.up = False
    view, msg = c.set("pitch", 0.05)
    assert load_config(path).pitch == 0.05 and "next start" in msg
    view, msg = c.set("intonation", 1.2)
    assert load_config(path).intonation == 1.2 and view.intonation == 1.2
    view, msg = c.set("pitch", 0.5)
    assert msg and load_config(path).pitch == 0.05


async def test_app_pitch_and_intonation_rows_adjust_and_preview():
    client = FakeClient()
    app = sa.SettingsApp(client, preview_delay=0.05)
    async with app.run_test(size=(64, 24)) as pilot:
        await pilot.pause()
        rows = app.query_one("#rows")
        assert "Voice pitch" in str(rows.get_option("pitch").prompt)
        assert "0.00" in str(rows.get_option("pitch").prompt)
        rows.highlighted = rows.get_option_index("pitch")
        await pilot.press("right", "right")
        await pilot.pause(0.2)
        assert ("set", "pitch", 0.05) in client.calls and ("set", "pitch", 0.1) in client.calls
        assert [c for c in client.calls if c[0] == "preview"]
        rows.highlighted = rows.get_option_index("intonation")
        await pilot.press("right")
        await pilot.pause(0.2)
        assert ("set", "intonation", 1.1) in client.calls
        await pilot.press("q")
