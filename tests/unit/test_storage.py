"""Storage, export and batch: leading zeros in every format, one record per file, corrections that
survive reprocessing with their history, formula protection, deletion, and batches that keep going."""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook

from bubblesheet import __version__
from bubblesheet.config import load_config
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord, Source
from bubblesheet.pipeline.run import PipelineOutput, failed_output
from bubblesheet.service import DUPLICATE_ROLL, ExtractionService
from bubblesheet.storage import export as exporter
from bubblesheet.storage.db import Database

CFG = load_config()
NAMES = CFG.fields.output_fields


def make_record(
    sheet_id="a1b2c3d4e5f6",
    roll="06613186",
    name="Ali Raza",
    status=RecordStatus.REVIEW_NOT_REQUIRED,
    filename="sheet.png",
):
    fields = {
        "student_name": FieldResult(status=FieldStatus.OK, value=name, raw=name, box=(10, 10, 100, 40)),
        "roll_number": FieldResult(status=FieldStatus.OK, value=roll, raw=roll, method="omr"),
        "section": FieldResult(status=FieldStatus.EMPTY),
    }
    reasons = ["The section box is empty."] if status is RecordStatus.REVIEW_REQUIRED else []
    return SheetRecord(
        sheet_id=sheet_id,
        source=Source(filename=filename, sha256=sheet_id * 5 + "0" * 4, width=200, height=100),
        pipeline_version=__version__,
        status=status,
        review_reasons=reasons,
        fields=fields,
    )


# ---------- export ----------


def test_leading_zero_survives_csv_json_and_xlsx(tmp_path):
    records = [make_record()]
    csv_path = exporter.export(records, NAMES, "csv", tmp_path / "out.csv")
    with csv_path.open(encoding="utf-8-sig") as fh:
        row = next(csv.DictReader(fh))
    assert row["roll_number"] == "06613186"
    json_path = exporter.export(records, NAMES, "json", tmp_path / "out.json")
    assert (
        json.loads(json_path.read_text(encoding="utf-8"))[0]["fields"]["roll_number"]["value"] == "06613186"
    )
    xlsx_path = exporter.export(records, NAMES, "xlsx", tmp_path / "out.xlsx")
    sheet = load_workbook(xlsx_path).active
    header = [c.value for c in sheet[1]]
    cell = sheet.cell(row=2, column=header.index("roll_number") + 1)
    assert cell.value == "06613186" and cell.data_type == "s" and cell.number_format == "@"


def test_formula_like_text_never_runs(tmp_path):
    records = [make_record(name='=HYPERLINK("x")')]
    with exporter.export(records, NAMES, "csv", tmp_path / "out.csv").open(encoding="utf-8-sig") as fh:
        assert next(csv.DictReader(fh))["student_name"] == '\'=HYPERLINK("x")'
    sheet = load_workbook(exporter.export(records, NAMES, "xlsx", tmp_path / "out.xlsx")).active
    header = [c.value for c in sheet[1]]
    cell = sheet.cell(row=2, column=header.index("student_name") + 1)
    assert cell.data_type == "s" and cell.value == '=HYPERLINK("x")'


