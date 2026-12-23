"""Locate: rows of OCR words, label matching (specific synonyms first), value regions for the three
styles, and one-to-one assignment, on pages drawn in code with a fake OCR."""

import cv2
import numpy as np

from bubblesheet.config import load_config
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline import enhance
from bubblesheet.pipeline import locate as lc

CFG = load_config()
LC = CFG.settings.locate


def w(text, x0, y0, x1, y1):
    return Word(text, 0.9, (x0, y0, x1, y1))


# ---------- rows ----------


def test_row_keeps_words_in_order_when_a_later_word_sits_a_pixel_higher():
    # "of" is one pixel higher than "Date": reading top to bottom meets it first (dev sheet B_01)
    words = [w("of", 164, 591, 179, 604), w("Exam", 187, 592, 232, 604), w("Date", 119, 592, 157, 604)]
    rows = lc.text_rows(words, LC.row_gap, LC.same_line_overlap)
    assert [[x.text for x in row] for row in rows] == [["Date", "of", "Exam"]]


def test_far_apart_words_on_one_line_are_separate_rows():
    words = [w("Paper", 119, 506, 165, 521), w("Code", 693, 505, 734, 518)]
    assert len(lc.text_rows(words, LC.row_gap, LC.same_line_overlap)) == 2


# ---------- label matching ----------


def hits_of(words):
    strong, _ = lc.match_labels(words, CFG.fields, LC)
    return {h.field: h for h in strong}


def test_subject_code_is_not_taken_as_subject():
    hits = hits_of([w("Subject", 100, 100, 180, 120), w("Code", 190, 100, 240, 120)])
    assert set(hits) == {"subject_code"}
    assert hits["subject_code"].synonym == "Subject Code"


def test_father_guardian_name_is_not_the_student_name():
    words = [
        w("Father", 100, 100, 160, 120),
        w("/", 165, 100, 170, 120),
        w("Guardian", 175, 100, 260, 120),
        w("Name", 265, 100, 320, 120),
    ]
    assert set(hits_of(words)) == {"father_name"}


def test_s_o_d_o_is_matched():
    assert set(hits_of([w("S/O,", 100, 100, 140, 120), w("D/O:", 145, 100, 190, 120)])) == {"father_name"}


def test_candidate_signature_is_ignored():
    hits = hits_of([w("Candidate", 100, 100, 190, 120), w("Signature", 195, 100, 280, 120)])
    assert set(hits) == {lc.IGNORE}


def test_label_and_value_in_one_ocr_word_are_split():
    hits = hits_of([w("Class:11th", 100, 100, 200, 120)])
    assert set(hits) == {"class"}
    assert hits["class"].box[2] < 200  # the label part only


def test_small_ocr_slip_still_matches_and_a_bigger_one_is_weak():
    strong, weak = lc.match_labels(
        [w("Regrtration", 100, 100, 200, 120), w("#", 205, 100, 215, 120)], CFG.fields, LC
    )
    assert [h.field for h in strong] == ["registration_number"]
    strong, weak = lc.match_labels(
        [w("Fatbxr's", 100, 100, 180, 120), w("Nqme", 185, 100, 240, 120)], CFG.fields, LC
    )
    assert not strong and [h.field for h in weak] == ["father_name"]


# ---------- value regions on drawn pages ----------

PAGE_W, PAGE_H = CFG.settings.page.width, CFG.settings.page.height


def blank():
    return np.full((PAGE_H, PAGE_W, 3), 255, np.uint8)


def layout_of(img):
    return lc.page_layout(enhance.for_omr(img, CFG.settings.omr), [], LC, CFG.settings.omr)


def regions(hit_box, img):
    hit = lc.LabelHit("student_name", "Student Name", "Student Name", hit_box, 100, 2)
    return lc.candidate_regions(hit, layout_of(img), PAGE_W, PAGE_H, LC)


def test_box_to_the_right_of_the_label():  # layout A
    img = blank()
    cv2.rectangle(img, (330, 250), (800, 306), (0, 0, 0), 2)
    kind, box, _ = regions((110, 268, 260, 290), img)[0]
    assert kind == "box"
    assert abs(box[0] - 330) <= 4 and abs(box[2] - 800) <= 4 and abs(box[1] - 250) <= 4


def test_value_below_the_label_inside_its_cell():  # layout B
    img = blank()
    cv2.rectangle(img, (110, 240), (630, 326), (0, 0, 0), 2)
    kind, box, _ = regions((118, 248, 260, 262), img)[0]
    assert kind == "cell"
    assert box[1] > 262 and box[3] < 326 and box[0] > 110 and box[2] < 630


def test_writing_area_above_an_underline():  # layout C
    img = blank()
    cv2.line(img, (600, 324), (1130, 324), (0, 0, 0), 2)
    kind, box, _ = regions((380, 300, 470, 320), img)[0]
    assert kind == "underline"
    assert abs(box[0] - 600) <= 3 and abs(box[2] - 1130) <= 3 and box[1] < 300 < box[3]


