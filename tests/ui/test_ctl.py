import json
import subprocess
from pathlib import Path

import pytest

from helpers import WINDOWS, endpoint
from lalein.core import i18n
from lalein.ui import ctl


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    """These tests read the English lines (the Japanese ones have their own tests below)."""
    monkeypatch.setattr(i18n, "language", lambda config_path=None: "en")


LIVE_LINE = ctl.t("live", "en")
RESTART_LINE = ctl.t("restarted", "en")
WAITING_LINE = ctl.t("waiting", "en")


def run(monkeypatch, capsys, argv, response=None, error=None):
    sent = []

    def fake_request(cmd, path=None, timeout=3.0):
        sent.append(cmd)
        if error is not None:
            raise error
        return response

    monkeypatch.setattr(ctl, "request", fake_request)
    code = ctl.main(argv)
    return code, capsys.readouterr(), sent


def test_status_prints_the_daemon_reply(monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, ["status"], {"state": "paused", "text": "Paused"})
    assert code == 0 and sent == ["status"]
    assert json.loads(out.out) == {"state": "paused", "text": "Paused"}


def test_toggle_sends_toggle(monkeypatch, capsys):
    code, _, sent = run(monkeypatch, capsys, ["toggle"], {"state": "listening", "text": "Listening"})
    assert code == 0 and sent == ["toggle"]


def test_no_daemon_is_reported_as_off(monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, ["status"], error=FileNotFoundError())
    assert code == 1
    assert json.loads(out.out) == {"state": "off", "text": "Stopped"}


def test_bad_usage(monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, ["dance"], {})
    assert code == 2 and sent == [] and "usage" in out.err


def test_bar_shows_icon_and_text(monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, ["bar"], {"state": "paused", "text": "Paused"})
    data = json.loads(out.out)
    assert code == 0 and sent == ["status"]
    assert "Paused" in data["text"] and data["class"] == "paused"
    assert data["tooltip"] == ("Lalein: Paused — click: conversation, right-click: settings, "
                               "SUPER+ALT+J: pause/resume")


def test_bar_prints_nothing_without_a_daemon(monkeypatch, capsys):
    # The Omarchy bar shows the raw output when "text" is empty, so print nothing at all.
    code, out, _ = run(monkeypatch, capsys, ["bar"], error=ConnectionRefusedError())
    assert code == 0 and out.out == ""


# ---- watch: formatting ----

import asyncio  # noqa: E402
import io  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402

from lalein.core import control  # noqa: E402

TS = "2026-10-24T09:05:30+09:00"


def ev(kind, **fields):
    return {"id": 1, "ts": TS, "kind": kind, **fields}


@pytest.mark.parametrize("event, line", [
    (ev("heard", text="明日の予定は？"), "09:05 You ▸\n  明日の予定は？"),
    (ev("said", text="明日はジムだよ。", what="reply"), "09:05 Lalein ▸\n  明日はジムだよ。"),
    (ev("said", text="ちょっと待ってね", what="filler"), "09:05 Lalein ▸\n  (ちょっと待ってね)"),
    (ev("said", text="上限に達したから黙るね", what="notice"), "09:05 Lalein ▸\n  上限に達したから黙るね"),
    (ev("said", text="予定を入れるけど、いい？", what="question"), "09:05 ❓ Confirm: 予定を入れるけど、いい？"),
    (ev("confirm", question="q", ok=True, why="answer"), "09:05 ✅ Yes → go"),
    (ev("confirm", question="q", ok=False, why="answer"), "09:05 ❌ No → cancelled"),
    (ev("confirm", question="q", ok=False, why="timeout"), "09:05 ⌛ No answer → cancelled"),
    (ev("confirm", question="q", ok=False, why="unclear"), "09:05 ❔ Not understood → cancelled"),
    (ev("tool", label="📅 Check calendar", sub=False), "09:05   📅 Check calendar"),
    (ev("tool", label="📖 Read file: x.md", sub=True), "09:05   bg: 📖 Read file: x.md"),
    (ev("state", state="paused", text="Paused"), "09:05 ⏸ Paused"),
    (ev("state", state="listening", text="Listening"), "09:05 ▶ Listening"),
    (ev("state", state="limit", text="Limit"), "09:05 ⛔ Limit"),
    (ev("state", state="offline", text="Offline (mic)", reasons=["mic"]), "09:05 📴 Offline (mic)"),
    (ev("task", status="completed", summary="数え終わった"), "09:05 🧵 Background task finished: 数え終わった"),
    (ev("task", status="failed", summary=""), "09:05 🧵 Background task failed"),
    (ev("task", status="stopped", summary=""), "09:05 🧵 Background task stopped"),
])
def test_format_event(event, line):
    assert ctl.format_event(event, color=False) == line


