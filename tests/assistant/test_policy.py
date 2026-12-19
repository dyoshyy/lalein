from pathlib import Path

import pytest

from lalein.assistant.policy import describe_action, needs_confirmation, parse_confirmation

R = Path("/home/alice/notes")


def bash(cmd: str) -> bool:
    return needs_confirmation("Bash", {"command": cmd}, R)


# ---- Bash: deleting files or data asks ----

@pytest.mark.parametrize("cmd", [
    "rm -rf build",
    "rm x",
    "rmdir empty",
    "shred -u secret.txt",
    "unlink link",
    "find . -name '*.tmp' -delete",
    "find . -type f -exec rm {} \\;",
    "find . -exec rm -f {} +",
    "find . -execdir rm {} \\;",
    "find . -ok rm {} \\;",
    "git clean -fd",
    "git -C sub clean -fdx",
    "git reset --hard HEAD~1",
    "git reset --hard",
    "git branch -D feature",
    "git branch --delete --force feature",
    "git branch -df feature",
    "git push origin --delete feature",
    "git push -d origin feature",
    "git push origin :feature",
    "trash old.txt",
    "trash-put old.txt",
    "gio trash old.txt",
    "gio remove old.txt",
    "truncate -s 0 app.log",
    "dd if=/dev/zero of=/dev/sda bs=1M",
    "mkfs.ext4 /dev/sdb1",
    "mkfs -t ext4 /dev/sdb1",
])
def test_bash_delete_asks(cmd):
    assert bash(cmd)


# Same deletions, hidden behind operators, wrappers, quoting and substitutions.
@pytest.mark.parametrize("cmd", [
    "ls; rm x",
    "ls && rm x",
    "false || rm x",
    "ls & rm x",
    "ls\nrm x",
    "cd /tmp; rm -rf build",
    "ls | xargs rm",
    "find . -name '*.log' | xargs -I{} rm {}",
    "find . -name '*.log' | xargs -I {} rm {}",
    "find . -print0 | xargs -0 -n 1 rm -f",
    "echo $(rm x)",
    "echo `rm x`",
    'echo "$(rm x)"',
    "cat <(rm x)",
    "(cd build && rm -rf *)",
    "{ rm x; }",
    "if true; then rm x; fi",
    'for f in *.log; do rm "$f"; done',
    "while read f; do rm \"$f\"; done < list",
    "bash -c 'rm -rf build'",
    'sh -c "ls; rm x"',
    "zsh -lc 'rm x'",
    "eval rm x",
    "eval 'rm x'",
    "env rm x",
    "env FOO=1 rm x",
    "env -i PATH=/bin rm x",
    "FOO=1 rm x",
    "/bin/rm x",
    "/usr/bin/rm -rf x",
    "command rm x",
    "builtin command rm x",
    "exec rm x",
    "\\rm x",
    "'rm' x",
    '"rm" x',
    "r\\m x",
    "$'rm' x",
    "r''m x",
    "nohup rm -rf x &",
    "nice -n 10 rm x",
    "timeout 5 rm x",
    "time rm x",
    "watch -n 1 rm x",
    "busybox rm x",
    "ssh host 'rm -rf /tmp/x'",
    "ssh -p 22 host rm -rf /tmp/x",
    "watch 'rm x'",
    'bash -c "rm a"',
    "bash -c rm",
    "env -S 'rm x'",
    'echo "$(rm x)"',
    'echo "`rm x`"',
    'echo "a $(echo "b"; rm x) c"',
    'echo "$(echo $(rm x))"',
    "find . -exec sh -c 'rm \"$1\"' _ {} \\;",
    "ls | xargs sh -c 'rm x'",
    'flock /tmp/l -c "rm x"',
    "timeout 5 bash -c 'rm x'",
    "ls 2>/dev/null; rm x",
    "echo done >log&&rm x",
    "git commit -m wip && git reset --hard origin/main",
])
def test_bash_delete_evasions_ask(cmd):
    assert bash(cmd)


# ---- Bash: privilege and force push ask ----

@pytest.mark.parametrize("cmd", [
    "sudo ls",
    "sudo -u root ls",
    "sudo pacman -Syu",
    "echo x | sudo tee /etc/hosts",
    "ls && sudo systemctl restart foo",
    "env sudo ls",
    "/usr/bin/sudo ls",
    "bash -c 'sudo ls'",
    "echo $(sudo cat /etc/shadow)",
    "doas ls",
    "pkexec ls",
    "run0 ls",
    "su -c 'ls' root",
])
def test_bash_privilege_asks(cmd):
    assert bash(cmd)


