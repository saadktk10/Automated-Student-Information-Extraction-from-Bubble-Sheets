"""The evaluator: truth from labels, a hand-worked two-sheet run, and both stand-in pipelines on dev."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from bubblesheet.config import load_config
from bubblesheet.evaluation import dummy
from bubblesheet.evaluation import evaluate as ev
from bubblesheet.evaluation import metrics as m
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, Rectification, SheetRecord, Source

CFG = load_config()
T = m.TruthKind
IDENTITY = np.eye(3).tolist()

FULL = {
    "student_name": "Ali Raza",
    "father_name": "Imran Raza",
    "roll_number": "06613186",
    "registration_number": "2024-GCU-74115",
    "class": None,
    "semester": "7th",
    "section": "A",
    "subject_name": "Mathematics",
    "subject_code": "MTH-201",
    "exam_date": "08/11/2024",
}


def _label(name, ground, *, columns, empty=(), boxes=None, expected_review=False):
    return {
        "file": f"images/{name}.png",
        "sheet_id": name,
        "field_modes": {k: "print" for k in ground},
        "ground_truth": ground,
        "omr": {"field": "roll_number", "column_marks": columns, "decoded": ""},
        "expected_review": expected_review,
        "empty_fields": list(empty),
        "field_boxes_clean": {k: {"box": list(v)} for k, v in (boxes or {}).items()},
        "clean_to_image_homography": IDENTITY,
    }


ONE_MARK = [[0], [6], [6], [1], [3], [1], [8], [6]]

# ---------- truth from labels ----------


def test_truth_keeps_leading_zeros_and_tells_empty_from_absent():
    label = _label(
        "s", {**FULL, "section": None}, columns=ONE_MARK, empty=["section"], boxes={"section": (0, 0, 1, 1)}
    )
    truths = ev.truths_from_label(label, CFG.fields)
    assert truths["roll_number"] == m.FieldTruth(T.VALUE, "06613186", "print")
    assert truths["section"].kind is T.EMPTY
    assert truths["class"].kind is T.ABSENT


@pytest.mark.parametrize("columns", [[[0], [], [6]], [[0], [6, 1], [6]]], ids=["blank", "double"])
def test_bad_column_means_refuse(columns):
    truths = ev.truths_from_label(_label("s", FULL, columns=columns), CFG.fields)
    assert truths["roll_number"].kind is T.REFUSE
    assert truths["roll_number"].value == "06613186"  # kept for CER


def test_contradictory_labels_are_rejected():
    with pytest.raises(ev.LabelError, match="listed in empty_fields"):
        ev.truths_from_label(_label("s", FULL, columns=ONE_MARK, empty=["section"]), CFG.fields)
    with pytest.raises(ev.LabelError, match="not listed in empty_fields"):
        ev.truths_from_label(
            _label("s", {**FULL, "section": None}, columns=ONE_MARK, boxes={"section": (0, 0, 1, 1)}),
            CFG.fields,
        )
    with pytest.raises(ev.LabelError, match="must be a string"):
        ev.truths_from_label(_label("s", {**FULL, "roll_number": 6613186}, columns=ONE_MARK), CFG.fields)


# ---------- the locked split ----------


def test_test_split_needs_final_and_approval(tmp_path, monkeypatch):
    with pytest.raises(ev.NotApproved, match="final run"):
        ev.split_dir("test", final=False)
    monkeypatch.setattr(ev, "APPROVAL_FILE", tmp_path / "missing-approval")
    with pytest.raises(ev.NotApproved, match="approval"):
        ev.split_dir("test", final=True)


# ---------- a two-sheet run, worked out by hand ----------
#
# S1: one mark per column. Not flagged. Student name read with one wrong letter -> a silent error.
#     Labelled boxes: student (found exactly) and roll (found shifted by half: IoU 1/3, coverage 1/2).
# S2: blank roll column, empty section, layout with class. Flagged, roll refused, the rest correct.
#     Labelled boxes: student, roll, section. The system gives no boxes.


def _record(path: Path, status, reasons, fields, matrix=IDENTITY) -> SheetRecord:
    sha = "ab" * 32
    return SheetRecord(
        sheet_id=sha[:12],
        source=Source(filename=path.name, sha256=sha, width=10, height=10),
        pipeline_version="test",
        status=status,
        review_reasons=reasons,
        rectification=Rectification(flat_to_image=matrix),
        fields=fields,
    )


def _ok(value, box=None):
    return FieldResult(status=FieldStatus.OK, value=value, raw=value, box=box)


@pytest.fixture
def two_sheet_split(tmp_path: Path) -> Path:
    folder = tmp_path / "dev"
    (folder / "labels").mkdir(parents=True)
    (folder / "images").mkdir()
    s2_truth = {
        **FULL,
        "student_name": "Sara Khan",
        "class": "9th",
        "semester": None,
        "section": None,
        "roll_number": "12345678",
    }
    labels = {
        "S1": _label(
            "S1",
            FULL,
            columns=ONE_MARK,
            boxes={"student_name": (0, 0, 10, 10), "roll_number": (0, 20, 10, 30)},
        ),
        "S2": _label(
            "S2",
            s2_truth,
            columns=[[1], [], [3], [4], [5], [6], [7], [8]],
            empty=["section"],
            boxes={
                "student_name": (0, 0, 10, 10),
                "roll_number": (0, 20, 10, 30),
                "section": (0, 40, 10, 50),
            },
            expected_review=True,
        ),
    }
    rows = [
        ["sheet_id", "layout", "capture", "writing", "omr_condition", "empty_field", "split"],
        ["S1", "A", "scan_clean", "printed", "normal", "", "dev"],
        ["S2", "C", "photo", "printed", "blank", "section", "dev"],
    ]
    with (folder / "splits.csv").open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    for name, label in labels.items():
        (folder / "labels" / f"{name}.json").write_text(json.dumps(label), encoding="utf-8")
        Image.new("L", (10, 10), 255).save(folder / "images" / f"{name}.png")
    return tmp_path


def _fake_pipeline(path: Path) -> SheetRecord:
    if path.stem == "S1":
        fields = {k: _ok(v) for k, v in FULL.items() if v is not None}
        fields["student_name"] = _ok("Ali Rasa", box=(0, 0, 10, 10))  # one wrong letter
        fields["roll_number"] = _ok("06613186", box=(5, 20, 15, 30))  # shifted by half its width
        fields["exam_date"] = _ok("2024-11-08")
        fields["class"] = FieldResult(status=FieldStatus.ABSENT)
        return _record(path, RecordStatus.REVIEW_NOT_REQUIRED, [], fields)
    fields = {
        "student_name": _ok("Sara Khan"),
        "father_name": _ok("Imran Raza"),
        "roll_number": FieldResult(status=FieldStatus.AMBIGUOUS, raw="1?345678"),
        "registration_number": _ok("2024-GCU-74115"),
        "class": _ok("9th"),
        "semester": FieldResult(status=FieldStatus.ABSENT),
        "section": FieldResult(status=FieldStatus.EMPTY),
        "subject_name": _ok("Mathematics"),
        "subject_code": _ok("MTH-201"),
        "exam_date": _ok("2024-11-08"),
    }
    return _record(path, RecordStatus.REVIEW_REQUIRED, ["A roll number column is blank."], fields)


def test_two_sheet_run_matches_hand_count(two_sheet_split, tmp_path):
    out_dir, summary = ev.evaluate(
        "dev", _fake_pipeline, "fake", CFG, data_root=two_sheet_split, out_root=tmp_path / "eval"
    )
    h = summary["headline"]
    assert h["roll_all_sheets"] == m.Count(1, 2)
    assert h["roll_single_mark"] == m.Count(1, 1)
    assert h["correct_refusal"] == m.Count(1, 1)
    assert h["student_name"] == m.Count(1, 2)
    assert h["father_name"] == m.Count(2, 2)
    assert h["field_detection"] == m.Count(1, 5)  # S1 student only; S1 roll IoU 1/3; S2 gave no boxes
    assert h["field_fully_covered"] == m.Count(1, 5)
    assert h["complete_record"] == m.Count(0, 2)
    assert h["silent_error_of_unflagged"] == m.Count(1, 1)
    assert h["silent_error_of_all"] == m.Count(1, 2)
    assert h["review_rate"] == m.Count(1, 2)
    assert h["review_agreement"] == m.Count(2, 2)
    assert h["pages_upright"] == m.Count(2, 2)  # both records use the labels' own (identity) matrix
    # "Ali Rasa" against "Ali Raza": 1 edit over 8 + 9 characters of student names
    assert summary["per_field"]["student_name"]["cer"] == m.Cer(1, 17)
    # S2 roll refused: all 8 characters count as missing in the final value
    assert summary["per_field"]["roll_number"]["cer"] == m.Cer(8, 16)
    assert summary["per_field"]["roll_number"]["cer_raw"] == m.Cer(1, 16)  # "1?345678" vs "12345678"
    assert summary["per_field"]["section"]["outcomes"] == {"correct": 2}
    assert summary["breakdown"]["layout"]["C"]["correct_refusal"] == m.Count(1, 1)
    assert summary["breakdown"]["layout"]["A"]["correct_refusal"] == m.Count(0, 0)

    for name in ("summary.json", "summary.md", "per_sheet.csv", "failures/failures.csv"):
        assert (out_dir / name).is_file(), name
    with (out_dir / "per_sheet.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 20
    roll = next(r for r in rows if r["sheet"] == "S1" and r["field"] == "roll_number")
    assert roll["truth"] == "06613186" and roll["value"] == "06613186"
    with (out_dir / "failures" / "failures.csv").open(encoding="utf-8") as fh:
        failures = list(csv.DictReader(fh))
    assert [(f["sheet"], f["field"]) for f in failures] == [("S1", "student_name")]  # the refusal is right
    saved = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert saved["headline"]["silent_error_of_unflagged"] == {"count": 1, "total": 1, "rate": 1.0}
    assert saved["meta"]["config_hash"] == CFG.config_hash


def test_no_unflagged_sheets_gives_not_applicable(two_sheet_split, tmp_path):
    def flag_all(path):
        record = _fake_pipeline(path)
        return record.model_copy(update={"status": RecordStatus.REVIEW_REQUIRED, "review_reasons": ["x"]})

    _, summary = ev.evaluate("dev", flag_all, "fake", CFG, data_root=two_sheet_split, out_root=tmp_path / "e")
    assert summary["headline"]["silent_error_of_unflagged"].rate is None


# ---------- the stand-in pipelines on the real dev split ----------
# Dev has 24 sheets: 19 with one mark per column, 5 blank or double; 6 need review in the labels'
# own terms (5 bad rolls plus B_05's empty section; A_05 and C_05 have both).


def test_nothing_pipeline_scores_worst(tmp_path):
    _, summary = ev.evaluate("dev", dummy.nothing, "nothing", CFG, out_root=tmp_path)
    h = summary["headline"]
    assert h["sheets"] == 24
    assert h["pages_upright"] == m.Count(0, 24)  # no matrix at all
    assert h["roll_single_mark"] == m.Count(0, 19)
    assert h["correct_refusal"] == m.Count(0, 5)
    assert h["complete_record"] == m.Count(0, 24)
    assert h["field_detection"].count == 0
    assert h["review_rate"] == m.Count(24, 24)
    assert h["silent_error_of_unflagged"].rate is None  # nothing was marked review not required
    assert h["cer_printed"].rate == 1.0 and h["cer_handwritten"].rate == 1.0


def test_oracle_pipeline_scores_best(tmp_path):
    _, summary = ev.evaluate("dev", dummy.make_oracle(CFG), "oracle", CFG, out_root=tmp_path)
    h = summary["headline"]
    assert h["roll_all_sheets"] == m.Count(19, 24)  # refusals are right but not "correct"
    assert h["roll_single_mark"] == m.Count(19, 19)
    assert h["correct_refusal"] == m.Count(5, 5)
    assert h["complete_record"] == m.Count(19, 24)
    assert h["field_detection"].count == h["field_detection"].total > 0
    assert h["silent_error_of_all"] == m.Count(0, 24)
    assert h["review_rate"] == m.Count(6, 24)
    assert h["cer_printed"].rate == 0 and h["cer_handwritten"].rate == 0


# ---------- found in the Phase 1 review ----------


def test_leaving_a_field_out_of_an_unflagged_record_is_a_silent_error(two_sheet_split, tmp_path):
    def drop_father(path):
        record = _fake_pipeline(path)
        if path.stem == "S1":
            record.fields["student_name"] = _ok("Ali Raza")  # S1 now has no wrong value...
            del record.fields["father_name"]  # ...only a missing one
        return record

    _, summary = ev.evaluate("dev", drop_father, "fake", CFG, data_root=two_sheet_split, out_root=tmp_path)
    assert summary["headline"]["silent_error_of_unflagged"] == m.Count(1, 1)


def test_detection_maps_both_boxes_with_the_label_homography(two_sheet_split, tmp_path):
    # Spec (MASTER_PROMPT section 7): map both boxes with the label's homography. The record's own
    # matrix is not used, so a pipeline without one is still scored on where it looked.
    def no_matrix(path):
        return _fake_pipeline(path).model_copy(update={"rectification": Rectification()})

    _, summary = ev.evaluate("dev", no_matrix, "fake", CFG, data_root=two_sheet_split, out_root=tmp_path)
    assert summary["headline"]["field_detection"] == m.Count(1, 5)