def test_format_unknown_or_broken_events_is_safe():
    assert ctl.format_event(ev("mystery"), color=False) is None
    assert ctl.format_event({"kind": "heard"}, color=False) == "--:-- You ▸\n  "
    assert ctl.format_event({"kind": "heard", "ts": "garbage", "text": "x"}, color=False) == "--:-- You ▸\n  x"


def test_color_wraps_lines_and_resets():
    line = ctl.format_event(ev("heard", text="x"), color=True)
    assert "\033[" in line and line.endswith("\033[0m") and "x" in line


def test_view_skips_what_it_has_already_shown_after_a_reconnect():
    view = ctl.WatchView(color=False)
    first = [{"kind": "hello", "boot": "b1"}, {**ev("heard", text="a"), "id": 1},
             {"kind": "live"}, {**ev("heard", text="b"), "id": 2}]
    out = [line for e in first for line in view.feed(e)]
    assert out == ["09:05 You ▸\n  a", LIVE_LINE, "09:05 You ▸\n  b"]
    assert view.disconnected() == WAITING_LINE
    assert view.disconnected() is None  # said once while waiting
    again = [{"kind": "hello", "boot": "b1"}, {**ev("heard", text="a"), "id": 1},
             {**ev("heard", text="b"), "id": 2}, {"kind": "live"}, {**ev("heard", text="c"), "id": 3}]
    assert [line for e in again for line in view.feed(e)] == ["09:05 You ▸\n  c"]


def test_view_shows_everything_again_after_a_daemon_restart():
    view = ctl.WatchView(color=False)
    for e in [{"kind": "hello", "boot": "b1"}, {**ev("heard", text="a"), "id": 5}, {"kind": "live"}]:
        view.feed(e)
    view.disconnected()
    lines = [line for e in [{"kind": "hello", "boot": "b2"}, {**ev("heard", text="new"), "id": 1},
                            {"kind": "live"}] for line in view.feed(e)]
    assert lines == [RESTART_LINE, "09:05 You ▸\n  new", LIVE_LINE]


async def test_watch_prints_history_then_live_and_waits_when_the_daemon_goes(tmp_path):
    hub = control.WatchHub()
    path = endpoint(tmp_path)
    server = await control.serve(object(), path, hub=hub)
    hub.publish("heard", text="前の話")
    out = io.StringIO()
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        raise KeyboardInterrupt  # Ctrl-C while waiting for the daemon

    done = threading.Event()
    result = {}

    def run():
        result["code"] = ctl.watch(path, out=out, sleep=fake_sleep, color=False)
        done.set()

    threading.Thread(target=run, daemon=True).start()
    for _ in range(200):
        if hub.watchers:
            break
        await asyncio.sleep(0.01)
    hub.publish("tool", label="📅 Check calendar", sub=False)
    hub.publish("said", text="明日はジムだよ。", what="reply")
    await asyncio.sleep(0.2)
    hub.close()
    server.close()
    await server.wait_closed()
    assert await asyncio.to_thread(done.wait, 2)
    lines = out.getvalue().splitlines()
    assert lines[0][6:] == "You ▸" and lines[1] == "  前の話"
    assert lines[2:] == [LIVE_LINE, lines[3], lines[4], lines[5], WAITING_LINE]
    assert lines[3].endswith("  📅 Check calendar") and lines[4].endswith("Lalein ▸")
    assert lines[5] == "  明日はジムだよ。"
    assert result["code"] == 0 and sleeps == [ctl.RETRY_S]


