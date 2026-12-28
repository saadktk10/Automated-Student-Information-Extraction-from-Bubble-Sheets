"""Makefile targets must not start a uv-built launcher (`pytest.exe`, `streamlit.exe`, `bubblesheet.exe`).

Windows Application Control on the project laptop blocks those launchers each time uv rebuilds them
(2026-12-28: `make test`, `make check` and `make app` failed with os error 4551). Running the same
tools through `python -m` works, because python.exe itself is allowed.
"""

import re
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"
LAUNCHERS = ("pytest", "streamlit", "bubblesheet")


def _commands() -> list[str]:
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.startswith("\t")]


def test_no_target_runs_a_blocked_launcher():
    for command in _commands():
        for name in LAUNCHERS:
            assert not re.search(rf"\buv run {name}\b", command), f"use 'uv run python -m {name}': {command}"


def test_tests_and_app_still_have_their_targets():
    joined = "\n".join(_commands())
    assert "uv run python -m pytest -q" in joined
    assert "uv run python -m streamlit run app/streamlit_app.py" in joined