def test_each_region_goes_to_one_field_only():
    img = blank()
    cv2.rectangle(img, (330, 250), (800, 306), (0, 0, 0), 2)
    hits = [
        lc.LabelHit("student_name", "Student Name", "Student Name", (110, 268, 260, 290), 100, 2),
        lc.LabelHit("father_name", "Father's Name", "Father's Name", (110, 268, 260, 290), 90, 2),
    ]
    found = lc.find_fields(hits, layout_of(img), CFG.fields, LC)
    assert found["student_name"].kind == "box"
    assert found.get("father_name") is None or found["father_name"].kind != "box"


# ---------- found in the Phase 4 review ----------


def _a_page():
    """Layout A in miniature: a header line with the word 'Candidate', and one labelled value box."""
    img = blank()
    cv2.rectangle(img, (330, 250), (800, 306), (0, 0, 0), 2)
    return img


HEADER = lc.LabelHit("student_name", "Candidate", "Candidate", (420, 160, 520, 180), 100, 1)


def test_a_word_in_running_header_text_never_takes_a_field():
    # "Student Name" was misread, so only the header word "Candidate" matches: there is no box or
    # line for it, so the field must not be placed in the free space after the header.
    found = lc.find_fields([HEADER], layout_of(_a_page()), CFG.fields, LC)
    assert (
        "student_name" not in found or found["student_name"].kind != "right" or found["student_name"].doubtful
    )


def test_specific_label_with_a_box_wins_over_a_one_word_match():
    real = lc.LabelHit("student_name", "Student Name", "Studemt Name", (110, 268, 260, 290), 92, 2)
    found = lc.find_fields([HEADER, real], layout_of(_a_page()), CFG.fields, LC)
    assert found["student_name"].kind == "box"
    assert not found["student_name"].doubtful


def test_ignored_label_reserves_its_cell():
    img = blank()
    cv2.rectangle(img, (110, 240), (630, 326), (0, 0, 0), 2)  # the signature cell
    ignore = lc.LabelHit(
        lc.IGNORE, "Candidate Signature", "Candidate Signature", (118, 248, 300, 262), 100, 2
    )
    candidate = lc.LabelHit("student_name", "Candidate", "Candidate", (118, 248, 200, 262), 100, 1)
    found = lc.find_fields([ignore, candidate], layout_of(img), CFG.fields, LC)
    assert "student_name" not in found


def test_two_strong_labels_with_their_own_boxes_make_the_field_doubtful():
    # "Signature" was lost by OCR, so the signature cell's "Candidate" competes with the real label
    img = blank()
    cv2.rectangle(img, (110, 240), (630, 326), (0, 0, 0), 2)
    cv2.rectangle(img, (640, 240), (1150, 326), (0, 0, 0), 2)
    real = lc.LabelHit("student_name", "Name of Candidate", "Narne of Candidate", (118, 248, 300, 262), 94, 3)
    stray = lc.LabelHit("student_name", "Candidate", "Candidate", (648, 248, 730, 262), 100, 1)
    found = lc.find_fields([real, stray], layout_of(img), CFG.fields, LC)
    assert found["student_name"].label is real
    assert found["student_name"].doubtful


def test_weak_class_match_is_absent_when_semester_was_found():
    from bubblesheet.pipeline.run import located_fields

    sem = lc.LabelHit("semester", "Semester", "Semester", (110, 268, 260, 290), 100, 1)
    located = lc.Located(
        fields={"semester": lc.FieldLocation(sem, (330, 250, 800, 306), "box", 100)},
        weak={"class": lc.LabelHit("class", "Class", "Glass", (110, 400, 200, 420), 80, 1)},
    )
    results, reasons = located_fields(located, CFG)
    assert results["class"].status.value == "absent"
    assert not any("class" in r for r in reasons)


def test_subject_and_subject_code_on_the_same_page():
    words = [
        w("Subject", 100, 300, 180, 320),
        w("Subject", 100, 400, 180, 420),
        w("Code", 190, 400, 240, 420),
    ]
    strong, _ = lc.match_labels(words, CFG.fields, LC)
    got = sorted((h.field, h.box[1]) for h in strong)
    assert got == [("subject_code", 400), ("subject_name", 300)]


def test_required_field_without_a_label_is_unreadable_and_optional_one_absent():
    from bubblesheet.pipeline.run import located_fields

    results, reasons = located_fields(lc.Located(), CFG)
    assert results["student_name"].status.value == "unreadable"
    assert "The student name label was not found on the page." in reasons
    assert results["class"].status.value == "unreadable"  # neither class nor semester found
    assert any("None of the labels class, semester" in r for r in reasons)
    assert all(r.value is None and r.confidence == 0 for r in results.values())


def test_doubtful_placement_adds_a_review_sentence():
    from bubblesheet.pipeline.run import located_fields

    hit = lc.LabelHit("student_name", "Candidate", "Candidate", (420, 160, 520, 180), 100, 1)
    located = lc.Located(
        fields={"student_name": lc.FieldLocation(hit, (530, 150, 1100, 190), "right", 100, True)}
    )
    results, reasons = located_fields(located, CFG)
    assert results["student_name"].status.value == "unreadable"
    assert any("unclear" in r for r in reasons)