def test_watch_without_a_daemon_says_so_and_keeps_waiting(tmp_path):
    out = io.StringIO()
    calls = []

    def fake_sleep(s):
        calls.append(s)
        if len(calls) == 3:
            raise KeyboardInterrupt

    assert ctl.watch(endpoint(tmp_path, "none"), out=out, sleep=fake_sleep, color=False) == 0
    assert out.getvalue().splitlines() == [WAITING_LINE]
    assert len(calls) == 3


def test_main_watch_runs_the_client(monkeypatch):
    called = []
    monkeypatch.setattr(ctl, "watch", lambda: called.append(1) or 0)
    assert ctl.main(["watch"]) == 0 and called == [1]


# ---- window (the opening logic is tested in test_desktop.py) ----

def test_main_window_toggles_the_watch_window(monkeypatch):
    got = []
    monkeypatch.setattr(ctl.desktop, "toggle_window", lambda name, argv: got.append((name, argv)))
    assert ctl.main(["window"]) == 0
    assert ctl.main(["window", "watch"]) == 0
    name, argv = got[0]
    assert name == "watch" and Path(argv[0]).stem == "laleinctl" and argv[1:] == ["watch"]
    assert got[0] == got[1]
    assert ctl.main(["window", "nope"]) == 2


def test_main_window_settings_opens_the_settings_window(monkeypatch):
    got = []
    monkeypatch.setattr(ctl.desktop, "toggle_window", lambda name, argv: got.append((name, argv)))
    assert ctl.main(["window", "settings"]) == 0
    name, argv = got[0]
    assert name == "settings" and Path(argv[0]).stem == "laleinctl" and argv[1:] == ["settings"]


# ---- settings from the command line ----

def test_get_prints_the_settings(monkeypatch, capsys):
    reply = {"state": "listening", "text": "Listening", "settings": {"speed": 1.2}}
    code, out, sent = run(monkeypatch, capsys, ["get"], reply)
    assert code == 0 and sent == ["get"] and json.loads(out.out) == reply


def test_set_sends_key_and_value(monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, ["set", "speed", "1.5"], {"ok": True})
    assert code == 0 and sent == ["set speed 1.5"]
    code, out, sent = run(monkeypatch, capsys, ["set", "speed", "9"], {"error": "range"})
    assert code == 2


def test_set_needs_exactly_key_and_value(monkeypatch, capsys):
    for argv in (["set"], ["set", "speed"], ["set", "speed", "1", "2"], ["get", "x"]):
        code, out, sent = run(monkeypatch, capsys, argv, {})
        assert code == 2 and sent == [], argv


def test_settings_runs_the_app_lazily(monkeypatch):
    import sys
    import types

    called = []
    fake = types.ModuleType("lalein.ui.settings_app")
    fake.main = lambda: called.append(1) or 0
    monkeypatch.setitem(sys.modules, "lalein.ui.settings_app", fake)
    assert ctl.main(["settings"]) == 0 and called == [1]


def test_laleinctl_does_not_load_the_tui_library():
    import sys

    code = "import sys, lalein.ui.ctl; print('textual' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == "False", out.stderr


