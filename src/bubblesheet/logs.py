"""Structured logs: one JSON object per line in `<storage root>/logs/bubblesheet.log`.

Only `sheet_id`, stage, timings, status, counts and error types are logged, never a name, a roll
number or any other field value, and never a file name (scans are often named after a roll number;
rule 12). Stack traces go to the log only, never to the user.
"""

from __future__ import annotations

import json
import logging
import traceback
from datetime import UTC, datetime
from pathlib import Path

ALLOWED = {
    "sheet_id",
    "stage",
    "status",
    "timings_ms",
    "error_type",
    "reasons",
    "run_id",
    "counts",
    "seconds",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="seconds"),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        for key in ALLOWED:
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        if record.exc_info:
            kind, _, tb = record.exc_info
            entry["error_type"] = kind.__name__ if kind else None
            # Frames only: an error's message can contain a value read from a sheet
            entry["trace"] = "".join(traceback.format_tb(tb)) if tb else None
        return json.dumps(entry)


def setup(root: str | Path, level: int = logging.INFO) -> Path:
    """Send the `bubblesheet` loggers to the JSON log file (once per process)."""
    path = Path(root) / "logs" / "bubblesheet.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("bubblesheet")
    ours = [h for h in logger.handlers if getattr(h, "_bubblesheet", False)]
    for handler in ours:  # one log file per process: the current storage folder's
        if handler.baseFilename != str(path.resolve()):
            logger.removeHandler(handler)
            handler.close()
    if not any(
        h.baseFilename == str(path.resolve()) for h in logger.handlers if getattr(h, "_bubblesheet", False)
    ):
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(JsonFormatter())
        handler._bubblesheet = True
        logger.addHandler(handler)
    logger.setLevel(level)
    return path
