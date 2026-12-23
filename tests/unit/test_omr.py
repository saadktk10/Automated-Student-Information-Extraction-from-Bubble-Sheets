"""ID bubble grids drawn in code: digits, leading zero, blank, double and faint columns, missing
circles, other column counts, answer blocks rejected, and the roll field built from the result."""

import cv2
import numpy as np
import pytest

from bubblesheet.config import load_config
from bubblesheet.models import FieldStatus
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline import enhance, omr
from bubblesheet.pipeline.run import read_roll

CFG = load_config()
OC = CFG.settings.omr
R, PITCH = 12, 34
FAINT_GRAY = 160  # a light pencil mark


def draw_grid(img, origin, marks, rows=10, faint=(), missing=()):
    """Draw a bubble grid. `marks[c]` lists the filled rows of column c. `faint` and `missing` hold
    (row, col) pairs drawn lightly filled, or not drawn at all (a circle the detector cannot see)."""
    x0, y0 = origin
    for c, filled in enumerate(marks):
        for r in range(rows):
            if (r, c) in missing:
                continue
            centre = (x0 + c * PITCH, y0 + r * PITCH)
            cv2.circle(img, centre, R, 0, 2)
            cv2.putText(
                img, str(r % 10), (centre[0] - 5, centre[1] + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, 0, 1
            )
            if r in filled:
                cv2.circle(img, centre, R - 1, FAINT_GRAY if (r, c) in faint else 20, cv2.FILLED)
    return img


def page():
    return np.full((1754, 1240), 255, np.uint8)


def decode_page(img, words=()):
    norm = enhance.for_omr(img, OC)
    grid = omr.find_id_grid(norm, list(words), CFG.fields, OC)
    return grid, omr.decode(omr.fill_scores(norm, grid, OC), OC)


def columns(number: str):
    return [[int(d)] for d in number]


def test_every_digit_and_a_leading_zero_with_ten_columns():
    grid, result = decode_page(draw_grid(page(), (200, 300), columns("0123456789")))
    assert len(grid.xs) == 10 and len(grid.ys) == 10  # column count comes from the image
    assert result.raw == "0123456789"
    assert result.issues == []


def test_eight_columns_keep_the_leading_zero():
    _, result = decode_page(draw_grid(page(), (800, 300), columns("06613186")))
    assert result.raw == "06613186"
    assert isinstance(result.raw, str)


def test_blank_column_is_refused():
    marks = columns("06613186")
    marks[1] = []
    _, result = decode_page(draw_grid(page(), (800, 300), marks))
    assert result.raw == "0?613186"
    assert result.issues == ["Roll number column 2 has no filled bubble."]


def test_double_column_is_refused():
    marks = columns("06613186")
    marks[2] = [6, 1]
    _, result = decode_page(draw_grid(page(), (800, 300), marks))
    assert result.raw == "06?13186"
    assert result.issues == ["Roll number column 3 has two filled bubbles (1 and 6)."]


def test_faint_single_mark_decodes_normally():
    _, result = decode_page(draw_grid(page(), (800, 300), columns("06613186"), faint={(3, 4)}))
    assert result.raw == "06613186"


def test_faint_second_mark_still_counts_as_a_double():
    marks = columns("06613186")
    marks[4] = [3, 7]
    _, result = decode_page(draw_grid(page(), (800, 300), marks, faint={(7, 4)}))
    assert result.raw[4] == "?"


def test_missing_circles_are_filled_in_by_the_grid_fit():
    missing = {(1, 0), (4, 2), (9, 7), (5, 5), (2, 3), (8, 1)}  # empty bubbles only
    grid, result = decode_page(draw_grid(page(), (800, 300), columns("06613186"), missing=missing))
    assert len(grid.xs) == 8 and len(grid.ys) == 10
    assert grid.found == 80 - len(missing)
    assert result.raw == "06613186"


def test_answer_block_alone_is_not_an_id_grid():
    answers = draw_grid(page(), (200, 800), [[0], [1], [], [2]] * 1, rows=20)
    with pytest.raises(omr.GridNotFound):
        decode_page(answers)


def test_id_grid_is_chosen_beside_answer_blocks():
    img = draw_grid(page(), (800, 300), columns("06613186"))
    for block in range(3):
        draw_grid(img, (150 + block * 300, 900), [[1], [0], [3], [2]], rows=20)
    grid, result = decode_page(img)
    assert result.raw == "06613186"
    assert 750 < grid.xs[0] < 850  # the ID grid, not an answer block


def test_two_ten_row_blocks_are_settled_by_the_roll_label():
    img = draw_grid(page(), (800, 300), columns("06613186"))
    draw_grid(img, (150, 900), columns("1111"))
    label = [Word("ROLL", 0.9, (800, 230, 860, 250)), Word("NUMBER", 0.9, (870, 230, 960, 250))]
    _, result = decode_page(img, label)
    assert result.raw == "06613186"
    with pytest.raises(omr.GridNotFound, match="roll label"):
        decode_page(img)  # without a label nearby, refuse rather than guess


def test_decode_subtracts_the_empty_bubble_level():
    raw = np.full((10, 3), 0.24)  # blurry: empty bubbles score high, above the old 0.25 rule's reach
    raw[5, 0], raw[2, 1], raw[7, 2] = 0.9, 0.9, 0.9
    result = omr.decode(raw, OC)
    assert result.raw == "527"
    assert result.baseline == pytest.approx(0.24)


# ---------- the roll number field ----------


def test_roll_field_ok_is_a_string_with_its_zero():
    norm = enhance.for_omr(draw_grid(page(), (800, 300), columns("06613186")), OC)
    roll = read_roll(norm, ROLL_LABEL, CFG)
    assert roll.field.status is FieldStatus.OK
    assert roll.field.value == "06613186"
    assert roll.field.method == "omr" and roll.field.box is not None


def test_roll_field_with_a_double_column_has_no_value():
    marks = columns("06613186")
    marks[3] = [1, 9]
    roll = read_roll(enhance.for_omr(draw_grid(page(), (800, 300), marks), OC), ROLL_LABEL, CFG)
    assert roll.field.status is FieldStatus.AMBIGUOUS
    assert roll.field.value is None
    assert roll.field.raw == "066?3186"
    assert roll.reasons == ["Roll number column 4 has two filled bubbles (1 and 9)."]


def test_roll_field_with_the_wrong_number_of_columns_is_unreadable():
    roll = read_roll(enhance.for_omr(draw_grid(page(), (800, 300), columns("0661318")), OC), ROLL_LABEL, CFG)
    assert roll.field.status is FieldStatus.UNREADABLE
    assert roll.field.value is None and roll.field.raw == "0661318"
    assert "7 digits" in roll.reasons[0]


def test_no_grid_gives_an_unreadable_roll_field():
    roll = read_roll(enhance.for_omr(page(), OC), [], CFG)
    assert roll.field.status is FieldStatus.UNREADABLE
    assert roll.reasons == ["The roll number bubbles could not be found on the page."]


# ---------- found in the Phase 3 review ----------

ROLL_LABEL = [Word("ROLL", 0.9, (800, 230, 860, 250)), Word("NUMBER", 0.9, (870, 230, 960, 250))]


def test_lone_grid_without_a_roll_label_is_not_trusted():
    # Page words were read (OCR worked) but none is a roll label near the only 10-row block:
    # it could be another digit grid on the form, so the reading is kept but not trusted.
    norm = enhance.for_omr(draw_grid(page(), (800, 300), columns("12345678")), OC)
    other_words = [Word("Answers", 0.9, (100, 1500, 220, 1520))]
    roll = read_roll(norm, other_words, CFG)
    assert roll.field.status is FieldStatus.UNREADABLE
    assert roll.field.value is None and roll.field.raw == "12345678"
    assert any("label" in reason for reason in roll.reasons)
    labelled = read_roll(norm, ROLL_LABEL, CFG)
    assert labelled.field.status is FieldStatus.OK and labelled.field.value == "12345678"


def test_grid_with_unequal_row_and_column_spacing_is_rejected():
    img = page()
    for c, digit in enumerate("12345678"):  # columns 60 px apart, rows 34 px apart
        for r in range(10):
            centre = (500 + 60 * c, 300 + PITCH * r)
            cv2.circle(img, centre, R, 0, 2)
            if r == int(digit):
                cv2.circle(img, centre, R - 1, 20, cv2.FILLED)
    with pytest.raises(omr.GridNotFound):
        decode_page(img, ROLL_LABEL)


def test_heavily_shaded_grid_is_unreadable_not_silently_decoded():
    # Every bubble lightly shaded (as after erasing), plus one dark mark per column: subtracting the
    # median would hide the shading, so a raised empty-bubble level must stop the reading.
    marks = columns("06613186")
    shade = {(r, c) for c in range(8) for r in range(10) if r != int("06613186"[c])}
    shaded = [sorted(set(range(10))) for _ in range(8)]
    img = draw_grid(page(), (800, 300), shaded, faint=shade)
    norm = enhance.for_omr(img, OC)
    roll = read_roll(norm, ROLL_LABEL, CFG)
    assert marks  # the dark marks are the true number
    assert roll.field.status is FieldStatus.UNREADABLE
    assert roll.field.value is None
    assert any("shaded" in reason for reason in roll.reasons)