@pytest.mark.skipif(WINDOWS, reason="the GTK character overlay runs under the Linux system python")
def test_character_runs_the_overlay_under_the_system_python(monkeypatch):
    monkeypatch.setattr(ctl.platform, "system", lambda: "linux")
    calls = []
    code = ctl._character("speaking", execve=lambda *a: calls.append(a))
    (path, cmd, env), = calls
    assert code == 0 and path == cmd[0] == ctl.SYSTEM_PYTHON
    assert cmd[1:] == ["-m", "lalein.ui.character_app", "speaking"]
    assert env["PYTHONPATH"].endswith("src")
    assert ctl.character_command("speaking", "cat")[0][-2:] == ["speaking", "cat"]
    assert ctl.character_command()[0][-1] == "lalein.ui.character_app"


@pytest.fixture
def character_prefs(tmp_path, monkeypatch):
    from lalein.ui import character

    path = tmp_path / "character.json"
    monkeypatch.setattr(character, "prefs_path", lambda: path)
    return path


def test_character_hide_and_toggle_only_write_the_prefs(character_prefs, monkeypatch):
    from lalein.ui.character import load_prefs

    monkeypatch.setattr(ctl, "_character_running", lambda: None)  # Linux: whether it runs is not known

    monkeypatch.setattr(ctl, "_character", lambda preview: pytest.fail("should not start the overlay"))
    assert ctl.main(["character", "hide"]) == 0
    assert load_prefs(character_prefs).hidden is True
    started = []
    monkeypatch.setattr(ctl, "_character", lambda preview: started.append(preview) or 0)
    assert ctl.main(["character", "toggle"]) == 0  # hidden -> shown: start it (or bring it back)
    assert load_prefs(character_prefs).hidden is False and started == [None]
    assert ctl.main(["character", "toggle"]) == 0
    assert load_prefs(character_prefs).hidden is True and started == [None]


def test_character_show_unhides_and_starts_it(character_prefs, monkeypatch):
    from lalein.ui.character import Prefs, load_prefs, save_prefs

    save_prefs(character_prefs, Prefs(hidden=True, avatar="cat"))
    started = []
    monkeypatch.setattr(ctl, "_character", lambda preview: started.append(preview) or 0)
    assert ctl.main(["character", "show"]) == 0
    assert load_prefs(character_prefs) == Prefs(hidden=False, avatar="cat") and started == [None]


def test_toggling_a_character_that_is_not_running_starts_it(character_prefs, monkeypatch):
    from lalein.ui.character import load_prefs

    started = []
    monkeypatch.setattr(ctl, "_character", lambda preview: started.append(preview) or 0)
    monkeypatch.setattr(ctl, "_character_running", lambda: False)  # Windows / macOS know
    assert ctl.main(["character", "toggle"]) == 0
    assert load_prefs(character_prefs).hidden is False and started == [None]
    monkeypatch.setattr(ctl, "_character_running", lambda: True)
    assert ctl.main(["character", "toggle"]) == 0
    assert load_prefs(character_prefs).hidden is True and started == [None]


@pytest.mark.parametrize("system, module", [("windows", "character_win"), ("mac", "character_mac")])
def test_character_runs_in_this_python_on_windows_and_macos(monkeypatch, system, module):
    import importlib

    seen = []
    target = importlib.import_module(f"lalein.ui.{module}")
    monkeypatch.setattr(ctl.platform, "system", lambda: system)
    monkeypatch.setattr(target, "main", lambda argv: seen.append(argv) or 0)
    assert ctl._character("thinking", "cat", execve=lambda *a: pytest.fail("no system python here")) == 0
    assert ctl._character(None) == 0
    assert seen == [["thinking", "cat"], []]


def test_spawn_character_toggle_runs_ctl_in_the_background(monkeypatch):
    calls = []

    class Proc:
        def __init__(self, cmd, **kw):
            calls.append((cmd, kw))

        def wait(self):
            return 0

    monkeypatch.setattr(ctl.subprocess, "Popen", Proc)
    ctl.spawn_character_toggle()
    (cmd, kw), = calls
    assert cmd == [ctl._laleinctl(), "character", "toggle"]
    assert kw["stdin"] == kw["stdout"] == kw["stderr"] == ctl.subprocess.DEVNULL


