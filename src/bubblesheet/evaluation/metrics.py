"""Scoring rules for the evaluator. Plain functions on plain values, so each can be checked by hand.

The rules follow `docs/EVALUATION.md`. In short:
- every expected field gets one outcome (correct, wrong value, refused, missed, invented, ...);
- the headline numbers are counts over sheets or fields, always kept as `count / total`.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import cv2
import numpy as np
from rapidfuzz.distance import Levenshtein

from bubblesheet.config import FieldSpec, Hint
from bubblesheet.models import FieldResult, FieldStatus

# ---------- what the truth says ----------


class TruthKind(StrEnum):
    VALUE = "value"  # the sheet holds a value that should be read
    EMPTY = "empty"  # the label is printed but the box is blank
    ABSENT = "absent"  # this layout does not have the field
    REFUSE = "refuse"  # roll number with a blank or double-marked column: the right answer is null + review


@dataclass(frozen=True)
class FieldTruth:
    kind: TruthKind
    value: str | None = None  # the true text, also kept for REFUSE so CER can be computed
    mode: str | None = None  # "print" or "hand" in the starter labels


class Outcome(StrEnum):
    CORRECT = "correct"
    WRONG_VALUE = "wrong_value"  # an ok value that does not match, or any value where a refusal was due
    REFUSED = "refused"  # unreadable or ambiguous
    MISSED = "missed"  # said empty or absent where there was a value
    INVENTED = "invented"  # gave a value where the box is blank or the field does not exist
    WRONG_STATUS = "wrong_status"  # empty and absent confused, or refused a blank box
    NOT_REPORTED = "not_reported"  # the record has no entry for this field


# Outcomes that put a wrong value into a record. In a record marked "review not required",
# any of these is a silent error.
WRONG_VALUE_OUTCOMES = frozenset({Outcome.WRONG_VALUE, Outcome.INVENTED, Outcome.MISSED})


def is_wrong_value(truth: FieldTruth, outcome: Outcome) -> bool:
    """True when the record holds a wrong value for this field.

    A field left out of the record where there was something to read counts too: to a person reading
    the record it looks the same as a value read as empty.
    """
    if outcome in WRONG_VALUE_OUTCOMES:
        return True
    return outcome is Outcome.NOT_REPORTED and truth.kind in (TruthKind.VALUE, TruthKind.REFUSE)


_REFUSAL_STATUSES = (FieldStatus.UNREADABLE, FieldStatus.AMBIGUOUS)
_NO_VALUE_STATUSES = (FieldStatus.EMPTY, FieldStatus.ABSENT)


# ---------- comparing values ----------


def collapse(text: str) -> str:
    """Trim, collapse runs of spaces to one, ignore case."""
    return re.sub(r"\s+", " ", text).strip().casefold()


def to_iso_date(text: str, date_format: str) -> str | None:
    """`08/11/2024` with `%d/%m/%Y` becomes `2024-11-08`. A text that is not a real date gives None."""
    try:
        return datetime.strptime(text.strip(), date_format).date().isoformat()
    except ValueError:
        return None


def comparable(value: str, spec: FieldSpec, *, is_truth: bool) -> str:
    """The form in which a value is compared with the truth.

    Names and free text ignore case and extra spaces. IDs and codes are compared exactly, so a lost
    leading zero is a mistake. Dates are compared as ISO dates: the truth is written as on the sheet,
    while a system value is already ISO (`DESIGN.md` section 1).
    """
    if spec.hint in (Hint.NAME, Hint.TEXT):
        return collapse(value)
    if spec.hint is Hint.DATE and is_truth and spec.date_format:
        return to_iso_date(value, spec.date_format) or value
    return value


def score_field(truth: FieldTruth, result: FieldResult | None, spec: FieldSpec) -> Outcome:
    """One field's outcome, following the table in `docs/EVALUATION.md`."""
    if result is None:
        return Outcome.NOT_REPORTED
    status = result.status

    if truth.kind is TruthKind.REFUSE:
        if status in _REFUSAL_STATUSES:
            return Outcome.REFUSED
        if status is FieldStatus.OK:
            return Outcome.WRONG_VALUE  # a value where a column was blank or double-marked is a guess
        return Outcome.MISSED

    if truth.kind is TruthKind.VALUE:
        if status is FieldStatus.OK:
            if truth.value is None or result.value is None:
                raise ValueError("a VALUE truth and an ok result must both hold text")
            same = comparable(truth.value, spec, is_truth=True) == comparable(
                result.value, spec, is_truth=False
            )
            return Outcome.CORRECT if same else Outcome.WRONG_VALUE
        if status in _REFUSAL_STATUSES:
            return Outcome.REFUSED
        return Outcome.MISSED

    # EMPTY or ABSENT: there is nothing to read
    if status is FieldStatus.OK:
        return Outcome.INVENTED
    expected = FieldStatus.EMPTY if truth.kind is TruthKind.EMPTY else FieldStatus.ABSENT
    return Outcome.CORRECT if status is expected else Outcome.WRONG_STATUS


