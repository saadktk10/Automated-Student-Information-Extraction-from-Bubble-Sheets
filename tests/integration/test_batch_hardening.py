"""Batch hardening (Phase 8): a sheet that runs too long is stopped and the rest go on; the same file
twice gives one record and a clear note; logs carry sheet ids and timings, never field values or file
names. Worker processes are started, so these are slow."""

import json

import pytest

from bubblesheet.config import load_config
from bubblesheet.service import TIMEOUT, ExtractionService

CFG = load_config()


@pytest.fixture
def service(tmp_path):
    svc = ExtractionService(CFG, root=tmp_path / "store", engines=object())
    svc.runner = "tests.unit.fake_runners:run"
    svc.sheet_timeout = 15  # the first job also starts the worker process
    yield svc
    svc.db.close()


def write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


@pytest.mark.slow
def test_a_sheet_that_runs_too_long_is_stopped_and_the_batch_goes_on(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a_first.png", "sheet one")
    write(folder, "b_slow.png", "sleep:60")
    write(folder, "c_after.png", "sheet three")
    result = service.process_batch(folder)
    assert result.timed_out == ["b_slow.png"]
    by_name = {r["filename"]: r for r in service.list_records()}
    assert by_name["b_slow.png"]["status"] == "failed"
    assert by_name["b_slow.png"]["review_reasons"] == [TIMEOUT]
    assert by_name["a_first.png"]["status"] == by_name["c_after.png"]["status"] == "review_not_required"


@pytest.mark.slow
def test_the_same_file_twice_gives_one_record_and_a_note(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "a.png", "same bytes")
    write(folder, "copy_of_a.png", "same bytes")
    result = service.process_batch(folder)
    assert result.duplicates == [("copy_of_a.png", "a.png")]
    assert len(service.list_records()) == 1


@pytest.mark.slow
def test_logs_hold_ids_and_timings_but_no_values_or_file_names(service, tmp_path):
    folder = tmp_path / "in"
    write(folder, "roll_06613186.png", "sheet one")
    service.process_batch(folder)
    text = service.log_path.read_text(encoding="utf-8")
    entries = [json.loads(line) for line in text.splitlines()]
    stored = [e for e in entries if e["event"] == "sheet stored"]
    assert stored and len(stored[0]["sheet_id"]) == 12
    assert "Secret Name" not in text and "06613186" not in text


@pytest.mark.slow
def test_a_crashed_worker_is_reported_as_a_crash_not_a_timeout(service, tmp_path):
    from bubblesheet.service import CRASHED

    service.runner = "tests.unit.fake_runners:crash"
    folder = tmp_path / "in"
    write(folder, "a.png", "crash now")
    write(folder, "b.png", "sheet two")
    result = service.process_batch(folder)
    by_name = {r["filename"]: r for r in service.list_records()}
    assert by_name["a.png"]["review_reasons"] == [CRASHED]
    assert by_name["b.png"]["status"] == "review_not_required"
    assert result.timed_out == []