def test_csv_has_a_bom_for_excel_and_the_status_column(tmp_path):
    path = exporter.export(
        [make_record(status=RecordStatus.REVIEW_REQUIRED)], NAMES, "csv", tmp_path / "o.csv"
    )
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    row = next(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert row["status"] == "review_required" and row["review_reasons"] == "The section box is empty."


# ---------- database ----------


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def test_the_same_sheet_twice_is_one_record(db):
    db.save(make_record())
    db.save(make_record())
    assert len(db.list()) == 1


def test_a_correction_keeps_the_machine_reading_and_its_history(db):
    db.save(make_record(status=RecordStatus.REVIEW_REQUIRED))
    db.correct("a1b2c3d4e5f6", "section", "B", FieldStatus.OK, "Reviewer One", "Written faintly")
    record = db.get("a1b2c3d4e5f6")
    assert record.fields["section"].value == "B" and record.fields["section"].corrected_by_human
    history = db.corrections("a1b2c3d4e5f6")
    assert history[0]["old_status"] == "empty" and history[0]["new_value"] == "B"
    assert history[0]["corrected_by"] == "Reviewer One"
    machine = db.conn.execute("SELECT machine_status FROM fields WHERE name = 'section'").fetchone()
    assert machine["machine_status"] == "empty"  # the machine's reading is never erased


def test_reprocessing_a_reviewed_sheet_keeps_corrections_and_history(db):
    db.save(make_record(status=RecordStatus.REVIEW_REQUIRED))
    db.correct("a1b2c3d4e5f6", "section", "B", FieldStatus.OK, "Reviewer One")
    db.finish_review("a1b2c3d4e5f6", "Reviewer One")
    db.save(make_record(status=RecordStatus.REVIEW_REQUIRED))  # processed again
    record = db.get("a1b2c3d4e5f6")
    assert record.status is RecordStatus.REVIEWED
    assert record.fields["section"].value == "B"
    assert len(db.corrections("a1b2c3d4e5f6")) == 2  # the correction and the finished review


def test_a_correction_needs_a_name_and_respects_the_value_rule(db):
    db.save(make_record())
    with pytest.raises(ValueError, match="reviewer name"):
        db.correct("a1b2c3d4e5f6", "section", "B", FieldStatus.OK, "  ")
    with pytest.raises(ValueError):
        db.correct("a1b2c3d4e5f6", "section", "B", FieldStatus.UNREADABLE, "Reviewer One")


def test_search_by_roll_number_and_filter_by_status(db):
    db.save(make_record())
    db.save(make_record(sheet_id="ffffffffffff", roll="12345678", status=RecordStatus.REVIEW_REQUIRED))
    assert [r["sheet_id"] for r in db.list(search="0661")] == ["a1b2c3d4e5f6"]
    assert [r["sheet_id"] for r in db.list(status="review_required")] == ["ffffffffffff"]


# ---------- service with a stand-in pipeline ----------


def fake_run(path, cfg, engines):
    path = Path(path)
    data = path.read_bytes()
    if data.startswith(b"bad"):
        return [failed_output(path, "The image file is damaged and cannot be opened.")]
    if data.startswith(b"crash"):
        raise RuntimeError("unexpected")
    sheet_id = hashlib.sha256(data).hexdigest()[:12]
    roll = data.decode().split(":")[1]
    record = make_record(sheet_id=sheet_id, roll=roll, filename=path.name)
    record = record.model_copy(
        update={"source": record.source.model_copy(update={"sha256": hashlib.sha256(data).hexdigest()})}
    )
    flat = np.full((100, 200, 3), 255, np.uint8)
    return [PipelineOutput(record, {"flat": flat, "annotated": flat})]


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr("bubblesheet.service.run", fake_run)
    svc = ExtractionService(CFG, root=tmp_path / "store", engines=object())
    svc.sheet_timeout = None  # in this process, so the stand-in pipeline above is used
    yield svc
    svc.db.close()


def write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(text.encode())


def test_batch_keeps_going_after_bad_files_and_flags_duplicate_rolls(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    write(folder, "b.png", "bad file")
    write(folder, "c.png", "crash please")
    write(folder, "d.png", "sheet2:06613186")
    write(folder, "e.png", "sheet3:12345678")
    write(folder, "notes.txt", "ignored")
    result = service.process_batch(folder)
    assert len(result.processed) == 5
    statuses = {r["filename"]: r for r in service.list_records()}
    assert statuses["b.png"]["status"] == "failed" and statuses["c.png"]["status"] == "failed"
    assert DUPLICATE_ROLL in statuses["a.png"]["review_reasons"]
    assert DUPLICATE_ROLL in statuses["d.png"]["review_reasons"]
    assert DUPLICATE_ROLL not in statuses["e.png"]["review_reasons"]
    assert result.counts == {"total": 5, "needs_review": 2, "failed": 2}


def test_resume_skips_finished_files(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    service.process_batch(folder)
    write(folder, "b.png", "sheet2:22222222")
    result = service.process_batch(folder, resume=True)
    assert result.skipped == ["a.png"] and len(result.processed) == 1


def test_correction_that_fails_its_format_needs_confirmation(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    problems = service.apply_correction(sheet_id, "section", "AB", FieldStatus.OK, "Reviewer One")
    assert problems and service.get_record(sheet_id).fields["section"].status is FieldStatus.EMPTY
    assert (
        service.apply_correction(sheet_id, "section", "AB", FieldStatus.OK, "Reviewer One", confirm=True)
        == []
    )
    assert service.get_record(sheet_id).fields["section"].value == "AB"


def test_typed_date_is_stored_as_iso(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    service.db.conn.execute(
        "INSERT INTO fields (sheet_id, name, machine_status, final_status) "
        "VALUES (?, 'exam_date', 'unreadable', 'unreadable')",
        (sheet_id,),
    )
    assert service.apply_correction(sheet_id, "exam_date", "08/11/2024", FieldStatus.OK, "Reviewer One") == []
    assert service.get_record(sheet_id).fields["exam_date"].value == "2024-11-08"


def test_deleting_a_sheet_removes_rows_crops_and_files(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    stored = service.files.folder(sheet_id)
    assert (stored / "original.png").is_file() and (stored / "crops" / "student_name.png").is_file()
    assert (
        service.get_record(sheet_id).fields["student_name"].crop_path
        == f"sheets/{sheet_id}/crops/student_name.png"
    )
    assert service.delete_sheet(sheet_id)
    assert service.get_record(sheet_id) is None and not stored.exists()
    assert service.db.conn.execute("SELECT COUNT(*) FROM fields").fetchone()[0] == 0


def test_full_round_trip_export_after_review(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    service.apply_correction(sheet_id, "section", "C", FieldStatus.OK, "Reviewer One")
    service.finish_review(sheet_id, "Reviewer One")
    for fmt in ("csv", "json", "xlsx"):
        assert service.export(fmt, tmp_path / f"out.{fmt}").is_file()
    row = next(csv.DictReader((tmp_path / "out.csv").open(encoding="utf-8-sig")))
    assert row["roll_number"] == "06613186" and row["section"] == "C" and row["status"] == "reviewed"
    assert [c["field_name"] for c in service.corrections(sheet_id)] == ["section", "(sheet)"]


def test_the_database_can_be_used_from_another_thread(db):
    # Streamlit runs each rerun on a new thread with the same cached service (found by the app test)
    import threading

    db.save(make_record())
    seen = []
    thread = threading.Thread(target=lambda: seen.append(len(db.list())))
    thread.start()
    thread.join()
    assert seen == [1]


# ---------- found in the Phase 6 review ----------


@pytest.mark.parametrize(
    ("field", "typed", "saved"),
    [
        ("roll_number", "O6613186", "06613186"),
        ("roll_number", "0661 3186", "06613186"),
        ("section", "a", "A"),
    ],
)
def test_a_correction_is_saved_in_its_checked_form(service, tmp_path, field, typed, saved):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    assert service.apply_correction(sheet_id, field, typed, FieldStatus.OK, "Reviewer One") == []
    assert service.get_record(sheet_id).fields[field].value == saved


def test_a_date_typed_as_shown_in_iso_is_accepted(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    service.db.conn.execute(
        "INSERT INTO fields (sheet_id, name, machine_status, final_status) "
        "VALUES (?, 'exam_date', 'unreadable', 'unreadable')",
        (sheet_id,),
    )
    assert service.apply_correction(sheet_id, "exam_date", "2024-11-08", FieldStatus.OK, "Reviewer One") == []
    assert service.get_record(sheet_id).fields["exam_date"].value == "2024-11-08"


def test_reprocessing_that_changes_an_unchecked_field_reopens_the_review(db):
    db.save(make_record(status=RecordStatus.REVIEW_REQUIRED))
    db.correct("a1b2c3d4e5f6", "section", "B", FieldStatus.OK, "Reviewer One")
    db.finish_review("a1b2c3d4e5f6", "Reviewer One")
    db.save(make_record(name="Ali Rasa", status=RecordStatus.REVIEW_REQUIRED))  # a different machine reading
    record = db.get("a1b2c3d4e5f6")
    assert record.status is RecordStatus.REVIEW_REQUIRED
    assert any("changed after review" in r for r in record.review_reasons)
    assert record.fields["section"].value == "B"  # the person's correction still stands


def test_resume_retries_failed_files(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "bad file")
    service.process_batch(folder)
    result = service.process_batch(folder, resume=True)
    assert result.skipped == [] and len(result.processed) == 1


# ---------- Phase 8: privacy, monitoring, improvement loop ----------


def test_delete_one_student_by_roll_number(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    write(folder, "b.png", "sheet2:22222222")
    service.process_batch(folder)
    gone = service.delete_student("06613186")
    assert len(gone) == 1
    remaining = service.list_records()
    assert [r["filename"] for r in remaining] == ["b.png"]
    assert not service.files.folder(gone[0]).exists()


def test_purge_removes_only_records_older_than_the_retention_period(service, tmp_path):
    from datetime import UTC, datetime, timedelta

    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    service.process_batch(folder)
    assert service.purge(days=30) == []  # processed just now
    later = datetime.now(UTC) + timedelta(days=31)
    assert len(service.purge(days=30, now=later)) == 1
    assert service.list_records() == []


def test_purge_without_a_retention_period_keeps_everything(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    service.process_batch(folder)
    assert service.cfg.settings.storage.retention_days is None
    assert service.purge() == [] and len(service.list_records()) == 1


def test_stats_for_monitoring(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    write(folder, "b.png", "bad file")
    service.process_batch(folder)
    stats = service.stats()
    assert stats["total"] == 2 and stats["failure_rate"] == 0.5
    assert stats["top_reasons"][0][1] == 1


def test_corrections_export_pairs_the_machine_reading_with_the_fix(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    service.apply_correction(sheet_id, "student_name", "Ali Raza Khan", FieldStatus.OK, "Reviewer One")
    path = service.export_corrections(tmp_path / "corrections.csv")
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert rows == [rows[0]] and rows[0]["machine_raw"] == "Ali Raza"
    assert rows[0]["corrected_value"] == "Ali Raza Khan" and rows[0]["crop_path"].endswith("student_name.png")


# ---------- found in the Phase 8 review ----------


@pytest.mark.parametrize("bad_id", ["../..", "..", "../x", "a1b2c3d4e5f6/..", "", "A1B2C3D4E5F6", "xyz"])
def test_only_a_real_sheet_id_names_a_storage_folder(tmp_path, bad_id):
    # Checked on the path only: nothing is created or deleted
    from bubblesheet.storage.files import FileStore

    with pytest.raises(ValueError):
        FileStore(tmp_path / "store").folder(bad_id)


@pytest.mark.parametrize("bad_id", ["..", "../x", "a1b2c3d4e5f6/.."])
def test_delete_with_a_bad_id_touches_nothing(service, tmp_path, bad_id):
    # Every id here resolves inside this test's own temporary folder
    target = tmp_path / "store" / "x"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("keep")
    assert service.delete_sheet(bad_id) is False
    assert (target / "keep.txt").is_file()


def test_files_are_removed_only_for_a_stored_sheet(service):
    folder = service.files.folder("abcdefabcdef")
    folder.mkdir(parents=True)
    assert service.delete_sheet("abcdefabcdef") is False
    assert folder.is_dir()  # not in the database: nothing is touched


def test_find_a_student_whose_bubbles_were_not_read(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    # the bubbles could not be read; the handwritten number is only a suggestion (rule 7)
    service.db.conn.execute(
        "UPDATE fields SET final_value = NULL, final_status = 'ambiguous', machine_value = NULL, "
        "machine_raw = '0661?186', details = ? WHERE name = 'roll_number'",
        ('{"alternatives": ["06613186"]}',),
    )
    assert service.find_student("06613186") == [sheet_id]
    assert service.delete_student("06613186") == [sheet_id]


def test_deleting_a_student_removes_their_corrections_too(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    sheet_id = service.process_batch(folder).processed[0]
    service.apply_correction(sheet_id, "student_name", "Ali Raza Khan", FieldStatus.OK, "Reviewer One")
    service.delete_student("06613186")
    assert service.db.conn.execute("SELECT COUNT(*) FROM corrections").fetchone()[0] == 0


def test_review_rate_counts_sheets_already_reviewed(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "sheet:06613186")
    write(folder, "b.png", "sheet2:22222222")
    ids = service.process_batch(folder).processed
    service.db.flag(ids[0], "The section box is empty.")
    service.finish_review(ids[0], "Reviewer One")
    stats = service.stats()
    assert stats["review_rate"] == 0.5  # the reviewed sheet still needed review
    assert stats["open_reviews"] == 0
    assert stats["top_reasons"] == [("The section box is empty.", 1)]


def test_purge_refuses_a_period_below_one_day(service):
    with pytest.raises(ValueError):
        service.purge(days=0)
