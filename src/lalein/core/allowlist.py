"""The ``[confirm] allow`` patterns: what they look like and which tool call they cover.

A pattern is either a tool name glob (``mcp__Neon__run_sql``, ``mcp__Neon__*``) or
``Bash:<glob>`` for a single shell command. Matching is case-sensitive ``fnmatch``.
``Bash`` and ``Monitor`` alone would allow every shell command, so they are not patterns.
"""

from collections.abc import Iterable
from fnmatch import fnmatchcase

BASH_PREFIX = "Bash:"
_SHELL_TOOLS = ("Bash", "Monitor")


def problem(pattern: str) -> str | None:
    """Why ``pattern`` cannot be an allow pattern, or None."""
    if not pattern.strip():
        return "empty"
    if any(ord(c) < 32 or ord(c) == 127 for c in pattern):
        return "control character"
    if pattern.strip() in _SHELL_TOOLS or not pattern.removeprefix(BASH_PREFIX).strip():
        return "would allow every shell command"
    return None


def wildcard_note(pattern: str) -> bool:
    return "*" in pattern or "?" in pattern or "[" in pattern


def matches_tool(tool: str, patterns: Iterable[str]) -> bool:
    """A non-shell tool (MCP and the rest) named by one of the patterns."""
    if tool in _SHELL_TOOLS:
        return False
    return any(not p.startswith(BASH_PREFIX) and problem(p) is None and fnmatchcase(tool, p) for p in patterns)


def matches_bash(command: str, patterns: Iterable[str]) -> bool:
    """``command`` (a single simple command, words joined by one space) is covered by a ``Bash:`` pattern."""
    return any(p.startswith(BASH_PREFIX) and problem(p) is None and fnmatchcase(command, p[len(BASH_PREFIX):])
               for p in patterns)
