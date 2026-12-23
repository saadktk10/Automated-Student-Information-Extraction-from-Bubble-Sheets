"""Validation: each format rule (one valid, two invalid), dates, look-alike swaps only where the
format fixes the character type, names untouched, confidence, and the record's review status."""

import pytest

from bubblesheet.config import load_config
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord, Source
from bubblesheet.pipeline import validate as v

CFG = load_config()
SPECS = CFG.fields.fields


def check(name, text, confidence=0.9):
    result = FieldResult(status=FieldStatus.OK, value=text, raw=text, confidence=confidence)
    return v.check_value(name, result, SPECS[name], CFG)


@pytest.mark.parametrize(
    ("name", "good", "bad1", "bad2"),
    [
        ("registration_number", "2024-GCU-74115", "2024-GCU-7411", "24-GCU-74115"),
        ("subject_code", "CHM-110", "CHEMI-110", "CHM-1100"),
        ("section", "A", "AB", "A1"),  # a lone "1" becomes the letter I: the format allows only a letter
        ("semester", "7th", "9th", "seventh"),
        ("class", "11th", "8th", "13th"),
        ("student_name", "Muhammad Ali", "M", "Ali 2"),
        ("father_name", "O'Brien-Khan", "4li", "-"),
        ("subject_name", "Computer Science", "Chem1stry!", "X"),
    ],
)
def test_format_rules(name, good, bad1, bad2):
    ok, reasons = check(name, good)
    assert ok.status is FieldStatus.OK and ok.value == good and reasons == []
    for bad in (bad1, bad2):
        result, reasons = check(name, bad)
        assert result.status is FieldStatus.UNREADABLE and result.value is None
        assert result.raw == bad and len(reasons) == 1
        assert bad not in reasons[0]  # the sentence never repeats the value


def test_dates_must_exist_on_the_calendar():
    result, _ = check("exam_date", "31/02/2026")
    assert result.status is FieldStatus.UNREADABLE and result.raw == "31/02/2026"
    result, _ = check("exam_date", "29/02/2024")
    assert result.value == "2024-02-29" and result.raw == "29/02/2024"
    assert check("exam_date", "29/02/2023")[0].status is FieldStatus.UNREADABLE


def test_o_becomes_zero_only_where_a_digit_is_required():
    result, _ = check("registration_number", "2O24-GCU-74115")
    assert result.value == "2024-GCU-74115" and result.raw == "2O24-GCU-74115"
    assert any("look-alike" in i for i in result.issues)
    result, _ = check("subject_code", "0IL-1O1")  # letters part: 0 -> O, I stays; digits part: O -> 0
    assert result.value == "OIL-101"


def test_lower_case_letters_in_a_letters_part_are_fine():
    assert check("registration_number", "2024-gcu-74115")[0].value == "2024-GCU-74115"


def test_names_are_never_changed():
    result, _ = check("student_name", "Muhamad Al1")
    assert result.status is FieldStatus.UNREADABLE  # the digit fails the name rule; no swap to "l"
    assert result.raw == "Muhamad Al1"
    result, _ = check("student_name", "muhamad  ali")
    assert result.value == "muhamad ali"  # spaces tidied, spelling and case untouched


def test_one_of_ignores_case_and_returns_the_listed_spelling():
    assert check("semester", "7TH")[0].value == "7th"
    assert check("semester", "6th.")[0].value == "6th"


def test_low_confidence_makes_a_valid_reading_ambiguous():
    cfg = CFG.model_copy(
        update={
            "settings": CFG.settings.model_copy(
                update={
                    "review": CFG.settings.review.model_copy(update={"min_confidence": {"subject_code": 0.5}})
                }
            )
        }
    )
    result = FieldResult(status=FieldStatus.OK, value="CHM-110", raw="CHM-110", confidence=0.3)
    checked, reasons = v.check_value("subject_code", result, SPECS["subject_code"], cfg)
    assert checked.status is FieldStatus.AMBIGUOUS and checked.value is None
    assert checked.alternatives == ["CHM-110"] and "low confidence" in reasons[0]


def test_other_statuses_pass_through():
    empty = FieldResult(status=FieldStatus.EMPTY)
    assert v.check_value("section", empty, SPECS["section"], CFG) == (empty, [])


# ---------- the record ----------

SHA = "ab" * 32


def record(fields, warnings=()):
    from bubblesheet.models import Quality

    return SheetRecord(
        sheet_id=SHA[:12],
        source=Source(filename="s.png", sha256=SHA, width=1, height=1),
        pipeline_version="t",
        status=RecordStatus.REVIEW_NOT_REQUIRED,
        fields=fields,
        quality=Quality(warnings=list(warnings)),
    )


GOOD = {
    "student_name": "Ali Raza",
    "father_name": "Imran Raza",
    "roll_number": "06613186",
    "registration_number": "2024-GCU-74115",
    "semester": "7th",
    "section": "A",
    "subject_name": "Mathematics",
    "subject_code": "MTH-201",
    "exam_date": "08/11/2024",
}


def good_fields():
    out = {n: FieldResult(status=FieldStatus.OK, value=t, raw=t, confidence=0.9) for n, t in GOOD.items()}
    out["class"] = FieldResult(status=FieldStatus.ABSENT)
    return out


def test_a_clean_record_needs_no_review_and_keeps_the_leading_zero():
    checked = v.check_record(record(good_fields()), CFG)
    assert checked.status is RecordStatus.REVIEW_NOT_REQUIRED and checked.review_reasons == []
    assert checked.fields["roll_number"].value == "06613186"
    assert checked.fields["exam_date"].value == "2024-11-08"


def test_one_bad_format_sends_the_record_to_review():
    fields = good_fields()
    fields["subject_code"] = FieldResult(status=FieldStatus.OK, value="PSI-I0", raw="PSI-I0")
    checked = v.check_record(record(fields), CFG)
    assert checked.status is RecordStatus.REVIEW_REQUIRED
    assert checked.fields["subject_code"].status is FieldStatus.UNREADABLE


def test_an_empty_required_field_needs_review():
    fields = good_fields()
    fields["section"] = FieldResult(status=FieldStatus.EMPTY, issues=["The section box is empty."])
    checked = v.check_record(record(fields), CFG)
    assert checked.status is RecordStatus.REVIEW_REQUIRED
    assert any("section" in r for r in checked.review_reasons)


def test_both_class_and_semester_filled_needs_review():
    fields = good_fields()
    fields["class"] = FieldResult(status=FieldStatus.OK, value="11th", raw="11th")
    checked = v.check_record(record(fields), CFG)
    assert any("only one is expected" in r for r in checked.review_reasons)


def test_a_quality_warning_needs_review():
    checked = v.check_record(record(good_fields(), ["The image is dark. Retake it in better light."]), CFG)
    assert checked.status is RecordStatus.REVIEW_REQUIRED