def test_character_avatar_and_monitor_are_remembered(character_prefs, capsys):
    from lalein.ui.character import AVATARS, load_prefs

    assert ctl.main(["character", "avatar", "ghost"]) == 0
    assert ctl.main(["character", "monitor", "DP-2"]) == 0
    assert (load_prefs(character_prefs).avatar, load_prefs(character_prefs).monitor) == ("ghost", "DP-2")
    assert ctl.main(["character", "avatar", "dragon"]) == 2
    err = capsys.readouterr().err
    assert "dragon" in err and all(a in err for a in AVATARS)
    assert load_prefs(character_prefs).avatar == "ghost"


def test_character_knows_which_laleinctl_opens_the_watch_window():
    cmd, env = ctl.character_command()
    assert env["LALEINCTL"] == ctl._laleinctl()


def test_hearing_events_are_not_shown_and_keep_the_spinner():
    view = ctl.WatchView(color=False)
    view.feed({"kind": "hello", "boot": "b1"})
    view.feed({"kind": "live"})
    view.feed({**ev("thinking", on=True), "id": 1})
    assert view.feed({**ev("hearing", on=True), "id": 2}) == []
    assert view.busy  # the user talking over a turn does not end it


def test_debug_prints_the_diagnostics(monkeypatch, capsys):
    reply = {"state": "listening", "text": "Listening", "debug": {"ears_muted": False}}
    code, out, sent = run(monkeypatch, capsys, ["debug"], reply)
    assert code == 0 and sent == ["debug"] and json.loads(out.out) == reply


def test_view_is_busy_only_live_and_until_the_next_event():
    view = ctl.WatchView(color=False)
    view.feed({"kind": "hello", "boot": "b1"})
    view.feed({**ev("thinking", on=True), "id": 1})
    assert not view.busy  # still replaying history
    assert view.feed({"kind": "live"}) == [LIVE_LINE]
    assert view.busy
    assert view.feed({**ev("said", text="やあ", what="reply"), "id": 2}) == ["09:05 Lalein ▸\n  やあ"]
    assert not view.busy
    view.feed({**ev("thinking", on=True), "id": 3})
    assert view.busy
    view.feed({**ev("thinking", on=False), "id": 4})
    assert not view.busy
    view.feed({**ev("thinking", on=True), "id": 5})
    view.disconnected()
    assert not view.busy


def test_loader_draws_a_spinner_while_busy_and_scrolls_lines_above_it():
    out = io.StringIO()
    view = ctl.WatchView(color=False)
    view.feed({"kind": "live"})
    loader = ctl.Loader(out, view)
    loader.tick()
    assert out.getvalue() == ""  # idle: nothing to draw
    out.truncate(0); out.seek(0)
    view.feed({**ev("thinking", on=True), "id": 1})
    loader.tick()
    assert "thinking" in out.getvalue()
    out.truncate(0); out.seek(0)
    loader.line("hello")
    assert out.getvalue() == ctl.Loader.CLEAR + "hello\n"
    out.truncate(0); out.seek(0)
    view.feed({**ev("heard", text="x"), "id": 2})
    loader.tick()
    assert out.getvalue() == ""


def test_view_leaves_out_time_and_name_while_the_same_speaker_keeps_talking():
    view = ctl.WatchView(color=False)
    events = [ev("heard", text="a"), ev("heard", text="b"),
              ev("said", text="c", what="filler"), ev("said", text="d", what="reply"),
              ev("heard", text="e")]
    out = [line for i, e in enumerate(events, 1) for line in view.feed({**e, "id": i})]
    assert out == ["09:05 You ▸\n  a", "  b",
                   "09:05 Lalein ▸\n  (c)", "  d",
                   "09:05 You ▸\n  e"]


