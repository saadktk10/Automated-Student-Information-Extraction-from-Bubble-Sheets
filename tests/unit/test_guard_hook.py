"""The test-split guard blocks test reads and allows dev reads.

Runs the real hook script as Claude Code would: JSON on stdin, exit code 2 to block.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard_test_split.py"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "data" / "dev").mkdir(parents=True)
    (tmp_path / "data" / "test_locked").mkdir(parents=True)
    return tmp_path


def run_hook(project: Path, tool_name: str, tool_input: dict) -> subprocess.CompletedProcess:
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "cwd": str(project),
    }
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Read", {"file_path": "data/test_locked/labels/x.json"}),
        ("Read", {"file_path": "C:\\repo\\data\\TEST_LOCKED\\labels\\x.json"}),
        ("Glob", {"pattern": "data/test_locked/**/*.json"}),
        ("Grep", {"pattern": "name", "path": "data/test_locked"}),
        ("Grep", {"pattern": "name", "path": "data"}),
        ("Grep", {"pattern": "name"}),
        ("Bash", {"command": "cat data/test_locked/ground_truth.csv"}),
        ("PowerShell", {"command": "Get-Content data\\test_locked\\splits.csv"}),
        ("PowerShell", {"command": "uv run bubblesheet evaluate --split test --final"}),
        ("Write", {"file_path": "data/test_locked/new.txt", "content": "x"}),
    ],
)
def test_blocks_test_split(project: Path, tool: str, tool_input: dict) -> None:
    result = run_hook(project, tool, tool_input)
    assert result.returncode == 2
    assert "Blocked" in result.stderr


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Read", {"file_path": "data/dev/labels/sheet_A_01.json"}),
        ("Grep", {"pattern": "name", "path": "data/dev"}),
        ("Grep", {"pattern": "name", "path": "src"}),
        ("Glob", {"pattern": "data/dev/images/*.jpg"}),
        ("PowerShell", {"command": "uv run bubblesheet evaluate --split dev"}),
        # The text being written may mention the folder; only paths and commands are checked.
        ("Write", {"file_path": "src/x.py", "content": "LOCKED = 'data/test_locked'"}),
        ("Edit", {"file_path": "src/x.py", "old_string": "a", "new_string": "test_locked"}),
    ],
)
def test_allows_dev_and_code(project: Path, tool: str, tool_input: dict) -> None:
    result = run_hook(project, tool, tool_input)
    assert result.returncode == 0, result.stderr


def test_approval_file_opens_the_split(project: Path) -> None:
    (project / ".final_eval_approved").touch()
    result = run_hook(project, "Read", {"file_path": "data/test_locked/labels/x.json"})
    assert result.returncode == 0


def test_unreadable_input_is_blocked(project: Path) -> None:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    result = subprocess.run(
        [sys.executable, str(HOOK)], input="{not json", capture_output=True, text=True, env=env, timeout=30
    )
    assert result.returncode == 2
