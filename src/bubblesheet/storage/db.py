"""SQLite storage (schema in docs/DESIGN.md section 6). Only the service writes here; pipeline stages
never touch the database (rule 21).

- The machine's reading (`machine_*`) and the final value (`final_*`) are kept side by side. A
  correction changes only the final value and adds a row to `corrections` with the old and new value,
  who and when. The machine's reading is never erased (rule 5).
- Reprocessing a sheet updates the machine columns, and the final ones only where no person has
  corrected the field. It uses an upsert, not INSERT OR REPLACE, which would delete the row first and
  let the cascade remove the corrections.
- Every query is parameterised.
"""

from __future__ import annotations

import functools
import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id           TEXT PRIMARY KEY,
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    config_hash      TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    total            INTEGER NOT NULL DEFAULT 0,
    needs_review     INTEGER NOT NULL DEFAULT 0,
    failed           INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sheets (
    sheet_id         TEXT PRIMARY KEY,
    filename         TEXT NOT NULL,
    page_number      INTEGER NOT NULL DEFAULT 1,
    sha256           TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN
        ('review_not_required', 'review_required', 'reviewed', 'failed')),
    review_reasons   TEXT NOT NULL DEFAULT '[]',
    details          TEXT NOT NULL DEFAULT '{}',
    run_id           TEXT REFERENCES runs(run_id),
    processed_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fields (
    sheet_id         TEXT NOT NULL REFERENCES sheets(sheet_id) ON DELETE CASCADE,
    name             TEXT NOT NULL,
    machine_value    TEXT,
    machine_raw      TEXT,
    machine_status   TEXT NOT NULL,
    final_value      TEXT,
    final_status     TEXT NOT NULL,
    confidence       REAL NOT NULL DEFAULT 0,
    method           TEXT,
    details          TEXT NOT NULL DEFAULT '{}',
    corrected        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sheet_id, name)
);
CREATE TABLE IF NOT EXISTS corrections (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id         TEXT NOT NULL REFERENCES sheets(sheet_id) ON DELETE CASCADE,
    field_name       TEXT NOT NULL,
    old_value        TEXT,
    new_value        TEXT,
    old_status       TEXT NOT NULL,
    new_status       TEXT NOT NULL,
    corrected_by     TEXT NOT NULL,
    corrected_at     TEXT NOT NULL,
    reason           TEXT
);
CREATE INDEX IF NOT EXISTS idx_sheets_status ON sheets(status);
CREATE INDEX IF NOT EXISTS idx_fields_value ON fields(name, final_value);
"""


def _locked(method):
    """Run a database method under the connection's lock: one call at a time, from any thread."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


