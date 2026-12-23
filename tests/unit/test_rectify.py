"""Rectify and orientation on pages drawn in code: perspective, clipped markers, upside down,
90 degrees, no markers, blank page and an unrelated picture."""

import cv2
import numpy as np
import pytest
from tests.unit.drawn_pages import blank_form, photo_matrix, place

from bubblesheet.config import load_config
from bubblesheet.evaluation.metrics import corner_error
from bubblesheet.ocr.base import Word
from bubblesheet.pipeline import rectify as r
from bubblesheet.pipeline.errors import PageNotFound

CFG = load_config()
PAGE, RC, OC = CFG.settings.page, CFG.settings.rectify, CFG.settings.orientation


def _words(texts):
    return [Word(t, 0.9, (0, 0, 10, 10)) for t in texts]


def error(rect: r.Rectified, truth: np.ndarray) -> float:
    return corner_error(rect.flat_to_image, truth, PAGE.width, PAGE.height)


@pytest.fixture(scope="module")
def form():
    return blank_form(PAGE)


def test_straight_scan_is_unchanged(form):
    rect = r.rectify(form, PAGE, RC)
    assert rect.method == "markers"
    assert error(rect, np.eye(3)) < 1.5


@pytest.mark.parametrize(("angle", "tilt"), [(8, 0.0), (-11, 0.00008), (3, -0.00008)])
def test_photo_with_perspective(form, angle, tilt):
    truth = photo_matrix(PAGE, angle, 0.8, (750, 1000), tilt)
    rect = r.rectify(place(form, truth, (1500, 2000)), PAGE, RC)
    assert rect.method == "markers"
    assert error(rect, truth) < 2.0


def test_markers_clipped_by_the_image_border(form):
    # Rotating a full-size scan pushes all four squares partly off the image, as in dev sheet_A_02.
    truth = np.vstack([cv2.getRotationMatrix2D((PAGE.width / 2, PAGE.height / 2), 5, 1.0), [0, 0, 1]])
    image = place(form, truth, (PAGE.width, PAGE.height), background=255)
    rect = r.rectify(image, PAGE, RC)
    assert rect.method == "markers"
    assert error(rect, truth) < 2.0


def test_hollow_boxes_and_filled_bubbles_are_not_markers(form):
    shapes = r.find_marker_candidates(r.to_gray(form), RC)
    whole = [mk for mk in shapes if not mk.clipped]
    assert len(whole) == 4  # exactly the corner squares


def test_upside_down_page_is_turned_by_make_upright(form):
    truth = photo_matrix(PAGE, 180 + 4, 0.8, (750, 1000))
    rect = r.rectify(place(form, truth, (1500, 2000)), PAGE, RC)
    assert error(rect, truth) > 100  # the markers alone cannot tell which way is up

    def reader(image):  # a fake OCR: label words only when the page is upright
        return _words(["Student", "Name", "Section"] if image[150:170, 150:400].mean() < 250 else ["xqz"])

    upright, counts = r.make_upright(rect, reader, CFG.fields, PAGE, OC)
    assert counts == {0: 0, 180: 3}
    assert upright.rotation_deg == 180
    assert error(upright, truth) < 2.0
    assert upright.issues == []


def test_page_turned_90_degrees_becomes_portrait(form):
    truth = photo_matrix(PAGE, 90 + 3, 0.75, (1000, 750))
    rect = r.rectify(place(form, truth, (2000, 1500)), PAGE, RC)
    upright = rect if error(rect, truth) < 5 else r.rotate_180(rect, PAGE)
    assert error(upright, truth) < 2.0


def test_unclear_orientation_asks_for_review(form):
    rect = r.rectify(form, PAGE, RC)
    upright, counts = r.make_upright(rect, lambda image: _words(["noise"]), CFG.fields, PAGE, OC)
    assert counts == {0: 0, 180: 0}
    assert upright.rotation_deg == 0
    assert any("which way up" in issue for issue in upright.issues)


