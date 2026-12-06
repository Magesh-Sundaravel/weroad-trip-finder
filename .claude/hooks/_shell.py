"""Shared shell-command tokenizer for the Claude Code hooks (stdlib only)."""

from __future__ import annotations

import json
import sys
from typing import Any

_SEPARATORS = ";&|\n()`"
_PREFIXES = {"sudo", "command", "env", "time", "nohup", "exec", "nice"}
_SHELLS = {"bash", "sh", "zsh"}


def read_hook_input() -> dict[str, Any]:
    """Read the hook JSON payload from stdin.

    Returns:
        The decoded payload, or an empty dict if stdin is empty or invalid.
    """
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def split_commands(command: str) -> list[list[str]]:
    """Split a shell command line into simple commands, each a list of words.

    Quote-aware: separators (``; & | newline ( ) backtick``) and whitespace
    inside quotes do not split. This is a best-effort lexer, not a full shell
    parser (no ``$(...)`` inside double quotes, no heredoc bodies).

    Args:
        command: The raw command string.

    Returns:
        One word list per simple command, empty ones dropped.
    """
    commands: list[list[str]] = []
    words: list[str] = []
    word: list[str] = []
    has_word = False
    quote = ""
    i = 0

    def end_word() -> None:
        nonlocal has_word
        if has_word:
            words.append("".join(word))
        word.clear()
        has_word = False

    def end_command() -> None:
        end_word()
        if words:
            commands.append(words.copy())
        words.clear()

    while i < len(command):
        ch = command[i]
        if quote:
            if ch == quote:
                quote = ""
            elif ch == "\\" and quote == '"' and i + 1 < len(command):
                i += 1
                word.append(command[i])
            else:
                word.append(ch)
        elif ch in "'\"":
            quote = ch
            has_word = True
        elif ch == "\\" and i + 1 < len(command):
            i += 1
            word.append(command[i])
            has_word = True
        elif ch in _SEPARATORS:
            end_command()
        elif ch in " \t\r":
            end_word()
        else:
            word.append(ch)
            has_word = True
        i += 1
    end_command()
    return commands


def simple_commands(command: str) -> list[list[str]]:
    """Like ``split_commands`` but normalised for matching.

    Strips ``VAR=value`` assignments and wrapper words (``sudo``, ``env`` ...)
    from the front, and recurses into ``bash -c "..."`` strings.

    Args:
        command: The raw command string.

    Returns:
        Normalised word lists, first word being the program.
    """
    result: list[list[str]] = []
    for words in split_commands(command):
        while words and (
            words[0] in _PREFIXES or ("=" in words[0] and not words[0].startswith("-"))
        ):
            words = words[1:]
        if not words:
            continue
        if words[0] in _SHELLS and "-c" in words[1:]:
            idx = words.index("-c")
            if idx + 1 < len(words):
                result.extend(simple_commands(words[idx + 1]))
                continue
        result.append(words)
    return result