REOPENED = "Some readings changed after review when the sheet was processed again; check it again."


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The app's cached service is used from a new thread on every rerun, so the connection may be
        # shared across threads; the lock keeps calls one at a time.
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self._lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")  # without this the cascades do nothing
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- runs ----------

    @_locked
    def start_run(self, config_hash: str, version: str) -> str:
        run_id = uuid.uuid4().hex[:12]
        self.conn.execute(
            "INSERT INTO runs (run_id, started_at, config_hash, pipeline_version) VALUES (?, ?, ?, ?)",
            (run_id, _now(), config_hash, version),
        )
        self.conn.commit()
        return run_id

    @_locked
    def finish_run(self, run_id: str) -> dict[str, int]:
        counts = self.conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(status = 'review_required') AS needs_review, SUM(status = 'failed') AS failed "
            "FROM sheets WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        total, review, failed = counts["total"], counts["needs_review"] or 0, counts["failed"] or 0
        self.conn.execute(
            "UPDATE runs SET finished_at = ?, total = ?, needs_review = ?, failed = ? WHERE run_id = ?",
            (_now(), total, review, failed, run_id),
        )
        self.conn.commit()
        return {"total": total, "needs_review": review, "failed": failed}

    @_locked
    def is_done(self, sheet_id: str, version: str, config_hash: str) -> bool:
        """Stored already by the same pipeline version and config (used by batch resume)."""
        row = self.conn.execute(
            "SELECT 1 FROM sheets JOIN runs USING (run_id) "
            "WHERE sheet_id = ? AND runs.pipeline_version = ? AND runs.config_hash = ? "
            "AND sheets.status != 'failed'",
            (sheet_id, version, config_hash),
        ).fetchone()
        return row is not None

    # ---------- saving ----------

    @_locked
    def save(self, record: SheetRecord, run_id: str | None = None) -> None:
        """Insert or update one sheet. Human corrections and their history survive reprocessing."""
        old = self.conn.execute("SELECT status FROM sheets WHERE sheet_id = ?", (record.sheet_id,)).fetchone()
        status = record.status.value
        reasons = list(record.review_reasons)
        if old is not None and old["status"] == RecordStatus.REVIEWED.value and status != "failed":
            # A reviewed sheet stays reviewed only if nothing a person approved has changed
            rows = self.conn.execute(
                "SELECT name, final_value, final_status FROM fields WHERE sheet_id = ? AND corrected = 0",
                (record.sheet_id,),
            )
            before = {r["name"]: (r["final_value"], r["final_status"]) for r in rows}
            changed = any(
                name in record.fields and (record.fields[name].value, record.fields[name].status.value) != was
                for name, was in before.items()
            )
            if changed:
                status = RecordStatus.REVIEW_REQUIRED.value
                reasons.append(REOPENED)
            else:
                status = RecordStatus.REVIEWED.value
        details = record.model_dump(mode="json", exclude={"fields", "review_reasons", "status"})
        self.conn.execute(
            "INSERT INTO sheets (sheet_id, filename, page_number, sha256, status, review_reasons, details, "
            "run_id, processed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(sheet_id) DO UPDATE SET filename = excluded.filename, "
            "page_number = excluded.page_number, sha256 = excluded.sha256, status = ?, "
            "review_reasons = excluded.review_reasons, details = excluded.details, run_id = excluded.run_id, "
            "processed_at = excluded.processed_at",
            (
                record.sheet_id,
                record.source.filename,
                record.source.page_number,
                record.source.sha256,
                status,
                json.dumps(reasons),
                json.dumps(details),
                run_id,
                record.processed_at.isoformat(),
                status,
            ),
        )
        for name, f in record.fields.items():
            field_details = json.dumps(
                {"box": f.box, "crop_path": f.crop_path, "alternatives": f.alternatives, "issues": f.issues}
            )
            self.conn.execute(
                "INSERT INTO fields (sheet_id, name, machine_value, machine_raw, machine_status, "
                "final_value, final_status, confidence, method, details) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(sheet_id, name) DO UPDATE SET machine_value = excluded.machine_value, "
                "machine_raw = excluded.machine_raw, machine_status = excluded.machine_status, "
                "confidence = excluded.confidence, method = excluded.method, details = excluded.details, "
                "final_value = CASE WHEN fields.corrected = 1 THEN fields.final_value "
                "ELSE excluded.final_value END, "
                "final_status = CASE WHEN fields.corrected = 1 THEN fields.final_status "
                "ELSE excluded.final_status END",
                (
                    record.sheet_id,
                    name,
                    f.value,
                    f.raw,
                    f.status.value,
                    f.value,
                    f.status.value,
                    f.confidence,
                    f.method,
                    field_details,
                ),
            )
        self.conn.commit()

    @_locked
    def flag(self, sheet_id: str, reason: str) -> None:
        """Add a review reason (for example a duplicate roll number) and mark the sheet for review."""
        row = self.conn.execute(
            "SELECT status, review_reasons FROM sheets WHERE sheet_id = ?", (sheet_id,)
        ).fetchone()
        if row is None:
            return
        reasons = json.loads(row["review_reasons"])
        if reason not in reasons:
            reasons.append(reason)
        status = row["status"] if row["status"] in ("failed", "reviewed") else "review_required"
        self.conn.execute(
            "UPDATE sheets SET review_reasons = ?, status = ? WHERE sheet_id = ?",
            (json.dumps(reasons), status, sheet_id),
        )
        self.conn.commit()

    # ---------- reading ----------

    @_locked
    def get(self, sheet_id: str) -> SheetRecord | None:
        """The record with final values (corrections applied) and the machine's raw reading."""
        row = self.conn.execute("SELECT * FROM sheets WHERE sheet_id = ?", (sheet_id,)).fetchone()
        if row is None:
            return None
        data: dict[str, Any] = json.loads(row["details"])
        data.update(status=row["status"], review_reasons=json.loads(row["review_reasons"]), fields={})
        for f in self.conn.execute("SELECT * FROM fields WHERE sheet_id = ? ORDER BY rowid", (sheet_id,)):
            extra = json.loads(f["details"])
            data["fields"][f["name"]] = FieldResult(
                value=f["final_value"],
                raw=f["machine_raw"],
                status=FieldStatus(f["final_status"]),
                confidence=f["confidence"],
                method=f["method"],
                box=extra.get("box"),
                crop_path=extra.get("crop_path"),
                alternatives=extra.get("alternatives", []),
                issues=extra.get("issues", []),
                corrected_by_human=bool(f["corrected"]),
            ).model_dump()
        return SheetRecord.model_validate(data)

    @_locked
    def list(self, status: str | None = None, search: str | None = None) -> list[dict[str, Any]]:
        """Sheets with their status, newest first. `search` matches a filename or any final value."""
        sql = "SELECT sheet_id, filename, page_number, status, review_reasons, processed_at FROM sheets"
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if search:
            where.append(
                "(filename LIKE ? OR sheet_id IN (SELECT sheet_id FROM fields WHERE final_value LIKE ?))"
            )
            params += [f"%{search}%", f"%{search}%"]
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY processed_at DESC"
        return [
            dict(r) | {"review_reasons": json.loads(r["review_reasons"])}
            for r in self.conn.execute(sql, params)
        ]

    @_locked
    def sheets_in_run(self, run_id: str) -> list[str]:
        return [
            r["sheet_id"]
            for r in self.conn.execute("SELECT sheet_id FROM sheets WHERE run_id = ?", (run_id,))
        ]

    @_locked
    def final_values(self, name: str, sheet_ids: list[str]) -> dict[str, str]:
        marks = ",".join("?" * len(sheet_ids))
        rows = self.conn.execute(
            f"SELECT sheet_id, final_value FROM fields WHERE name = ? AND final_value IS NOT NULL "
            f"AND sheet_id IN ({marks})",
            (name, *sheet_ids),
        )
        return {r["sheet_id"]: r["final_value"] for r in rows}

    @_locked
    def corrections(self, sheet_id: str) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM corrections WHERE sheet_id = ? ORDER BY id", (sheet_id,)
            )
        ]

    @_locked
    def sheets_with_value(self, name: str, value: str) -> list[str]:
        """Sheets whose final value for a field equals `value` (for example one student's roll number)."""
        rows = self.conn.execute(
            "SELECT sheet_id FROM fields WHERE name = ? AND final_value = ?", (name, value)
        )
        return [r["sheet_id"] for r in rows]

    @_locked
    def sheets_mentioning(self, name: str, value: str) -> list[str]:
        """Sheets where a field's final value, machine reading or a suggestion equals `value`."""
        found = []
        rows = self.conn.execute(
            "SELECT sheet_id, final_value, machine_value, machine_raw, details FROM fields WHERE name = ?",
            (name,),
        )
        for r in rows:
            suggestions = json.loads(r["details"]).get("alternatives") or []
            if value in (r["final_value"], r["machine_value"], r["machine_raw"], *suggestions):
                found.append(r["sheet_id"])
        return found

    @_locked
    def processed_before(self, cutoff_iso: str) -> list[str]:
        rows = self.conn.execute("SELECT sheet_id FROM sheets WHERE processed_at < ?", (cutoff_iso,))
        return [r["sheet_id"] for r in rows]

    @_locked
    def sheet_summaries(self) -> list[dict[str, Any]]:
        """Status, reasons, timings and date of every sheet, for monitoring (no field values)."""
        out = []
        for r in self.conn.execute(
            "SELECT sheet_id, status, review_reasons, details, processed_at FROM sheets"
        ):
            details = json.loads(r["details"])
            out.append(
                {
                    "sheet_id": r["sheet_id"],
                    "status": r["status"],
                    "processed_at": r["processed_at"],
                    "review_reasons": json.loads(r["review_reasons"]),
                    "total_ms": (details.get("timings_ms") or {}).get("total"),
                }
            )
        return out

    @_locked
    def corrections_with_readings(self) -> list[dict[str, Any]]:
        """Every field correction with the machine's reading beside it: a labelled set for later use."""
        rows = self.conn.execute(
            "SELECT c.sheet_id, c.field_name, f.machine_raw, f.machine_value, f.machine_status, f.method, "
            "f.confidence, c.new_value, c.new_status, c.corrected_by, c.corrected_at, f.details "
            "FROM corrections c JOIN fields f ON f.sheet_id = c.sheet_id AND f.name = c.field_name "
            "ORDER BY c.id"
        )
        return [dict(r) for r in rows]

    # ---------- review ----------

    @_locked
    def correct(
        self,
        sheet_id: str,
        name: str,
        value: str | None,
        status: FieldStatus,
        user: str,
        reason: str | None = None,
    ) -> None:
        """Change a field's final value and record who changed what, when and why."""
        if not user or not user.strip():
            raise ValueError("A reviewer name is needed: it goes in the audit trail.")
        FieldResult(status=status, value=value)  # only ok may carry a value
        row = self.conn.execute(
            "SELECT final_value, final_status FROM fields WHERE sheet_id = ? AND name = ?", (sheet_id, name)
        ).fetchone()
        if row is None:
            raise KeyError(f"No field {name} on sheet {sheet_id}")
        self.conn.execute(
            "INSERT INTO corrections (sheet_id, field_name, old_value, new_value, old_status, new_status, "
            "corrected_by, corrected_at, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sheet_id,
                name,
                row["final_value"],
                value,
                row["final_status"],
                status.value,
                user.strip(),
                _now(),
                reason,
            ),
        )
        self.conn.execute(
            "UPDATE fields SET final_value = ?, final_status = ?, corrected = 1 "
            "WHERE sheet_id = ? AND name = ?",
            (value, status.value, sheet_id, name),
        )
        self.conn.commit()

    @_locked
    def finish_review(self, sheet_id: str, user: str) -> None:
        """Mark the sheet reviewed, and record who did it in the audit trail."""
        if not user or not user.strip():
            raise ValueError("A reviewer name is needed: it goes in the audit trail.")
        row = self.conn.execute("SELECT status FROM sheets WHERE sheet_id = ?", (sheet_id,)).fetchone()
        if row is None:
            raise KeyError(f"No sheet {sheet_id}")
        self.conn.execute(
            "INSERT INTO corrections (sheet_id, field_name, old_status, new_status, corrected_by, "
            "corrected_at, reason) VALUES (?, '(sheet)', ?, 'reviewed', ?, ?, 'Review finished')",
            (sheet_id, row["status"], user.strip(), _now()),
        )
        self.conn.execute("UPDATE sheets SET status = 'reviewed' WHERE sheet_id = ?", (sheet_id,))
        self.conn.commit()

    @_locked
    def delete(self, sheet_id: str) -> bool:
        cur = self.conn.execute("DELETE FROM sheets WHERE sheet_id = ?", (sheet_id,))
        self.conn.execute("DELETE FROM fields WHERE sheet_id = ?", (sheet_id,))
        self.conn.commit()
        return cur.rowcount > 0