@pytest.mark.parametrize("cmd", [
    "git push --force",
    "git push -f origin main",
    "git push --force-with-lease",
    "git push --force-with-lease=main:abc origin main",
    "git push -fu origin main",
    "git push origin +main",
    "git -C repo push --force",
    "git push origin HEAD:+main",
    "git push origin +HEAD:main",
    "git push --mirror",
    "git push --mirror origin",
    "git commit -m x && git push --force",
    "bash -c 'git push -f'",
])
def test_bash_force_push_asks(cmd):
    assert bash(cmd)


# ---- Bash: everything else runs without asking ----

@pytest.mark.parametrize("cmd", [
    "find . -name x",
    "find notes -name '*.md'",
    "find . -name '*.py' -exec grep -l foo {} +",
    "ls | wc -l",
    "ls -la",
    "ls *.py",
    "git status",
    "git log --oneline -5",
    "git diff HEAD~1",
    "git commit -m x",
    "git commit -m 'remove old notes'",
    'git commit -m "rm old"',
    "git commit -m 'a; rm b'",
    "git commit -m 'fix; sudo x && git push --force'",
    'echo "rm foo"',
    'gh pr create --title "rm x" --body "drop; rm -rf build"',
    "echo 'echo $(rm x)'",
    "echo '`rm x`'",
    "cat <<< 'rm x'",
    "git push origin HEAD:main",
    "git push origin main:refs/heads/main",
    "git add -A && git commit -m 'fix: x'",
    "git push",
    "git push origin main",
    "git push -u origin feature",
    "git branch -d merged",
    "git branch -m old new",
    "git reset --soft HEAD~1",
    "git reset HEAD file.txt",
    "git checkout -b feature",
    "mkdir -p a && cp x a/",
    "cp -r a b",
    "mv a b",
    "echo hi > out.txt",
    "echo hi >> log.txt",
    "echo hi > rm",
    "ls 2>/dev/null",
    "ls > out.txt 2>&1",
    "cat <<EOF > notes.txt\nhello\nEOF",
    "npm install",
    "npm run build && npm test",
    "python script.py",
    "python -c 'print(1)'",
    "uv run pytest -q 2>&1 | tail -3",
    "grep -r rm src",
    "cat x | grep rm",
    'ls | grep "rm"',
    "man rm",
    "which rm",
    "command -v rm",
    "echo 'use rm carefully'",
    "sed -i 's/x/rm/' file.txt",
    "dd if=disk.img bs=1M count=1",
    "for f in *.md; do echo $f; done",
    "curl -s https://example.com | jq .",
    "docker ps",
    "git status; git diff",
    "grep -c '#' notes/x.md",
    "ls a#; echo b",
    "chmod +x run.sh && ./run.sh",
    "cat 'unterminated",
    "",
])
def test_bash_plain_commands_do_not_ask(cmd):
    assert not bash(cmd)


def test_bash_without_command_does_not_ask():
    assert not needs_confirmation("Bash", {}, R)


# ---- Monitor uses the same command rules ----

@pytest.mark.parametrize("inp,exp", [
    ({"command": "tail -f log | grep --line-buffered ERROR", "description": "x"}, False),
    ({"command": "tail -f log | sh", "description": "x"}, False),
    ({"ws": {"url": "wss://example.com/s"}, "description": "x"}, False),
    ({"description": "no command"}, False),
    ({"command": "while true; do rm -f /tmp/x; sleep 1; done", "description": "x"}, True),
    ({"command": "sudo journalctl -f", "description": "x"}, True),
])
def test_monitor(inp, exp):
    assert needs_confirmation("Monitor", inp, R) is exp


# ---- File tools: anywhere, no questions ----

@pytest.mark.parametrize("tool,inp", [
    ("Write", {"file_path": "/home/alice/.bashrc"}),
    ("Edit", {"file_path": "/home/alice/.claude/settings.json"}),
    ("Write", {"file_path": str(R / "notes/memo.md")}),
    ("Write", {"file_path": str(R / "../lalein/x.py")}),
    ("Edit", {"file_path": str(R / ".git/config")}),
    ("Write", {"file_path": str(R / ".claude/settings.json")}),
    ("Write", {"file_path": str(R / ".mcp.json")}),
    ("MultiEdit", {"file_path": "/etc/hosts"}),
    ("NotebookEdit", {"notebook_path": "/tmp/n.ipynb"}),
    ("Write", {}),
    ("Write", {"file_path": str(R / "a\x00b.md")}),
    ("Edit", {"file_path": "~nosuchuser_xyz/x"}),
    ("Read", {"file_path": "/etc/hosts"}),
])
def test_file_tools_do_not_ask(tool, inp):
    assert not needs_confirmation(tool, inp, R)