# ---------- character error rate ----------


@dataclass(frozen=True)
class Cer:
    edits: int
    chars: int

    @property
    def rate(self) -> float | None:
        return self.edits / self.chars if self.chars else None


def cer(pairs: Iterable[tuple[str, str]]) -> Cer:
    """Total edit distance over total true characters, for `(truth, reading)` pairs.

    A missing reading is passed as `""`, so refusing costs every character and cannot improve CER.
    """
    edits = chars = 0
    for truth, reading in pairs:
        edits += Levenshtein.distance(truth, reading)
        chars += len(truth)
    return Cer(edits, chars)


# ---------- boxes ----------


def map_quad(box: Sequence[float], matrix: Sequence[Sequence[float]]) -> np.ndarray:
    """The four corners of an `x0, y0, x1, y1` box after a 3 x 3 homography, as a 4 x 2 array."""
    x0, y0, x1, y1 = box
    corners = np.array([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], dtype=np.float64)
    mapped = cv2.perspectiveTransform(corners, np.asarray(matrix, dtype=np.float64))
    return mapped[0].astype(np.float32)


def corner_error(
    found: Sequence[Sequence[float]], truth: Sequence[Sequence[float]], width: int, height: int
) -> float:
    """Largest distance, in original-image pixels, between where two matrices put the page corners.

    `found` is the system's flat-to-image matrix and `truth` the label's clean-to-image matrix. A page
    that is flat but upside down puts each corner on the opposite one, so the error is huge.
    """
    corners = np.array([[[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]]], dtype=np.float64)
    a = cv2.perspectiveTransform(corners, np.asarray(found, dtype=np.float64))[0]
    b = cv2.perspectiveTransform(corners, np.asarray(truth, dtype=np.float64))[0]
    return float(np.linalg.norm(a - b, axis=1).max())


def quad_overlap(truth: np.ndarray, found: np.ndarray) -> tuple[float, float]:
    """`(IoU, coverage)` of two convex quadrilaterals. Coverage is the share of the truth inside `found`."""
    a_truth = abs(cv2.contourArea(truth))
    a_found = abs(cv2.contourArea(found))
    if a_truth == 0 or a_found == 0:
        return 0.0, 0.0
    inter, _ = cv2.intersectConvexConvex(truth, found)
    inter = max(float(inter), 0.0)
    union = a_truth + a_found - inter
    return inter / union, inter / a_truth


# ---------- counts ----------


@dataclass(frozen=True)
class Count:
    """A rate that always travels with its count, such as 11/12. No total means "not applicable"."""

    count: int
    total: int

    @property
    def rate(self) -> float | None:
        return self.count / self.total if self.total else None

    def __str__(self) -> str:
        if not self.total:
            return "not applicable (0 sheets)"
        return f"{self.count}/{self.total} ({100 * self.count / self.total:.1f}%)"

    def as_dict(self) -> dict[str, float | int | None]:
        return {"count": self.count, "total": self.total, "rate": self.rate}


def count(flags: Iterable[bool]) -> Count:
    values = list(flags)
    return Count(sum(values), len(values))


def timing_stats(times_ms: Sequence[float]) -> dict[str, float | None]:
    """Mean, median and 95th percentile (nearest rank)."""
    if not times_ms:
        return {"mean": None, "median": None, "p95": None, "n": 0}
    ordered = sorted(times_ms)
    rank = max(1, -(-95 * len(ordered) // 100))  # ceil(0.95 * n)
    return {
        "mean": statistics.fmean(ordered),
        "median": statistics.median(ordered),
        "p95": ordered[rank - 1],
        "n": len(ordered),
    }
