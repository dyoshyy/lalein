"""install.sh against stub binaries on PATH: nothing real is installed or downloaded."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="install.sh is the POSIX installer (Windows has install.ps1)")

SCRIPT = Path(__file__).resolve().parent.parent / "install.sh"
TOOLS = ("sed", "awk", "head", "mkdir", "cat", "cp", "basename", "dirname", "rm", "env", "sh")


def _stub(bin_dir: Path, name: str, body: str) -> None:
    p = bin_dir / name
    p.write_text("#!/bin/sh\n" + body)
    p.chmod(0o755)


class Env:
    def __init__(self, tmp: Path):
        self.home = tmp / "home"
        self.bin = tmp / "bin"
        self.sys = tmp / "sysbin"  # only the plain tools: no real claude/uv/curl leaks in
        self.sys.mkdir()
        for t in TOOLS:
            found = shutil.which(t)
            if found:
                (self.sys / t).symlink_to(found)
        self.log = tmp / "calls.log"
        self.ver = tmp / "installed-version"
        self.home.mkdir()
        self.bin.mkdir()
        self.log.touch()
        self.fail = tmp / "fail-on"  # first line: a command-line prefix that should fail
        log = f'echo "$(basename "$0") $*" >> "{self.log}"\n'
        failcheck = (f'if [ -f "{self.fail}" ] && case "$*" in "$(cat "{self.fail}")"*) true;; *) false;; esac;'
                     ' then exit 1; fi\n')
        _stub(self.bin, "uname", 'case "$1" in -s) echo Darwin;; -m) echo arm64;; esac\n')
        _stub(self.bin, "sw_vers", "echo 14.5\n")
        _stub(self.bin, "claude", "exit 0\n")
        _stub(self.bin, "df", 'echo "Filesystem 1024-blocks Used Available Capacity Mounted"\n'
                              'echo "/dev/x 999 1 99999999 1% /"\n')
        _stub(self.bin, "curl", log + 'case "$*" in\n'
              '  *api.github.com*) echo \'{"tag_name": "v0.1.0", "name": "x"}\';;\n'
              '  *astral.sh*) echo "exit 0";;\nesac\n')
        _stub(self.bin, "uv", log + failcheck +
              'case "$1 $2" in\n'
              f'  "tool dir") echo "{self.home}/.local/bin";;\n'
              f'  "tool install") for a in "$@"; do case "$a" in *archive/refs/tags/*) echo "${{a##*/}}" | sed "s/^v//; s/[.]zip$//" > "{self.ver}";; esac; done;'
              f' cp "{self.bin}/zj-real" "{self.bin}/lalein";;\nesac\n')
        _stub(self.bin, "zj-real", f'''if [ "$1" = "--version" ]; then cat "{self.ver}"; exit 0; fi
echo "lalein $*" >> "{self.log}"
if [ -f "{self.fail}" ] && case "$*" in "$(cat "{self.fail}")"*) true;; *) false;; esac; then exit 1; fi
''')

    def run(self, **extra) -> subprocess.CompletedProcess:
        env = {"PATH": f"{self.bin}:{self.sys}", "HOME": str(self.home), "ZJ_TTY": "/dev/null",
               "LANG": "ja_JP.UTF-8", **extra}
        return subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_second_run_skips_tool_install_and_reruns_setup(env):
    first = env.run()
    assert first.returncode == 0, first.stderr
    calls = env.calls()
    # the release's source zip, under the name it was distributed as (0.5 and before: zundamon-jarvis)
    assert any(c.startswith("uv tool install --force --python 3.12 zundamon-jarvis @ "
                            "https://github.com/dyoshyy/lalein/archive/refs/tags/v0.1.0.zip") for c in calls)
    # the setup page fetches the engine and the model itself, with progress
    zj = [c for c in calls if c.startswith("lalein")]
    assert zj == ["lalein setup"]
    assert "==> " in first.stdout and "ブラウザ" in first.stdout

    env.log.write_text("")
    second = env.run()
    assert second.returncode == 0, second.stderr
    again = env.calls()
    assert not any(c.startswith("uv tool install") for c in again)
    assert "lalein setup" in again  # idempotent: shows the current values
    assert not (env.home / ".local" / "state").exists()


def test_cli_mode_fetches_in_the_terminal_and_runs_the_terminal_wizard(env):
    r = env.run(ZJ_CLI="1", ZJ_TTY=os.devnull)
    assert r.returncode == 0, r.stderr
    zj = [c for c in env.calls() if c.startswith("lalein")]
    assert zj == ["lalein engine install", "lalein models download",
                  "lalein setup --cli"]


def test_install_forces_reinstall_when_version_differs(env):
    env.run(ZJ_VERSION="v0.1.0")
    env.log.write_text("")
    r = env.run(ZJ_VERSION="v0.2.0")
    assert r.returncode == 0, r.stderr
    assert any(c.startswith("uv tool install --force --python 3.12") and c.endswith("/v0.2.0.zip") for c in env.calls())


def test_install_refuses_intel_mac(env):
    _stub(env.bin, "uname", 'case "$1" in -s) echo Darwin;; -m) echo x86_64;; esac\n')
    r = env.run()
    assert r.returncode != 0
    assert "Apple Silicon" in r.stdout + r.stderr
    assert not any(c.startswith("uv ") for c in env.calls())


def test_install_refuses_old_macos(env):
    _stub(env.bin, "sw_vers", "echo 13.6\n")
    r = env.run()
    assert r.returncode != 0
    assert "macOS 14" in r.stdout + r.stderr
    assert env.calls() == []


def _linux(env, gpu=True, systemd=True):
    _stub(env.bin, "uname", 'case "$1" in -s) echo Linux;; -m) echo x86_64;; esac\n')
    _stub(env.bin, "nvidia-smi", "echo 'GPU 0: NVIDIA'\n" if gpu else "exit 9\n")
    _stub(env.bin, "systemctl", "exit 0\n" if systemd else "echo 'Failed to connect to bus' >&2; exit 1\n")


def test_linux_installs_with_one_line_too(env):
    _linux(env)
    r = env.run(ZJ_VERSION="v0.7.0")
    assert r.returncode == 0, r.stderr
    calls = env.calls()
    assert "uv tool install --force --python 3.12 lalein @ https://github.com/dyoshyy/lalein/archive/refs/tags/v0.7.0.zip" in calls
    assert [c for c in calls if c.startswith("lalein")] == ["lalein setup"]


def test_linux_needs_a_systemd_user_session(env):
    _linux(env, systemd=False)
    r = env.run()
    assert r.returncode != 0 and "systemd" in r.stdout + r.stderr
    assert not any(c.startswith("uv ") for c in env.calls())


def test_linux_without_an_nvidia_gpu_installs_for_the_cpu(env):
    _linux(env, gpu=False)
    r = env.run(ZJ_VERSION="v0.7.0")
    assert r.returncode == 0, r.stderr
    assert "CPU" in r.stdout
    assert [c for c in env.calls() if c.startswith("lalein")] == ["lalein setup"]


def test_linux_on_arm_is_refused(env):
    _linux(env)
    _stub(env.bin, "uname", 'case "$1" in -s) echo Linux;; -m) echo aarch64;; esac\n')
    r = env.run()
    assert r.returncode != 0 and "x86_64" in r.stdout + r.stderr


def test_no_git_is_needed(env):
    assert not (env.bin / "git").exists()  # the release zip, not git+https
    assert env.run().returncode == 0


def test_install_stops_without_claude(env):
    (env.bin / "claude").unlink()
    r = env.run()
    assert r.returncode != 0
    assert "claude" in r.stdout + r.stderr
    assert not any(c.startswith("uv ") for c in env.calls())


def test_install_stops_when_disk_below_8gb(env):
    _stub(env.bin, "df", 'echo "Filesystem 1024-blocks Used Available Capacity Mounted"\n'
                         'echo "/dev/x 999 1 1000000 99% /"\n')
    r = env.run()
    assert r.returncode != 0
    assert "8 GB" in r.stdout + r.stderr


def test_install_reports_failed_step(env):
    env.fail.write_text("models download")
    r = env.run(ZJ_CLI="1")
    assert r.returncode != 0
    assert "モデル" in r.stderr  # the failed step's name
    assert "もう一度" in r.stderr
    assert "lalein setup --cli" not in env.calls()
    # a rerun just runs the idempotent steps again and now gets through
    env.fail.unlink()
    env.log.write_text("")
    r2 = env.run(ZJ_CLI="1")
    assert r2.returncode == 0, r2.stderr
    again = env.calls()
    assert "lalein models download" in again
    assert "lalein setup --cli" in again


def test_unfinished_setup_page_says_how_to_continue(env):
    env.fail.write_text("setup")
    r = env.run()
    assert r.returncode != 0
    assert "lalein setup を実行すると、続きから" in r.stderr
    assert "完了しました" not in r.stdout


def test_install_uses_zj_version_without_asking_github(env):
    r = env.run(ZJ_VERSION="v9.9.9")
    assert r.returncode == 0, r.stderr
    assert any(c.endswith("lalein @ https://github.com/dyoshyy/lalein/archive/refs/tags/v9.9.9.zip") for c in env.calls())
    assert not any("api.github.com" in c for c in env.calls())


def test_install_explains_when_latest_release_unavailable(env):
    _stub(env.bin, "curl", "exit 22\n")
    r = env.run()
    assert r.returncode != 0
    assert "ZJ_VERSION=v0.1.0" in r.stdout + r.stderr


def test_install_fails_loudly_when_uv_installer_leaves_no_uv(env):
    (env.bin / "uv").unlink()
    r = env.run()
    assert r.returncode != 0  # the stub installer installs nothing, so the step must fail loudly
    assert "uv" in r.stderr


def test_cli_setup_without_tty_tells_user(env):
    r = env.run(ZJ_CLI="1", ZJ_TTY="/nonexistent/tty")
    assert r.returncode == 0
    assert "lalein setup --cli" in r.stdout
    assert "lalein setup --cli" not in env.calls()


def test_setup_page_needs_no_tty(env):
    r = env.run(ZJ_TTY="/nonexistent/tty")
    assert r.returncode == 0, r.stderr
    assert "lalein setup" in env.calls()


def test_dry_run_prints_without_running(env):
    r = env.run(ZJ_DRY_RUN="1", ZJ_VERSION="v0.1.0")
    assert r.returncode == 0, r.stderr
    assert "uv tool install" in r.stdout and "[dry-run] lalein setup" in r.stdout
    assert "engine install" not in r.stdout
    r = env.run(ZJ_DRY_RUN="1", ZJ_VERSION="v0.1.0", ZJ_CLI="1")
    assert "engine install" in r.stdout and "setup --cli" in r.stdout
    assert not any(c.startswith(("uv tool install", "lalein")) for c in env.calls())


def test_install_sh_passes_shellcheck():
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck is not installed")
    r = subprocess.run(["shellcheck", str(SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_the_macos_git_shim_does_not_matter(env):
    _stub(env.bin, "git", "exit 1\n")  # /usr/bin/git without the command line tools
    r = env.run()
    assert r.returncode == 0, r.stderr
    assert "xcode-select" not in r.stdout + r.stderr


def test_install_finds_claude_in_local_bin(env):
    (env.bin / "claude").unlink()
    (env.home / ".local" / "bin").mkdir(parents=True)
    _stub(env.home / ".local" / "bin", "claude", "exit 0\n")
    r = env.run()
    assert r.returncode == 0, r.stderr


def test_install_explains_rosetta(env):
    _stub(env.bin, "uname", 'case "$1" in -s) echo Darwin;; -m) echo x86_64;; esac\n')
    _stub(env.bin, "sysctl", "echo 1\n")
    r = env.run()
    assert r.returncode != 0
    assert "Rosetta" in r.stdout + r.stderr


def test_children_do_not_read_the_script_from_stdin(env):
    # `curl | sh`: stdin is the script itself; a child that reads stdin would swallow the rest of it
    _stub(env.bin, "zj-real", f'''if [ "$1" = "--version" ]; then cat "{env.ver}"; exit 0; fi
echo "lalein $*" >> "{env.log}"
cat > /dev/null
''')
    env_vars = {"PATH": f"{env.bin}:{env.sys}", "HOME": str(env.home), "ZJ_TTY": "/dev/null", "LANG": "ja_JP.UTF-8"}
    r = subprocess.run(f'cat "{SCRIPT}" | sh', shell=True, env=env_vars, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "==> 完了しました" in r.stdout


def test_truncated_script_runs_nothing(env, tmp_path):
    cut = tmp_path / "cut.sh"
    cut.write_text(SCRIPT.read_text().rsplit("main", 1)[0][:-200])
    r = subprocess.run(["sh", str(cut)], env={"PATH": f"{env.bin}:{env.sys}", "HOME": str(env.home)},
                       capture_output=True, text=True)
    assert env.calls() == []


def test_messages_are_english_when_the_locale_is_not_japanese(env):
    r = env.run(LANG="en_US.UTF-8")
    assert r.returncode == 0, r.stderr
    assert "==> Checking your system" in r.stdout and "==> Done" in r.stdout
    assert not any("\u3040" <= ch <= "\u30ff" for ch in r.stdout)  # no kana left


def test_lc_all_and_zj_lang_decide_the_language(env):
    assert "環境を確認しています" in env.run(LANG="en_US.UTF-8", LC_ALL="ja_JP.UTF-8").stdout
    assert "Checking your system" in env.run(LANG="ja_JP.UTF-8", LC_ALL="C").stdout
    assert "Checking your system" in env.run(ZJ_LANG="en").stdout
    assert "Checking your system" in env.run(LANG="").stdout  # no locale at all: English


def test_english_failure_names_the_step_and_says_rerun(env):
    env.fail.write_text("tool install")
    r = env.run(LANG="C.UTF-8")
    assert r.returncode == 1
    assert "==> Failed: Installing lalein" in r.stderr
    assert "run the same command again" in r.stderr