def test_no_markers_falls_back_to_the_page_outline():
    flat = blank_form(PAGE, markers=False)
    truth = photo_matrix(PAGE, 6, 0.8, (750, 1000))
    rect = r.rectify(place(flat, truth, (1500, 2000), background=60), PAGE, RC)
    assert rect.method == "outline"
    assert rect.issues and "page edge" in rect.issues[0]
    # The outline is the page edge, so the page lands close to, but not exactly on, the right place
    assert error(rect, truth) < 8


def test_blank_page_fails_clearly():
    with pytest.raises(PageNotFound, match="Retake"):
        r.rectify(np.full((1754, 1240, 3), 255, np.uint8), PAGE, RC)


def test_unrelated_picture_fails_clearly():
    rng = np.random.default_rng(0)
    noise = cv2.GaussianBlur(rng.integers(0, 255, (1200, 1600, 3), dtype=np.uint8), (31, 31), 0)
    with pytest.raises(PageNotFound):
        r.rectify(noise, PAGE, RC)


def test_order_clockwise_starts_top_left():
    points = np.array([[100, 900], [900, 100], [100, 100], [900, 900]], float)
    assert r.order_clockwise(points).tolist() == [[100, 100], [900, 100], [900, 900], [100, 900]]


def test_label_words_come_from_config():
    words = r.label_words(CFG.fields, OC.word_min_len)
    assert {"student", "father", "registration", "semester"} <= words
    assert "sec" not in words  # too short to be telling


def test_count_label_words_allows_small_ocr_errors():
    targets = {"student", "registration"}
    assert r.count_label_words(["Studemt", "Name:", "Registration"], targets, 85) == 2
    assert r.count_label_words(["tnedutS"], targets, 85) == 0  # upside-down text does not count


# ---------- found in the Phase 2 review ----------


def _lined_page() -> np.ndarray:
    """No markers and no visible page edge (white on white): only printed lines to go by."""
    img = np.full((PAGE.height, PAGE.width, 3), 255, np.uint8)
    for y in range(200, 1600, 120):
        cv2.line(img, (150, y), (1090, y), (0, 0, 0), 3)
    return img


def test_deskew_straightens_a_tilted_scan():
    truth = np.vstack([cv2.getRotationMatrix2D((PAGE.width / 2, PAGE.height / 2), 3, 1.0), [0, 0, 1]])
    rect = r.rectify(place(_lined_page(), truth, (PAGE.width, PAGE.height), background=255), PAGE, RC)
    assert rect.method == "deskew"
    assert error(rect, truth) < 4


def test_deskew_never_stretches_an_image_that_is_not_page_shaped():
    # A tilted page on a wide white canvas: straightening alone cannot find the page, so it must fail
    # rather than squeeze the whole canvas into a page.
    shift = np.array([[1, 0, 580], [0, 1, 0], [0, 0, 1]], float)
    tilt = np.vstack([cv2.getRotationMatrix2D((PAGE.width / 2, PAGE.height / 2), 3, 1.0), [0, 0, 1]])
    image = place(_lined_page(), shift @ tilt, (2400, PAGE.height), background=255)
    with pytest.raises(PageNotFound):
        r.rectify(image, PAGE, RC)


def test_sideways_photo_is_made_upright_and_reports_the_turn(form):
    def reader(image):
        return _words(["Student", "Name", "Section"] if image[150:170, 150:400].mean() < 250 else ["xqz"])

    for angle in (90 + 3, 270 - 4):
        truth = photo_matrix(PAGE, angle, 0.75, (1000, 750))
        rect = r.rectify(place(form, truth, (2000, 1500)), PAGE, RC)
        upright, _ = r.make_upright(rect, reader, CFG.fields, PAGE, OC)
        assert error(upright, truth) < 2.0
        assert upright.rotation_deg in (90, 270)


def test_ocr_failure_during_orientation_is_a_review_reason_not_a_crash(form):
    rect = r.rectify(form, PAGE, RC)

    def broken(image):
        raise r.EngineError("tesseract crashed")

    upright, counts = r.make_upright(rect, broken, CFG.fields, PAGE, OC)
    assert upright.rotation_deg == 0
    assert counts == {}
    assert any("could not be checked" in issue for issue in upright.issues)