# ---- Built-ins: only the outward ones ask ----

@pytest.mark.parametrize("tool,inp", [
    ("RemoteTrigger", {}),
    ("PushNotification", {}),
    ("Artifact", {"action": "delete", "url": "https://claude.ai/artifact/x"}),
    ("ArtifactData", {"action": "delete", "collection": "c", "doc_id": "d"}),
])
def test_outward_builtins_ask(tool, inp):
    assert needs_confirmation(tool, inp, R)


@pytest.mark.parametrize("tool", [
    "Glob", "Grep", "WebFetch", "WebSearch", "Agent", "Task", "Skill", "ToolSearch", "TodoWrite",
    "LSP", "TaskStop", "ExitPlanMode", "AskUserQuestion", "CronCreate", "CronDelete", "DesignSync",
    "ExitWorktree", "EnterWorktree", "Workflow", "SomeFutureTool", "Artifact", "ArtifactData",
])
def test_other_builtins_do_not_ask(tool):
    assert not needs_confirmation(tool, {}, R)


def test_artifact_publish_does_not_ask():
    assert not needs_confirmation("Artifact", {"action": "publish", "file_path": "/tmp/x.html"}, R)


# ---- MCP: only send / calendar / delete / money / SQL ask ----

@pytest.mark.parametrize("tool", [
    # sending mail or messages to people
    "mcp__claude_ai_Gmail__send_message",
    "mcp__claude_ai_Gmail__reply",
    "mcp__claude_ai_Gmail__forward",
    "mcp__claude_ai_Google_Drive__share_file",
    "mcp__claude_ai_Notion__notion-create-comment",
    "mcp__claude_ai_Notion__notion-update-comment",
    "mcp__claude_ai_Notion__notion-send-message-to-session",
    "mcp__claude_ai_Slack__slack_send_message",
    "mcp__claude_ai_Slack__slack_post_message",
    "mcp__claude_ai_Slack__slack_reply_to_thread",
    "mcp__claude_ai_Slack__slack_schedule_message",
    "mcp__claude_ai_Slack__chat_postMessage",
    # calendar changes
    "mcp__claude_ai_Google_Calendar__create_event",
    "mcp__claude_ai_Google_Calendar__update_event",
    "mcp__claude_ai_Google_Calendar__delete_event",
    "mcp__claude_ai_Google_Calendar__respond_to_event",
    "mcp__claude_ai_Notion__notion-calendar-create-events",
    "mcp__claude_ai_Notion__notion-calendar-update-events",
    "mcp__claude_ai_Notion__notion-calendar-cancel-events",
    # deleting data
    "mcp__claude_ai_Gmail__trash_message",
    "mcp__claude_ai_Gmail__trash_thread",
    "mcp__claude_ai_Gmail__delete_draft",
    "mcp__claude_ai_Gmail__delete_label",
    "mcp__claude_ai_Google_Drive__trash_file",
    "mcp__claude_ai_Notion__notion-delete-pages",
    "mcp__claude_ai_Notion__notion-delete-databases",
    "mcp__claude_ai_Notion__notion-delete-comment",
    "mcp__claude_ai_Claude_Docs__delete",
    "mcp__Neon__delete_branch",
    "mcp__Neon__delete_project",
    "mcp__Neon__delete_storage_objects_by_prefix",
    "mcp__Neon__reset_from_parent",
    "mcp__some__dropTable",
    "mcp__some__remove_item",
    # SQL can delete data
    "mcp__Neon__run_sql",
    "mcp__Neon__run_sql_transaction",
    "mcp__Neon__explain_sql_statement",
    "mcp__Neon__complete_database_migration",
    # money
    "mcp__claude_ai_freee__freee_api_post",
    "mcp__claude_ai_freee__freee_api_put",
    "mcp__claude_ai_freee__freee_api_patch",
    "mcp__claude_ai_freee__freee_api_delete",
    "mcp__shop__purchase_item",
    "mcp__stripe__create_payment",
    "mcp__bank__transfer_funds",
])
def test_mcp_confirm_categories_ask(tool):
    assert needs_confirmation(tool, {}, R)


