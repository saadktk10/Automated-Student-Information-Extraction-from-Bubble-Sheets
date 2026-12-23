"""Recognise: crop cleaning and blank detection, engine agreement, field statuses from readings, and
the written-roll cross-check that may flag but never fill. All with fake engines."""

import cv2
import numpy as np
import pytest

from bubblesheet.config import load_config
from bubblesheet.models import FieldResult, FieldStatus
from bubblesheet.ocr.fake import FakeEngine
from bubblesheet.pipeline import enhance, omr, recognise
from bubblesheet.pipeline import locate as lc
from bubblesheet.pipeline.run import (
    NOT_READ,
    WRITTEN_DIFFERS,
    WRITTEN_SUGGESTION,
    RollReading,
    cross_check_roll,
    read_text_fields,
)

CFG = load_config()
RC = CFG.settings.recognise
W, H = CFG.settings.page.width, CFG.settings.page.height


def page_norm(img):
    return enhance.for_omr(img, CFG.settings.omr)


def blank():
    return np.full((H, W, 3), 255, np.uint8)


BOX = (330, 250, 800, 306)


def boxed(text=None):
    img = blank()
    cv2.rectangle(img, BOX[:2], BOX[2:], (0, 0, 0), 2)
    if text:
        cv2.putText(img, text, (345, 290), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    return img


# ---------- prepare ----------


def test_empty_box_is_empty_once_its_border_is_erased():
    prepared = recognise.prepare(page_norm(boxed()), BOX, RC)
    assert prepared.empty and prepared.image is None


def test_underline_alone_is_empty():
    img = blank()
    cv2.line(img, (600, 324), (1130, 324), (0, 0, 0), 2)
    assert recognise.prepare(page_norm(img), (600, 276, 1130, 330), RC).empty


def test_writing_is_kept_trimmed_and_enlarged():
    prepared = recognise.prepare(page_norm(boxed("Ali")), BOX, RC)
    assert not prepared.empty and prepared.ink > RC.ink_empty_max
    x0, _, x1, _ = prepared.ink_box
    assert 340 <= x0 and x1 < 450  # trimmed to the word, not the whole box
    assert prepared.image.shape[0] >= RC.text_height


def test_a_single_small_letter_is_not_empty():
    img = boxed()
    cv2.putText(img, "C", (345, 290), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
    assert not recognise.prepare(page_norm(img), BOX, RC).empty


# ---------- read ----------


def fixed(name, text, conf=0.9):
    return FakeEngine(name, lambda crop, hint: (text, conf))


def test_two_engines_agree_ignoring_case_and_spaces():
    reading = recognise.read(
        np.zeros((10, 10), np.uint8), "name", fixed("a", "Ali  Raza"), fixed("b", "ali raza")
    )
    assert reading.text == "Ali Raza" and reading.agreed and reading.alternatives == []


def test_two_engines_disagree_and_both_are_kept():
    reading = recognise.read(
        np.zeros((10, 10), np.uint8), "name", fixed("a", "Ali Raza"), fixed("b", "Ali Rasa")
    )
    assert reading.agreed is False and reading.alternatives == ["Ali Rasa"]


def test_names_are_never_corrected():
    assert recognise.tidy("  muhamad   ALi ") == "muhamad ALi"


# ---------- field statuses from readings ----------


class FakeEngines:
    def __init__(self, answers):
        self.answers = answers

    def get(self, name):
        return self.answers[name]


def located_one(name, kind="box", doubtful=False):
    hit = lc.LabelHit(name, name, name, (110, 268, 260, 290), 100, 2)
    located = lc.Located(fields={name: lc.FieldLocation(hit, BOX, kind, 100, doubtful)})
    issues = [NOT_READ] + (["Where it is written is unclear; check it."] if doubtful else [])
    results = {name: FieldResult(status=FieldStatus.UNREADABLE, method="locate", box=BOX, issues=issues)}
    return located, results


def run_read(name, text, img=None, conf=0.9, doubtful=False, settings=None, second=None):
    cfg = CFG if settings is None else CFG.model_copy(update={"settings": settings})
    located, results = located_one(name, doubtful=doubtful)
    engines = {
        "easyocr": fixed("easyocr", text, conf),
        "tesseract": fixed("tesseract", text, conf),
        "trocr": fixed("trocr", text, conf),
    }
    if second:
        engines[second[0]] = fixed(second[0], second[1])
    reasons = read_text_fields(
        page_norm(img if img is not None else boxed("x x x")), results, located, cfg, FakeEngines(engines)
    )
    return results[name], reasons


def test_a_read_name_is_ok_with_its_text():
    result, reasons = run_read("student_name", "Ali Raza")
    assert result.status is FieldStatus.OK and result.value == "Ali Raza" and reasons == []


def test_a_date_is_stored_as_iso_with_the_written_text_in_raw():
    result, _ = run_read("exam_date", "08/11/2024")
    assert result.value == "2024-11-08" and result.raw == "08/11/2024"


def test_an_impossible_date_is_unreadable():
    result, reasons = run_read("exam_date", "31/02/2026")
    assert result.status is FieldStatus.UNREADABLE and result.value is None and result.raw == "31/02/2026"
    assert "not a real date" in reasons[0]


def test_an_empty_box_is_empty_and_asks_for_review():
    result, reasons = run_read("section", "INVENTED", img=boxed())
    assert result.status is FieldStatus.EMPTY and result.value is None
    assert reasons == ["The section box is empty."]


def test_a_doubtful_place_keeps_the_reading_only_as_a_suggestion():
    result, _ = run_read("student_name", "Answer Sheet", doubtful=True)
    assert result.status is FieldStatus.UNREADABLE and result.value is None and result.raw == "Answer Sheet"


def test_engines_that_disagree_make_the_field_ambiguous():
    recog = RC.model_copy(update={"second_for": {"name": "trocr"}})
    settings = CFG.settings.model_copy(update={"recognise": recog})
    result, reasons = run_read("student_name", "Ali Raza", settings=settings, second=("trocr", "Ali Rasa"))
    assert result.status is FieldStatus.AMBIGUOUS and result.value is None
    assert result.alternatives == ["Ali Rasa"] and "disagree" in reasons[0]


# ---------- written roll cross-check ----------

R, PITCH = 12, 34


def roll_page(number_marks, written=None):
    img = blank()
    for c, marks in enumerate(number_marks):
        for r in range(10):
            centre = (800 + c * PITCH, 300 + r * PITCH)
            cv2.circle(img, centre, R, (0, 0, 0), 2)
            if r in marks:
                cv2.circle(img, centre, R - 1, (20, 20, 20), cv2.FILLED)
    if written:
        cv2.putText(img, written, (790, 300 - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    return img


def roll_reading(img):
    norm = page_norm(img)
    grid = omr.find_id_grid(norm, [], CFG.fields, CFG.settings.omr)
    result = omr.decode(omr.fill_scores(norm, grid, CFG.settings.omr), CFG.settings.omr)
    status = FieldStatus.OK if result.complete else FieldStatus.AMBIGUOUS
    field = FieldResult(
        status=status,
        value=result.raw if result.complete else None,
        raw=result.raw,
        method="omr",
        box=grid.box,
    )
    return norm, RollReading("roll_number", field, grid, result, [])


def digits_engine(text, conf=0.9):
    engine = fixed("tesseract", text, conf)
    return FakeEngines({"tesseract": engine, "easyocr": engine, "trocr": engine})


def marks(number):
    return [[int(d)] for d in number]


def test_written_number_that_differs_flags_the_bubbles():
    norm, roll = roll_reading(roll_page(marks("06613186"), "06613188"))
    reasons = cross_check_roll(roll, norm, None, CFG, digits_engine("06613188"))
    assert reasons == [WRITTEN_DIFFERS]
    assert roll.field.status is FieldStatus.AMBIGUOUS and roll.field.value is None
    assert roll.field.raw == "06613186" and roll.field.alternatives == ["06613188"]


def test_matching_written_number_changes_nothing():
    norm, roll = roll_reading(roll_page(marks("06613186"), "06613186"))
    assert cross_check_roll(roll, norm, None, CFG, digits_engine("06613186")) == []
    assert roll.field.status is FieldStatus.OK and roll.field.value == "06613186"


def test_written_number_never_fills_a_blank_column():
    columns = marks("06613186")
    columns[2] = []
    norm, roll = roll_reading(roll_page(columns, "06613186"))
    reasons = cross_check_roll(roll, norm, None, CFG, digits_engine("06613186"))
    assert reasons == [WRITTEN_SUGGESTION]
    assert roll.field.value is None and roll.field.raw == "06?13186"
    assert roll.field.alternatives == ["06613186"]  # offered to the reviewer, not used


@pytest.mark.parametrize(("text", "conf"), [("06613188", 0.2), ("0661318", 0.95)])
def test_unsure_or_wrong_length_written_reading_is_ignored(text, conf):
    norm, roll = roll_reading(roll_page(marks("06613186"), "06613188"))
    assert cross_check_roll(roll, norm, None, CFG, digits_engine(text, conf)) == []
    assert roll.field.status is FieldStatus.OK


# ---------- found by the engine comparison ----------


def test_name_and_text_charsets_allow_spaces_between_words():
    # Without the space, EasyOCR joined "Muhammad Ali" into "MuhammadAli" on every dev name
    assert " " in CFG.settings.ocr.charset["name"]


def test_an_underline_broken_into_pieces_is_still_erased():
    # On photos the underline breaks up; each piece is under half the crop width (dev C_04, C_08)
    img = blank()
    for x0 in (600, 790, 980):
        cv2.line(img, (x0, 324), (x0 + 150, 324), (0, 0, 0), 2)
    assert recognise.prepare(page_norm(img), (600, 276, 1130, 330), RC).empty


# ---------- found in the Phase 5 review ----------


@pytest.mark.slow
def test_real_tesseract_respects_the_character_limit():
    # On Windows pytesseract keeps quotes inside the option, so a quoted whitelist was ignored
    from bubblesheet.ocr.tesseract_engine import TesseractEngine

    img = np.full((80, 360), 255, np.uint8)
    cv2.putText(img, "AB12", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.8, 0, 4)
    text, conf = TesseractEngine(CFG.settings.ocr).recognise(img, "digits")
    assert text and set(text) <= set("0123456789 ")
    assert 0 <= conf <= 1


def test_a_tall_one_alone_in_a_box_is_not_empty():
    img = boxed()
    cv2.line(img, (400, 256), (400, 300), (0, 0, 0), 3)  # a handwritten "1" nearly the box's height
    assert not recognise.prepare(page_norm(img), BOX, RC).empty


def test_a_tall_one_before_other_letters_stays_in_the_crop():
    img = boxed()
    cv2.line(img, (400, 256), (400, 300), (0, 0, 0), 3)
    cv2.putText(img, "abc", (420, 292), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    prepared = recognise.prepare(page_norm(img), BOX, RC)
    assert prepared.ink_box[0] <= 400


def test_a_long_dash_inside_the_box_is_writing():
    img = boxed()
    cv2.line(img, (420, 278), (500, 278), (0, 0, 0), 3)
    assert not recognise.prepare(page_norm(img), BOX, RC).empty


def test_agreement_raises_confidence():
    reading = recognise.read(
        np.zeros((10, 10), np.uint8),
        "name",
        fixed("a", "Ali Raza", 0.6),
        fixed("b", "Ali Raza", 0.5),
        agree_bonus=0.2,
    )
    assert reading.agreed and reading.confidence == pytest.approx(0.8)


def test_second_engine_reading_nothing_is_not_agreement():
    reading = recognise.read(np.zeros((10, 10), np.uint8), "name", fixed("a", "Ali Raza"), fixed("b", ""))
    assert reading.agreed is False


def test_a_name_the_second_engine_cannot_read_goes_to_review():
    recog = RC.model_copy(update={"second_for": {"name": "trocr"}})
    settings = CFG.settings.model_copy(update={"recognise": recog})
    result, reasons = run_read("student_name", "Ali Raza", settings=settings, second=("trocr", ""))
    assert result.status is FieldStatus.AMBIGUOUS and result.value is None


@pytest.mark.slow
def test_real_tesseract_keeps_the_gap_between_names():
    # A whitelist without the space made Tesseract join every name; names need the space
    from bubblesheet.ocr.tesseract_engine import TesseractEngine

    img = np.full((80, 520), 255, np.uint8)
    cv2.putText(img, "Ali Raza", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.8, 0, 4)
    text, _ = TesseractEngine(CFG.settings.ocr).recognise(img, "name")
    assert " " in text
