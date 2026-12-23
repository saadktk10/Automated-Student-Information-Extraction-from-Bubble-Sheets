"""Stand-in pipelines for batch worker processes (they run in a separate process, so tests cannot
monkeypatch them). Each reads the file's text: `sleep:<seconds>` waits, anything else gives a sheet."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord, Source
from bubblesheet.pipeline.run import PipelineOutput


def run(path, cfg, engines):
    path = Path(path)
    data = path.read_bytes()
    text = data.decode(errors="replace")
    if text.startswith("sleep:"):
        time.sleep(float(text.split(":")[1]))
    digest = hashlib.sha256(data).hexdigest()
    record = SheetRecord(
        sheet_id=digest[:12],
        source=Source(filename=path.name, sha256=digest, width=1, height=1),
        pipeline_version="t",
        status=RecordStatus.REVIEW_NOT_REQUIRED,
        fields={"student_name": FieldResult(status=FieldStatus.OK, value="Secret Name", raw="Secret Name")},
    )
    return [PipelineOutput(record)]


def crash(path, cfg, engines):
    """A worker that dies outright (for example out of memory)."""
    import os

    if Path(path).read_text(errors="replace").startswith("crash"):
        os._exit(3)
    return run(path, cfg, engines)