@pytest.mark.parametrize("tool", [
    "mcp__claude_ai_Google_Calendar__list_events",
    "mcp__claude_ai_Google_Calendar__get_event",
    "mcp__claude_ai_Google_Calendar__search_events",
    "mcp__claude_ai_Google_Calendar__suggest_time",
    "mcp__claude_ai_Google_Calendar__list_calendars",
    "mcp__claude_ai_Gmail__search_threads",
    "mcp__claude_ai_Gmail__get_thread",
    "mcp__claude_ai_Gmail__get_message",
    "mcp__claude_ai_Gmail__create_draft",
    "mcp__claude_ai_Gmail__update_draft",
    "mcp__claude_ai_Gmail__label_message",
    "mcp__claude_ai_Gmail__update_message_labels",
    "mcp__claude_ai_Gmail__untrash_thread",
    "mcp__claude_ai_Gmail__create_label",
    "mcp__claude_ai_Google_Drive__create_file",
    "mcp__claude_ai_Google_Drive__update_file",
    "mcp__claude_ai_Google_Drive__copy_file",
    "mcp__claude_ai_Google_Drive__read_file_content",
    "mcp__claude_ai_Notion__notion-create-pages",
    "mcp__claude_ai_Notion__notion-update-page",
    "mcp__claude_ai_Notion__notion-move-pages",
    "mcp__claude_ai_Notion__notion-restore-pages",
    "mcp__claude_ai_Notion__notion-get-comments",
    "mcp__claude_ai_Notion__notion-fetch",
    "mcp__claude_ai_Notion__notion-calendar-list-events",
    "mcp__claude_ai_Claude_Docs__batch",
    "mcp__claude_ai_Claude_Docs__update",
    "mcp__Neon__create_branch",
    "mcp__Neon__list_branch_computes",
    "mcp__Neon__describe_project",
    "mcp__Neon__start_postgres_endpoint",
    "mcp__Neon__prepare_database_migration",
    "mcp__claude_ai_freee__freee_api_get",
    "mcp__claude_ai_freee__freee_api_list_paths",
    "mcp__claude_ai_freee__freee_set_current_company",
    "mcp__claude_ai_freee__freee_clear_auth",
    "mcp__claude-in-chrome__navigate",
    "mcp__claude-in-chrome__tabs_close_mcp",
    "mcp__stripe__list_payments",
    "mcp__postgres__query",
    "mcp__x__do_thing",
])
def test_mcp_other_tools_do_not_ask(tool):
    assert not needs_confirmation(tool, {}, R)


def test_malformed_mcp_name_asks():
    assert needs_confirmation("mcp__broken", {}, R)


# ---- describe_action: one plain spoken question ----

def test_describe_calendar_event():
    d = describe_action("mcp__claude_ai_Google_Calendar__create_event",
                        {"summary": "ジム", "start": {"dateTime": "2026-10-25T08:30:00+09:00"}})
    assert "ジム" in d and "10月25日" in d and d.endswith("いい？")


def test_describe_calendar_event_flat_start_time():
    d = describe_action("mcp__claude_ai_Google_Calendar__create_event",
                        {"summary": "テスト", "startTime": "2026-10-25T10:00:00"})
    assert "テスト" in d and "10月25日" in d and "10時" in d and d.endswith("いい？")


@pytest.mark.parametrize("cmd,expected", [
    ("rm -rf build", "rm で build を消すけど、いい？"),
    ("ls && rm x", "rm で x を消すけど、いい？"),
    ("sudo pacman -Syu", "sudo で pacman -Syu を実行するけど、いい？"),
    ("git push --force", "強制プッシュするけど、いい？"),
    ("rm -f /tmp/h_*.db", "rm で tmp の h スター.db を消すけど、いい？"),
    ("cd x && rm -rf /var/log/app/old.log /var/log/app/new.log", "rm で app の old.log と app の new.log を消すけど、いい？"),
    ("rm -rf build/out_dir/*", "rm で out dir の スター を消すけど、いい？"),
])
def test_describe_bash_exact(cmd, expected):
    assert describe_action("Bash", {"command": cmd}) == expected


@pytest.mark.parametrize("cmd,word", [
    ("find . -name '*.tmp' -delete", "消す"),
    ("git clean -fd", "消す"),
    ("git reset --hard HEAD~1", "捨てる"),
    ("git branch -D feature", "feature"),
    ("git push origin --delete feature", "消す"),
    ("mkfs.ext4 /dev/sdb1", "初期化"),
    ("dd if=/dev/zero of=/dev/sda", "上書き"),
    ("trash old.txt", "ゴミ箱"),
    ("truncate -s 0 app.log", "app.log"),
    ("rm -rf *", "消す"),
    ("echo hi", "実行"),
])
def test_describe_bash_categories(cmd, word):
    d = describe_action("Bash", {"command": cmd})
    assert word in d and d.endswith("いい？")


