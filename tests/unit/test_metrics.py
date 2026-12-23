"""Scoring rules, checked against small examples worked out by hand."""

import numpy as np
import pytest

from bubblesheet.config import load_config
from bubblesheet.evaluation import metrics as m
from bubblesheet.evaluation.failures import is_failure
from bubblesheet.models import FieldResult, FieldStatus

FIELDS = load_config().fields.fields
ROLL, NAME, DATE, SECTION = (
    FIELDS["roll_number"],
    FIELDS["student_name"],
    FIELDS["exam_date"],
    FIELDS["section"],
)
T = m.TruthKind
OUT = m.Outcome


def ok(value: str) -> FieldResult:
    return FieldResult(status=FieldStatus.OK, value=value)


def st(status: FieldStatus) -> FieldResult:
    return FieldResult(status=status)


# ---------- comparing values ----------


def test_collapse():
    assert m.collapse("  Muhammad   Ali ") == "muhammad ali"


def test_iso_date():
    assert m.to_iso_date("08/11/2024", "%d/%m/%Y") == "2024-11-08"
    assert m.to_iso_date("29/02/2024", "%d/%m/%Y") == "2024-02-29"
    assert m.to_iso_date("31/02/2026", "%d/%m/%Y") is None


def test_names_ignore_case_and_spaces():
    assert m.score_field(m.FieldTruth(T.VALUE, "Muhammad Ali"), ok("MUHAMMAD  ali "), NAME) is OUT.CORRECT


def test_date_compared_as_iso():
    truth = m.FieldTruth(T.VALUE, "08/11/2024")
    assert m.score_field(truth, ok("2024-11-08"), DATE) is OUT.CORRECT
    assert m.score_field(truth, ok("2024-08-11"), DATE) is OUT.WRONG_VALUE  # day and month swapped


# ---------- leading zeros ----------


def test_lost_leading_zero_is_wrong():
    truth = m.FieldTruth(T.VALUE, "06613186")
    assert m.score_field(truth, ok("06613186"), ROLL) is OUT.CORRECT
    assert m.score_field(truth, ok("6613186"), ROLL) is OUT.WRONG_VALUE
    assert m.cer([("06613186", "6613186")]) == m.Cer(edits=1, chars=8)


# ---------- the table in docs/EVALUATION.md ----------


@pytest.mark.parametrize(
    ("kind", "result", "expected"),
    [
        (T.VALUE, ok("A"), OUT.CORRECT),
        (T.VALUE, ok("B"), OUT.WRONG_VALUE),
        (T.VALUE, st(FieldStatus.UNREADABLE), OUT.REFUSED),
        (T.VALUE, st(FieldStatus.AMBIGUOUS), OUT.REFUSED),
        (T.VALUE, st(FieldStatus.EMPTY), OUT.MISSED),
        (T.VALUE, st(FieldStatus.ABSENT), OUT.MISSED),
        (T.EMPTY, st(FieldStatus.EMPTY), OUT.CORRECT),
        (T.EMPTY, ok("A"), OUT.INVENTED),
        (T.EMPTY, st(FieldStatus.ABSENT), OUT.WRONG_STATUS),
        (T.EMPTY, st(FieldStatus.UNREADABLE), OUT.WRONG_STATUS),
        (T.ABSENT, st(FieldStatus.ABSENT), OUT.CORRECT),
        (T.ABSENT, ok("A"), OUT.INVENTED),
        (T.ABSENT, st(FieldStatus.EMPTY), OUT.WRONG_STATUS),
        (T.VALUE, None, OUT.NOT_REPORTED),
        (T.EMPTY, None, OUT.NOT_REPORTED),
    ],
)
def test_outcome_table(kind, result, expected):
    truth = m.FieldTruth(kind, "A" if kind is T.VALUE else None)
    assert m.score_field(truth, result, SECTION) is expected


def test_empty_and_absent_are_different():
    empty, absent = m.FieldTruth(T.EMPTY), m.FieldTruth(T.ABSENT)
    assert m.score_field(empty, st(FieldStatus.EMPTY), SECTION) is OUT.CORRECT
    assert m.score_field(empty, st(FieldStatus.ABSENT), SECTION) is OUT.WRONG_STATUS
    assert m.score_field(absent, st(FieldStatus.ABSENT), SECTION) is OUT.CORRECT
    assert m.score_field(absent, st(FieldStatus.EMPTY), SECTION) is OUT.WRONG_STATUS


# ---------- "?" columns: the right answer is a refusal ----------


