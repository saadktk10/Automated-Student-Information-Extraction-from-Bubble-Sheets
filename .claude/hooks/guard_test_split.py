"""PreToolUse guard: keep the locked test split closed until the user approves the final run.

Claude Code sends the tool call as JSON on stdin. Exit code 2 blocks the call and
stderr is shown to Claude as the reason. Exit 0 lets the normal permission flow continue.

Blocked unless a file named `.final_eval_approved` exists in the project root:
  * any path, pattern, glob or command that mentions `test_locked`
  * a command that runs `evaluate` with `--final`
  * a Grep whose search folder contains data/test_locked (it would read the test labels
    without naming them)

Only the path-like fields and the command are checked, never text being written into
a file, so source code may mention the folder name.

A hook catches accidents, not every possible route. The rule also applies in spirit.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

APPROVAL_FILE = ".final_eval_approved"
LOCKED = "test_locked"
CHECKED_FIELDS = ("file_path", "path", "pattern", "glob", "notebook_path", "command")
FINAL_EVAL = re.compile(r"\bevaluate\b.*--final\b", re.IGNORECASE | re.DOTALL)


def project_root(event: dict) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


def mentions_locked(value: str) -> bool:
    return LOCKED in value.replace("\\", "/").lower()


def grep_covers_locked(event: dict, root: Path) -> bool:
    """True if a Grep would search a folder that contains data/test_locked."""
    if event.get("tool_name") != "Grep":
        return False
    tool_input = event.get("tool_input") or {}
    base = Path(event.get("cwd") or root)
    search = Path(tool_input.get("path") or base)
    if not search.is_absolute():
        search = base / search
    try:
        locked = (root / "data" / LOCKED).resolve()
        search = search.resolve()
    except OSError:
        return False
    return search == locked or search in locked.parents


def check(event: dict, root: Path) -> str | None:
    """Return a block reason, or None to allow."""
    if (root / APPROVAL_FILE).exists():
        return None
    tool_input = event.get("tool_input") or {}
    for field in CHECKED_FIELDS:
        value = tool_input.get(field)
        if not isinstance(value, str):
            continue
        if mentions_locked(value):
            return (
                f"Blocked: '{field}' mentions the locked test split. data/test_locked/ stays closed "
                f"until the user creates {APPROVAL_FILE} for the Phase 7 final run. Use data/dev/."
            )
        if field == "command" and FINAL_EVAL.search(value):
            return (
                f"Blocked: the final test evaluation needs the user's approval ({APPROVAL_FILE}). "
                "Run `bubblesheet evaluate --split dev` instead."
            )
    if grep_covers_locked(event, root):
        return (
            "Blocked: this search would include data/test_locked/. Search a narrower folder "
            "such as src/, tests/, docs/ or data/dev/."
        )
    return None


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print("Blocked: the test-split guard could not read the tool call.", file=sys.stderr)
        return 2
    reason = check(event, project_root(event))
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