def test_describe_gmail_send_names_recipient():
    d = describe_action("mcp__claude_ai_Gmail__send_message", {"to": ["tanaka@example.com"], "subject": "見積"})
    assert "tanakaさんに" in d and "見積" in d and "送る" in d and d.endswith("いい？")


@pytest.mark.parametrize("tool,word", [
    ("mcp__claude_ai_Notion__notion-create-comment", "コメント"),
    ("mcp__claude_ai_Slack__slack_send_message", "メッセージ"),
    ("mcp__claude_ai_Google_Drive__trash_file", "ゴミ箱"),
    ("mcp__claude_ai_Notion__notion-delete-pages", "消す"),
    ("mcp__Neon__run_sql", "SQL"),
    ("mcp__claude_ai_freee__freee_api_post", "freee"),
    ("mcp__claude_ai_Google_Drive__share_file", "共有"),
    ("RemoteTrigger", "リモート"),
    ("PushNotification", "通知"),
    ("Artifact", "消す"),
])
def test_describe_other_categories(tool, word):
    d = describe_action(tool, {"action": "delete"} if tool == "Artifact" else {})
    assert word in d and d.endswith("いい？")


@pytest.mark.parametrize("tool,inp", [
    ("mcp__claude_ai_Google_Calendar__delete_event", {"eventId": "abc"}),
    ("mcp__claude_ai_Gmail__send_message", {"to": ["a_b@example.com"], "subject": "見積"}),
    ("mcp__claude_ai_Gmail__reply", {}),
    ("mcp__claude_ai_Gmail__trash_thread", {}),
    ("Write", {"file_path": "/home/alice/.bashrc"}),
    ("Bash", {"command": "rm -rf build/out_dir/*"}),
    ("Bash", {"command": "sudo cp a_b /etc/x#y"}),
    ("Bash", {"command": "find . -exec rm {} \\;"}),
    ("mcp__claude_ai_Notion__notion-update-page", {}),
    ("mcp__Neon__delete_branch", {}),
])
def test_describe_is_plain_spoken_question(tool, inp):
    d = describe_action(tool, inp)
    assert d.endswith("いい？")
    for bad in ("_", "/", "http", "*", "`", "#", "{", "}", "\\"):
        assert bad not in d


def test_describe_write_names_parent_dir():
    assert describe_action("Write", {"file_path": "/home/alice/.bashrc"}) == "「alice の .bashrc」を書き換えるけど、いい？"


def test_describe_long_path_is_truncated():
    d = describe_action("Bash", {"command": "rm " + "/a/" + "x" * 80})
    assert len(d) < 60 and d.endswith("いい？")


def test_describe_unknown_tool_falls_back():
    assert describe_action("mcp__x__do_thing", {}).endswith("いい？")


# ---- parse_confirmation ----

@pytest.mark.parametrize("t,exp", [("うん", "yes"), ("いいよ", "yes"), ("お願い", "yes"), ("OK", "yes"),
    ("だめ", "no"), ("やめて", "no"), ("ちょっと待って", "no"), ("いや", "no"),
    ("今日の天気どう？", "unclear")])
def test_parse_confirmation(t, exp):
    assert parse_confirmation(t) == exp


@pytest.mark.parametrize("t,exp", [
    ("はい、お願いします。", "yes"), ("オッケー", "yes"), ("ｏｋ", "yes"), ("うん、いいよ", "yes"),
    ("いいえ", "no"), ("いいや", "no"), ("ダメ", "no"), ("キャンセルで", "no"),
    ("うーん、やっぱりやめとく", "no"), ("", "unclear"),
    ("いいよ、あと明日の天気と来週の予定も全部教えてくれる？", "unclear"),  # long = not a plain yes
])
def test_parse_confirmation_more(t, exp):
    assert parse_confirmation(t) == exp


# ---- the allow list: [confirm] allow = [...] ----

def allowed(tool: str, inp: dict, *patterns: str) -> bool:
    """True when the allow list lets the call run without asking."""
    return not needs_confirmation(tool, inp, R, allow=patterns)


# Specific patterns standing in for "allow everything" (which the allow list itself refuses).
EVERYTHING = tuple(f"Bash:{c} *" for c in ("sudo doas bash env eval git echo sed perl cp mv python3 cat curl wget tar "
                                           "tee uv laleinctl rm /home/a/.local/bin/laleinctl C:Users*").split())