def test_blank_or_double_column_must_be_refused():
    # Truth holds the full true number, but one column is blank, so the bubbles alone cannot give it.
    truth = m.FieldTruth(T.REFUSE, "06613186")
    refused = FieldResult(status=FieldStatus.AMBIGUOUS, raw="0661?186")
    assert m.score_field(truth, refused, ROLL) is OUT.REFUSED
    assert not is_failure(truth, OUT.REFUSED)
    # Giving the true number anyway means a digit was guessed (for example from the written number)
    assert m.score_field(truth, ok("06613186"), ROLL) is OUT.WRONG_VALUE
    assert is_failure(truth, OUT.WRONG_VALUE)
    assert m.score_field(truth, st(FieldStatus.EMPTY), ROLL) is OUT.MISSED


def test_refusing_a_readable_value_is_still_a_failure():
    assert is_failure(m.FieldTruth(T.VALUE, "06613186"), OUT.REFUSED)


def test_wrong_value_outcomes_are_the_silent_ones():
    assert m.WRONG_VALUE_OUTCOMES == {OUT.WRONG_VALUE, OUT.INVENTED, OUT.MISSED}


# ---------- CER ----------


def test_cer_classic_example():
    assert m.cer([("kitten", "sitting")]) == m.Cer(3, 6)
    assert m.cer([("kitten", "sitting")]).rate == pytest.approx(0.5)


def test_cer_is_total_edits_over_total_chars():
    # (1 edit + 5 edits) / (3 + 5 chars). A refusal costs every character.
    result = m.cer([("abc", "abd"), ("hello", "")])
    assert result == m.Cer(6, 8)
    assert result.rate == pytest.approx(0.75)


def test_cer_with_nothing_to_score():
    assert m.cer([]).rate is None


# ---------- boxes ----------

IDENTITY = np.eye(3).tolist()


def test_iou_and_coverage_by_hand():
    # Two 10 x 10 squares overlapping by half: intersection 50, union 150.
    iou, cover = m.quad_overlap(m.map_quad((0, 0, 10, 10), IDENTITY), m.map_quad((5, 0, 15, 10), IDENTITY))
    assert iou == pytest.approx(1 / 3)
    assert cover == pytest.approx(0.5)


def test_bigger_box_covers_but_fails_iou():
    iou, cover = m.quad_overlap(m.map_quad((0, 0, 10, 10), IDENTITY), m.map_quad((0, 0, 30, 10), IDENTITY))
    assert iou == pytest.approx(1 / 3)
    assert cover == pytest.approx(1.0)


def test_boxes_compared_after_the_homography():
    shift = [[1, 0, 100], [0, 1, 50], [0, 0, 1]]
    quad = m.map_quad((0, 0, 10, 10), shift)
    assert quad.tolist() == [[100, 50], [110, 50], [110, 60], [100, 60]]
    iou, _ = m.quad_overlap(quad, m.map_quad((100, 50, 110, 60), IDENTITY))
    assert iou == pytest.approx(1.0)


def test_disjoint_boxes():
    assert m.quad_overlap(m.map_quad((0, 0, 10, 10), IDENTITY), m.map_quad((20, 20, 30, 30), IDENTITY)) == (
        0,
        0,
    )


# ---------- counts and timing ----------


def test_count_shows_count_beside_percent():
    assert str(m.Count(11, 12)) == "11/12 (91.7%)"
    assert m.Count(0, 0).rate is None
    assert str(m.Count(0, 0)) == "not applicable (0 sheets)"


def test_timing_stats():
    stats = m.timing_stats([40, 10, 30, 20])
    assert stats == {"mean": 25, "median": 25, "p95": 40, "n": 4}
    assert m.timing_stats(list(range(1, 21)))["p95"] == 19  # nearest rank: ceil(0.95 * 20) = 19th
    assert m.timing_stats([])["mean"] is None


# ---------- corner error (Phase 2) ----------


def test_corner_error_by_hand():
    shift = [[1, 0, 3], [0, 1, 4], [0, 0, 1]]  # every corner moves 3 right and 4 down: 5 px
    assert m.corner_error(shift, IDENTITY, 1240, 1754) == pytest.approx(5.0)
    assert m.corner_error(IDENTITY, IDENTITY, 1240, 1754) == 0


def test_upside_down_page_has_a_huge_corner_error():
    turn = [[-1, 0, 1239], [0, -1, 1753], [0, 0, 1]]
    assert m.corner_error(turn, IDENTITY, 1240, 1754) == pytest.approx(np.hypot(1239, 1753))