def test_view_names_the_speaker_again_after_another_kind_of_line():
    view = ctl.WatchView(color=False)
    events = [ev("heard", text="a"), ev("tool", label="📅 Check calendar", sub=False),
              ev("heard", text="b")]
    out = [line for i, e in enumerate(events, 1) for line in view.feed({**e, "id": i})]
    assert out[2] == "09:05 You ▸\n  b"


def test_window_command_finds_the_windows_exe_beside_python(tmp_path, monkeypatch):
    (tmp_path / "laleinctl.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(ctl.sys, "executable", str(tmp_path / "python.exe"))
    assert ctl._laleinctl() == str(tmp_path / "laleinctl.exe")


# ---- the display language ----

@pytest.mark.parametrize("event, line", [
    (ev("heard", text="明日の予定は？"), "09:05 あなた ▸\n  明日の予定は？"),
    (ev("said", text="ジムだよ", what="reply"), "09:05 ラレイン ▸\n  ジムだよ"),
    (ev("said", text="いい？", what="question"), "09:05 ❓ 確認: いい？"),
    (ev("confirm", question="q", ok=False, why="timeout"), "09:05 ⌛ 返事なし → 取り消し"),
    (ev("tool", label="📖 Read file: x.md", labels={"ja": "📖 ファイルを読む: x.md", "en": "📖 Read file: x.md"},
        sub=True), "09:05   裏: 📖 ファイルを読む: x.md"),
    (ev("tool", label="📅 Check calendar", sub=False), "09:05   📅 Check calendar"),  # an older daemon's event
    (ev("state", state="paused", text="Paused"), "09:05 ⏸ 一時停止中"),
    (ev("state", state="offline", text="Offline (mic)", reasons=["mic"]), "09:05 📴 オフライン（マイク）"),
    (ev("task", status="failed", summary=""), "09:05 🧵 バックグラウンドの作業が失敗しました"),
])
def test_format_event_in_japanese(event, line):
    assert ctl.format_event(event, color=False, lang="ja") == line


def test_english_tool_lines_pick_the_english_label():
    e = ev("tool", label="📖 Read file: x.md", labels={"ja": "📖 ファイルを読む: x.md", "en": "📖 Read file: x.md"}, sub=False)
    assert ctl.format_event(e, lang="en") == "09:05   📖 Read file: x.md"


def test_view_follows_a_language_switch_from_the_next_line(monkeypatch):
    lang = ["en"]
    monkeypatch.setattr(i18n, "language", lambda config_path=None: lang[0])
    view = ctl.WatchView(color=False)
    assert view.feed(ev("heard", text="a")) == ["09:05 You ▸\n  a"]
    lang[0] = "ja"
    assert view.feed({**ev("heard", text="b"), "id": 2}) == ["  b"]  # same speaker: no name
    assert view.feed({"kind": "live"}) == [ctl.t("live", "ja")] == ["──── ここから最新 ────"]
    assert view.disconnected() == "⏳ ラレインが動いていません。起動を待っています…"


def test_fixed_view_language_and_the_spinner():
    view = ctl.WatchView(color=False, lang="ja")
    view.feed({"kind": "live"})
    view.feed(ev("thinking", on=True))
    out = io.StringIO()
    ctl.Loader(out, view).tick()
    assert "ラレインが考え中…" in out.getvalue()


def test_bar_in_japanese_keeps_its_keys():
    data = ctl.bar_output({"state": "offline", "text": "Offline (mic)", "reasons": ["mic"]}, "ja")
    assert set(data) == {"text", "tooltip", "class"} and data["class"] == "offline"
    assert data["text"].endswith("オフライン（マイク）")
    assert data["tooltip"] == ("ラレイン: オフライン（マイク） — クリック: 会話、右クリック: 設定、"
                               "SUPER+ALT+J: 一時停止/再開")


def test_messages_in_japanese(monkeypatch, capsys):
    monkeypatch.setattr(i18n, "language", lambda config_path=None: "ja")
    assert ctl.main(["dance"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("使い方: laleinctl") and "language" in err
    assert ctl.open_window("nope") == 2
    assert "知らないウィンドウです: 'nope'" in capsys.readouterr().err


def test_status_json_is_not_translated(monkeypatch, capsys):
    monkeypatch.setattr(i18n, "language", lambda config_path=None: "ja")
    code, out, _ = run(monkeypatch, capsys, ["status"], {"state": "paused", "text": "Paused"})
    assert json.loads(out.out) == {"state": "paused", "text": "Paused"}
    code, out, _ = run(monkeypatch, capsys, ["status"], error=FileNotFoundError())
    assert json.loads(out.out) == {"state": "off", "text": "Stopped"}


def test_bare_character_command_starts_the_overlay(monkeypatch):
    calls = []
    monkeypatch.setattr(ctl, "_character_prefs", lambda args: None)
    monkeypatch.setattr(ctl._character, "__defaults__", (None, None, lambda *a: calls.append(a)))  # execve
    monkeypatch.setattr(ctl.platform, "system", lambda: "linux")
    monkeypatch.setattr(ctl.Path, "exists", lambda self: True)
    assert ctl.main(["character"]) == 0
    assert calls and calls[0][1][1:3] == ["-m", "lalein.ui.character_app"]


def test_character_restart_stops_the_old_overlay_and_starts_a_new_one(monkeypatch):
    monkeypatch.setattr(ctl.platform, "system", lambda: "linux")
    ran, spawned = [], []
    gone = iter([0, 1])  # pkill matched; pgrep: still there once, then gone

    def run(argv, **kw):
        ran.append(argv[0])
        rc = 0 if argv[0] == "pkill" else next(gone)
        return subprocess.CompletedProcess(argv, rc)

    monkeypatch.setattr(ctl.time, "sleep", lambda s: None)
    assert ctl.restart_character(run, lambda cmd, **kw: spawned.append((cmd, kw))) == 0
    assert ran == ["pkill", "pgrep", "pgrep"]
    assert spawned[0][0][1:3] == ["-m", "lalein.ui.character_app"]
    assert spawned[0][1]["start_new_session"] is True


def test_character_restart_also_replaces_an_overlay_from_before_the_rename():
    import re

    for cmdline in ("/usr/bin/python3 -m lalein.ui.character_app", "/usr/bin/python3 -m zundamon_jarvis.ui.character_app"):
        assert re.search(ctl.CHARACTER_PATTERN, cmdline)
    assert not re.search(ctl.CHARACTER_PATTERN, "laleinctl character restart")


def test_character_restart_does_nothing_when_none_runs(monkeypatch):
    monkeypatch.setattr(ctl.platform, "system", lambda: "linux")
    spawned = []
    run = lambda argv, **kw: subprocess.CompletedProcess(argv, 1)
    assert ctl.restart_character(run, lambda *a, **k: spawned.append(a)) == 0
    assert spawned == []
    monkeypatch.setattr(ctl.platform, "system", lambda: "windows")
    assert ctl.restart_character(lambda *a, **k: pytest.fail("no pkill off Linux"), None) == 0
    assert ctl.main(["character", "restart"]) == 0


def test_character_show_can_launch_through_a_callback_and_hidden_tells_the_state(character_prefs, monkeypatch):
    from lalein.ui.character import Prefs, load_prefs, save_prefs

    monkeypatch.setattr(ctl, "_character_running", lambda: None)
    monkeypatch.setattr(ctl, "_character", lambda preview: pytest.fail("the callback launches it"))
    save_prefs(character_prefs, Prefs(hidden=True))
    assert ctl.character_hidden() is True
    launched = []
    assert ctl._character_prefs(["show"], launch=lambda: launched.append(1) or 0) == 0
    assert load_prefs(character_prefs).hidden is False and launched == [1]
    assert ctl.character_hidden() is False
    monkeypatch.setattr(ctl, "_character_running", lambda: False)  # not running counts as hidden
    assert ctl.character_hidden() is True


def test_spawn_character_runs_the_ctl_in_the_background(monkeypatch):
    seen = []

    class Proc:
        def wait(self):
            pass

    monkeypatch.setattr(ctl, "_laleinctl", lambda: "ctl")
    monkeypatch.setattr(ctl.subprocess, "Popen", lambda cmd, **kw: seen.append(cmd) or Proc())
    ctl.spawn_character("show")
    ctl.spawn_character_toggle()
    assert seen == [["ctl", "character", "show"], ["ctl", "character", "toggle"]]


def test_set_pitch_and_intonation_send_key_and_value(monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, ["set", "pitch", "-0.1"], {"ok": True})
    assert code == 0 and sent == ["set pitch -0.1"]
    code, out, sent = run(monkeypatch, capsys, ["set", "intonation", "1.2"], {"ok": True})
    assert code == 0 and sent == ["set intonation 1.2"]


def test_usage_lists_pitch_and_intonation():
    assert "pitch" in ctl.USAGE and "intonation" in ctl.USAGE


# ---- allow add|list|remove ----

@pytest.fixture
def cfg(tmp_path, monkeypatch):
    from lalein.core import config

    p = tmp_path / "config.toml"
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    return p


def allow(capsys, *args):
    code = ctl.main(["allow", *args])
    out = capsys.readouterr().out
    return code, json.loads(out)


def test_allow_add_list_remove_roundtrip(cfg, capsys):
    assert allow(capsys, "add", "mcp__Neon__run_sql")[0] == 0
    assert allow(capsys, "add", "Bash:git push *")[0] == 0
    assert allow(capsys, "list") == (0, {"allow": ["mcp__Neon__run_sql", "Bash:git push *"]})
    assert allow(capsys, "remove", "mcp__Neon__run_sql")[0] == 0
    assert allow(capsys, "list") == (0, {"allow": ["Bash:git push *"]})


def test_allow_add_is_idempotent(cfg, capsys):
    allow(capsys, "add", "a__b")
    assert allow(capsys, "add", "a__b")[0] == 0
    assert allow(capsys, "list")[1] == {"allow": ["a__b"]}


def test_allow_remove_missing_returns_error(cfg, capsys):
    code, resp = allow(capsys, "remove", "nope")
    assert code == 2 and "error" in resp


@pytest.mark.parametrize("pattern", ["", "  ", "a\nb", "a\x00b", "Bash:", "Bash", "Monitor", "*", "Bash:*", "Bash:**", "mcp__*", "?", "Bash:* *"])
def test_allow_add_rejects_empty_or_control_chars(cfg, capsys, pattern):
    code, resp = allow(capsys, "add", pattern)
    assert code == 2 and "error" in resp
    assert not cfg.exists() or "allow" not in cfg.read_text(encoding="utf-8")


def test_allow_add_warns_about_wildcards(cfg, capsys):
    assert "note" in allow(capsys, "add", "mcp__Neon__*")[1]
    assert "note" not in allow(capsys, "add", "mcp__Neon__run_sql")[1]


def test_allow_works_without_daemon(cfg, capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("allow must not talk to the daemon")

    monkeypatch.setattr(ctl, "request", boom)
    assert allow(capsys, "add", "a__b")[0] == 0
    assert allow(capsys, "list")[0] == 0


def test_allow_on_broken_config_does_not_overwrite_it(cfg, capsys):
    cfg.write_text("[confirm\nallow = [", encoding="utf-8")
    code, resp = allow(capsys, "add", "a__b")
    assert code == 2 and "error" in resp
    assert cfg.read_text(encoding="utf-8") == "[confirm\nallow = ["


def test_allow_bad_usage_prints_usage(cfg, capsys):
    assert ctl.main(["allow"]) == 2
    assert ctl.main(["allow", "add"]) == 2


def test_usage_mentions_allow():
    assert "allow add" in ctl.USAGE and "allow list" in ctl.USAGE and "allow remove" in ctl.USAGE