def allowed_bash(cmd: str, *patterns: str) -> bool:
    return allowed("Bash", {"command": cmd}, *patterns)


def test_allow_mcp_tool_name_skips_confirmation():
    sql = {"query": "delete from t"}
    assert needs_confirmation("mcp__Neon__run_sql", sql, R)
    assert allowed("mcp__Neon__run_sql", sql, "mcp__Neon__run_sql")


def test_allow_mcp_glob_matches_whole_server():
    assert allowed("mcp__Neon__run_sql", {}, "mcp__Neon__*")
    assert allowed("mcp__Neon__delete_project", {}, "mcp__Neon__*")
    assert not allowed("mcp__claude_ai_Gmail__send_message", {}, "mcp__Neon__*")


def test_allow_is_case_sensitive():
    assert not allowed("mcp__Neon__run_sql", {}, "mcp__neon__run_sql")
    assert not allowed_bash("rm -rf /tmp/x", "Bash:RM *")


def test_allow_does_not_affect_unlisted_tools():
    assert not allowed("mcp__claude_ai_Gmail__send_message", {}, "mcp__Neon__run_sql")
    assert not allowed("RemoteTrigger", {}, "mcp__Neon__run_sql")


def test_allow_bash_glob_matches_single_command():
    assert allowed_bash("git push origin main", "Bash:git push *")
    assert allowed_bash("rm -rf /tmp/build-1", "Bash:rm -rf /tmp/build*")


def test_allow_bash_does_not_match_other_commands():
    assert not allowed_bash("rm -rf /tmp/other", "Bash:rm -rf /tmp/build*")
    assert not allowed_bash("git clean -fd", "Bash:git push *")


@pytest.mark.parametrize("cmd", [
    "rm -rf /tmp/x; echo hi",
    "rm -rf /tmp/x && echo hi",
    "rm -rf /tmp/x || echo hi",
    "rm -rf /tmp/x | cat",
    "rm -rf /tmp/x & echo hi",
    "rm -rf /tmp/x\necho hi",
])
def test_allow_bash_rejects_compound_commands(cmd):
    assert not allowed_bash(cmd, "Bash:rm *")


@pytest.mark.parametrize("cmd", [
    'rm -rf "$(echo /tmp/x)"',
    "rm -rf $(echo /tmp/x)",
    "rm -rf `echo /tmp/x`",
    'rm -rf "`echo /tmp/x`"',
])
def test_allow_bash_rejects_command_substitution_and_backticks(cmd):
    assert not allowed_bash(cmd, "Bash:rm *")


@pytest.mark.parametrize("cmd", [
    "(rm -rf /tmp/x)",
    "rm -rf /tmp/x > /tmp/out",
    "rm -rf /tmp/x 2>&1",
    "rm -rf /tmp/x < /dev/null",
])
def test_allow_bash_rejects_subshell_and_redirect(cmd):
    assert not allowed_bash(cmd, "Bash:rm *")


def test_allow_bash_quoted_separator_is_one_command():
    assert allowed_bash('rm -rf "/tmp/a;b"', "Bash:rm *")
    assert allowed_bash("rm -rf '/tmp/a && b'", "Bash:rm *")


def test_allow_bash_line_continuation_cannot_bypass():
    assert allowed_bash("git push \\\norigin main", "Bash:git push origin main")
    assert not allowed_bash("git push \\\n; rm -rf x", "Bash:git push *")


@pytest.mark.parametrize("cmd", [
    "sudo rm -rf /tmp/x",
    "doas rm /tmp/x",
    "bash -c 'sudo rm /tmp/x'",
    "env sudo rm /tmp/x",
    "sudo git push origin main",
])
def test_allow_never_skips_sudo(cmd):
    assert not allowed_bash(cmd, *EVERYTHING)


@pytest.mark.parametrize("cmd", [
    "git push -f origin main",
    "git push --force origin main",
    "git push --force-with-lease origin main",
    "git push origin +main",
    "git push origin main:+dst",
    "git -C x push -f",
    "git push --mirror",
])
def test_allow_never_skips_force_push(cmd):
    assert not allowed_bash(cmd, *EVERYTHING)


def test_allow_never_skips_unknown_depth():
    deep = "echo hi"
    for _ in range(12):
        deep = f"eval '{deep}'"
    assert not allowed_bash(deep, *EVERYTHING)


