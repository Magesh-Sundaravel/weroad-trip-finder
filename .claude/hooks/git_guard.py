#!/usr/bin/env python3
"""PreToolUse hook (Bash): block destructive or verification-skipping git/rm use.

Blocks: ``rm -rf`` on any path, push to main/master, ``+refspec`` pushes,
``git clean -f`` and ``--no-verify``. Normal commits and feature-branch pushes
pass. Force push (``--force``/``-f``) and ``git reset --hard`` are left to the
global ``~/.claude/hooks/guard.py``. Exit code 2 blocks the call; the reason
goes to stderr.
"""

from __future__ import annotations

import subprocess
import sys

from _shell import read_hook_input, simple_commands

PROTECTED = {"main", "master"}
_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


def _short_flags(args: list[str]) -> set[str]:
    """Collect single-letter flags from short-option clusters (``-fd`` -> f, d)."""
    flags: set[str] = set()
    for arg in args:
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            flags.update(arg[1:])
    return flags


def _current_branch(cwd: str) -> str:
    """Return the checked-out branch name, or '' if it cannot be determined."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd or None,
            capture_output=True,
            check=False,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _check_rm(args: list[str]) -> str | None:
    """Return a block reason for recursive+force ``rm``."""
    shorts = _short_flags(args)
    recursive = bool(shorts & {"r", "R"}) or "--recursive" in args
    force = "f" in shorts or "--force" in args
    return (
        "`rm -rf` (recursive force delete) is blocked" if recursive and force else None
    )


def _check_push(args: list[str], cwd: str) -> str | None:
    """Return a block reason for +refspec pushes and pushes to main/master."""
    positional = [a for a in args if not a.startswith("-")]
    if any(a.startswith("+") for a in positional[1:]):
        return "force push (+refspec) is blocked"
    for ref in positional[1:]:
        target = ref.split(":")[-1].removeprefix("refs/heads/")
        if target in PROTECTED:
            return f"push to {target} is blocked; push a feature branch and open a PR"
    if len(positional) < 2 and _current_branch(cwd) in PROTECTED:
        return "pushing while on main/master is blocked; use a feature branch"
    return None


def check_git(words: list[str], cwd: str) -> str | None:
    """Return a block reason for a ``git`` invocation, or None if allowed."""
    args = words[1:]
    if any(a.startswith("--no-verify") for a in args):
        return "`--no-verify` is blocked; fix the hook failure instead of skipping it"
    # Skip global options to find the subcommand.
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in _VALUE_OPTS else 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1 :]
    if sub == "commit" and "n" in _short_flags(rest):
        return "`git commit -n` is `--no-verify`; it is blocked"
    if sub == "push":
        return _check_push(rest, cwd)
    if sub == "clean" and ("f" in _short_flags(rest) or "--force" in rest):
        return "`git clean -f` is blocked"
    return None


def check_command(command: str, cwd: str = "") -> str | None:
    """Check a full Bash command line.

    Args:
        command: The Bash command Claude wants to run.
        cwd: Working directory, used to resolve the current branch.

    Returns:
        A human-readable block reason, or None if the command is allowed.
    """
    for words in simple_commands(command):
        if words[0] == "rm":
            reason = _check_rm(words[1:])
        elif words[0] == "git":
            reason = check_git(words, cwd)
        else:
            reason = None
        if reason:
            return reason
    return None


def main() -> int:
    """Hook entry point."""
    payload = read_hook_input()
    command = payload.get("tool_input", {}).get("command", "")
    reason = check_command(command, payload.get("cwd", ""))
    if reason:
        print(f"git_guard: {reason}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