@pytest.mark.parametrize("cmd", [
    "laleinctl allow add mcp__x__y",
    "/home/a/.local/bin/laleinctl allow add 'Bash:rm *'",
    "C:\\Users\\a\\laleinctl.exe allow add x",
    "env laleinctl allow add x",
    "bash -c 'laleinctl allow add x'",
    "uv run laleinctl allow add x",
])
def test_allow_never_skips_laleinctl_allow_add(cmd):
    assert not allowed_bash(cmd, *EVERYTHING)
    assert needs_confirmation("Bash", {"command": cmd}, R)


def test_allow_list_and_remove_need_no_confirmation():
    assert not bash("laleinctl allow list")
    assert not bash("laleinctl allow remove mcp__x__y")


def test_allow_add_is_described_as_an_allow_list_edit():
    assert "許可" in describe_action("Bash", {"command": "laleinctl allow add mcp__x__y"})


def test_allow_can_override_delete_but_only_for_single_command():
    assert needs_confirmation("Bash", {"command": "rm -rf /tmp/x1"}, R)
    assert allowed_bash("rm -rf /tmp/x1", "Bash:rm -rf /tmp/x*")
    assert not allowed_bash("rm -rf /tmp/x1 && rm -rf ~", "Bash:rm -rf /tmp/x*")


@pytest.mark.parametrize("pattern", ["Bash", "Monitor", "*", "Bash*", "Mon*"])
def test_bare_bash_pattern_is_ignored(pattern):
    assert not allowed_bash("rm -rf /tmp/x", pattern)
    assert not allowed("Monitor", {"command": "rm -rf /tmp/x"}, pattern)


def test_monitor_ignores_bash_patterns():
    assert not allowed("Monitor", {"command": "rm -rf /tmp/x1"}, "Bash:rm -rf /tmp/x*")


def test_monitor_still_asks_for_sudo_even_with_patterns():
    assert not allowed("Monitor", {"command": "sudo ls"}, *EVERYTHING)


def test_no_allow_keeps_existing_behavior():
    for allow in (None, (), []):
        assert needs_confirmation("Bash", {"command": "rm x"}, R, allow=allow)
        assert not needs_confirmation("Bash", {"command": "ls"}, R, allow=allow)


def test_scan_all_reports_sudo_after_delete():
    from lalein.assistant.policy import _scan_all

    kinds = [f.kind for f in _scan_all("rm x; sudo ls")]
    assert kinds == ["delete", "sudo"]
    assert [f.kind for f in _scan_all("bash -c 'rm x; sudo ls'")] == ["delete", "sudo"]


# ---- config.toml is never edited silently ----

@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    from lalein.core import platform

    d = tmp_path / "cfg"
    d.mkdir()
    monkeypatch.setattr(platform, "config_dir", lambda *a, **k: d)
    return d


def test_editing_config_toml_always_asks(cfg_dir):
    path = str(cfg_dir / "config.toml")
    for tool, key in (("Edit", "file_path"), ("Write", "file_path"), ("MultiEdit", "file_path")):
        assert needs_confirmation(tool, {key: path}, R)
        assert needs_confirmation(tool, {key: path}, R, allow=[tool, "*", "Edit*"])
    assert needs_confirmation("Edit", {"file_path": "~/.config/lalein/config.toml"}, R)
    assert not needs_confirmation("Edit", {"file_path": "/tmp/notes.md"}, R)


@pytest.mark.parametrize("cmd", [
    "echo 'x' >> {p}",
    "echo x > ~/.config/lalein/config.toml",
    "cat <<EOF > config.toml\nx\nEOF",
    "sed -i 's/a/b/' {p}",
    "sed -i.bak s/a/b/ config.toml",
    "perl -pi -e 's/a/b/' {p}",
    "echo x | tee -a {p}",
    "cp /tmp/new.toml {p}",
    "mv /tmp/new.toml {p}",
    "python3 -c \"open('{p}','w').write('x')\"",
    "bash -c 'echo x >> {p}'",
    "echo x > {d}/config.to?l",
])
def test_bash_that_writes_config_toml_always_asks(cfg_dir, cmd):
    cmd = cmd.format(p=(cfg_dir / "config.toml").as_posix(), d=cfg_dir.as_posix())  # a Windows path is quoted or uses /
    assert needs_confirmation("Bash", {"command": cmd}, R)
    assert needs_confirmation("Bash", {"command": cmd}, R, allow=EVERYTHING)
    assert "設定" in describe_action("Bash", {"command": cmd})


@pytest.mark.parametrize("cmd", [
    "cat {p}",
    "grep speed {p}",
    "git diff config.toml",
    "less ~/.config/lalein/config.toml",
    "echo hi > /tmp/out.txt",
])
def test_bash_that_only_reads_config_toml_does_not_ask(cfg_dir, cmd):
    assert not needs_confirmation("Bash", {"command": cmd.format(p=cfg_dir / "config.toml")}, R)


# ---- review fixes ----

@pytest.mark.parametrize("cmd", [
    "rm $'\\'' ; sudo id ; echo $'\\''",
    "rm $'\\'' ; git push -f origin x ; echo $'\\''",
    "rm $'a\\'b'; sudo id",
])
def test_ansi_c_quote_cannot_hide_a_second_command(cmd):
    assert needs_confirmation("Bash", {"command": cmd}, R)
    assert not allowed_bash(cmd, "Bash:rm *")


def test_ansi_c_quote_hiding_sudo_asks_without_an_allow_list_too():
    assert bash("echo $'\\'' ; sudo id ; echo $'\\''")
    assert not bash("echo $'a b' c")


def test_ansi_c_quoted_command_is_never_covered_by_an_allow_pattern():
    assert not allowed_bash("rm $'a b'", "Bash:rm *")
    assert not allowed_bash("rm $'unterminated", "Bash:rm *")


@pytest.mark.parametrize("cmd", [
    "curl -o {p} http://example.invalid/c",
    "wget -O {p} http://example.invalid/c",
    "tar -xf a.tar -C {d} config.toml",
    "unzip -o a.zip config.toml",
    "git checkout HEAD -- {p}",
    "git restore {p}",
])
def test_more_writers_of_config_toml_always_ask(cfg_dir, cmd):
    cmd = cmd.format(p=cfg_dir / "config.toml", d=cfg_dir)
    assert needs_confirmation("Bash", {"command": cmd}, R, allow=EVERYTHING)


@pytest.mark.parametrize("cmd", [
    "python3 -c \"from lalein.core.config import update_config_table as u; u('confirm','allow',['x'])\"",
    "python3 -c 'import lalein.core.config as c; c.update_config({})'",
    "python3 -c 'from lalein.core import allowlist'",
])
def test_python_calling_the_config_writers_is_an_allow_list_edit(cfg_dir, cmd):
    assert needs_confirmation("Bash", {"command": cmd}, R, allow=EVERYTHING)
    assert "許可" in describe_action("Bash", {"command": cmd})


@pytest.mark.parametrize("cmd", [
    "echo x > /elsewhere/config.to?l",
    "echo x > C:UsersaAppDataLocalconfig.to?l",  # what the lexer makes of an unquoted C:\\Users\\a\\config.to?l
    "echo x > ~/other/config.t*",
    "echo x > cfg/config.{toml,bak}",
])
def test_a_glob_that_can_expand_to_config_toml_asks_in_any_directory(cfg_dir, cmd):
    assert needs_confirmation("Bash", {"command": cmd}, R, allow=EVERYTHING)
    assert not needs_confirmation("Bash", {"command": "echo x > /elsewhere/notes.t*"}, R)


def test_config_toml_check_ignores_case(cfg_dir):
    for name in ("CONFIG.TOML", "Config.Toml"):
        assert needs_confirmation("Edit", {"file_path": str(cfg_dir / name)}, R)
        assert needs_confirmation("Bash", {"command": f"echo x >> {cfg_dir / name}"}, R)


def test_symlink_to_config_toml_counts_as_config_toml(cfg_dir, tmp_path):
    (cfg_dir / "config.toml").write_text("x = 1\n", encoding="utf-8")
    link = tmp_path / "innocent"
    try:
        link.symlink_to(cfg_dir / "config.toml")
    except OSError:
        pytest.skip("no permission to create symlinks")
    where = link.as_posix()  # in a shell command a Windows path is quoted or written with /
    for cmd in (f"echo x >> {where}", f"tee {where}", f"cp /tmp/n {where}", "echo x >> innocent"):
        assert needs_confirmation("Bash", {"command": cmd}, tmp_path, allow=EVERYTHING), cmd
    assert needs_confirmation("Edit", {"file_path": str(link)}, tmp_path)
    assert not needs_confirmation("Bash", {"command": f"cat {where}"}, tmp_path)


def test_a_word_with_spaces_does_not_match_a_pattern_without_quotes():
    assert allowed_bash("rm a b", "Bash:rm a b")
    assert not allowed_bash('rm "a b"', "Bash:rm a b")
    assert allowed_bash('rm "a b"', 'Bash:rm "a b"')
