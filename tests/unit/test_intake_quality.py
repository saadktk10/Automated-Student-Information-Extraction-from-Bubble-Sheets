"""Intake (file types, PDF pages, EXIF, limits, damaged files), quality warnings, and the runner's
handling of files it cannot read."""

import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image
from tests.unit.drawn_pages import blank_form

from bubblesheet.config import load_config
from bubblesheet.models import RecordStatus
from bubblesheet.pipeline import intake, quality
from bubblesheet.pipeline.errors import UnsupportedFile
from bubblesheet.pipeline.run import Engines, run

CFG = load_config()
LIMITS, QC = CFG.settings.intake, CFG.settings.quality


def _picture(width=120, height=80) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    img.paste((0, 0, 0), (0, 0, 20, 10))  # a black mark in the top-left corner
    return img


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "TIFF"])
def test_raster_formats_load(tmp_path, fmt):
    path = tmp_path / f"sheet.{fmt.lower()}"
    _picture().save(path, fmt)
    pages = intake.load(path, LIMITS)
    assert len(pages) == 1
    page = pages[0]
    assert page.image.shape == (80, 120, 3)
    assert page.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert page.sheet_id == page.sha256[:12]
    assert page.file_type == {"JPEG": "jpeg", "PNG": "png", "TIFF": "tiff"}[fmt]


def test_two_page_pdf_gives_two_sheet_ids(tmp_path):
    path = tmp_path / "two.pdf"
    _picture().save(path, "PDF", save_all=True, append_images=[_picture(80, 120)])
    pages = intake.load(path, LIMITS)
    assert [p.page_number for p in pages] == [1, 2]
    assert pages[0].sheet_id != pages[1].sheet_id
    assert pages[0].sha256 == pages[1].sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    expected = hashlib.sha256(path.read_bytes() + b":page:2").hexdigest()[:12]
    assert pages[1].sheet_id == expected


def test_type_comes_from_content_not_extension(tmp_path):
    png_named_jpg = tmp_path / "photo.jpg"
    _picture().save(png_named_jpg, "PNG")
    assert intake.load(png_named_jpg, LIMITS)[0].file_type == "png"
    text_named_jpg = tmp_path / "notes.jpg"
    text_named_jpg.write_text("not an image")
    with pytest.raises(UnsupportedFile, match="not a JPG, PNG, TIFF or PDF"):
        intake.load(text_named_jpg, LIMITS)


def test_damaged_file(tmp_path):
    path = tmp_path / "broken.jpg"
    _picture().save(path, "JPEG")
    path.write_bytes(path.read_bytes()[:40])  # keeps the JPEG signature, loses the picture
    with pytest.raises(UnsupportedFile, match="damaged"):
        intake.load(path, LIMITS)


def test_oversized_file_and_too_many_pixels(tmp_path):
    path = tmp_path / "big.png"
    _picture(2000, 1500).save(path, "PNG")
    with pytest.raises(UnsupportedFile, match="above the limit"):
        intake.load(path, LIMITS.model_copy(update={"max_file_mb": 0.001}))
    with pytest.raises(UnsupportedFile, match="megapixels"):
        intake.load(path, LIMITS.model_copy(update={"max_megapixels": 1}))


def test_exif_rotation_is_applied(tmp_path):
    path = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[274] = 6  # "rotate 90 degrees clockwise to display"
    _picture(120, 80).save(path, "JPEG", exif=exif)
    image = intake.load(path, LIMITS)[0].image
    assert image.shape[:2] == (120, 80)  # now portrait
    # The 20 x 10 mark in the top-left corner is now 10 wide and 20 tall, in the top-right corner
    assert image[:20, -10:].mean() < 60
    assert image[:20, :10].mean() > 200


def test_original_is_not_changed(tmp_path):
    path = tmp_path / "sheet.png"
    _picture().save(path, "PNG")
    before = path.read_bytes()
    intake.load(path, LIMITS)
    assert path.read_bytes() == before


# ---------- quality ----------

PAGE = CFG.settings.page


def test_clean_page_has_no_warnings():
    assert quality.assess(blank_form(PAGE), QC).warnings == []


def test_dark_page_warns():
    dark = (blank_form(PAGE) * 0.4).astype(np.uint8)
    assert any("dark" in w for w in quality.assess(dark, QC).warnings)


def test_blurred_page_warns():
    blurred = cv2.GaussianBlur(blank_form(PAGE), (0, 0), 12)
    q = quality.assess(blurred, QC)
    assert q.blur < quality.assess(blank_form(PAGE), QC).blur
    assert any("blurred" in w for w in q.warnings)


def test_blank_and_small_images_warn():
    warnings = quality.assess(np.full((600, 400, 3), 255, np.uint8), QC).warnings
    assert any("almost white" in w for w in warnings)
    assert any("small" in w for w in warnings)


# ---------- the runner ----------


def test_unreadable_file_gives_one_failed_record(tmp_path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    (output,) = run(path, CFG, Engines(CFG))
    record = output.record
    assert record.status is RecordStatus.FAILED
    assert record.sheet_id == hashlib.sha256(path.read_bytes()).hexdigest()[:12]  # still traceable
    assert "damaged" in record.review_reasons[0]


def test_page_not_found_gives_failed_record_with_advice(tmp_path):
    path = tmp_path / "blank.png"
    Image.new("RGB", (1240, 1754), "white").save(path)
    (output,) = run(path, CFG, Engines(CFG))
    assert output.record.status is RecordStatus.FAILED
    assert "Retake" in output.record.review_reasons[0]
    assert any("almost white" in w for w in output.record.quality.warnings)
    # The reasons a person sees also say the page looks blank (Phase 8 bad-input batch)
    assert any("almost white" in r for r in output.record.review_reasons)


def test_readable_page_is_flat_and_flagged_until_fields_exist(tmp_path):
    # The drawn form has one block of bubbles with 12 rows: not an ID grid, so no roll number.
    path = Path(tmp_path / "form.png")
    cv2.imwrite(str(path), blank_form(PAGE))
    (output,) = run(path, CFG, _FakeEngines())
    record = output.record
    assert record.rectification.method == "markers"
    assert output.images["flat"].shape == (PAGE.height, PAGE.width, 3)
    assert record.status is RecordStatus.REVIEW_REQUIRED
    assert record.fields["roll_number"].status.value == "unreadable"
    # The drawn form has no real labels, so every required text field is unreadable (not absent),
    # and class and semester (one of the two is expected) are unreadable too
    assert {r.status.value for r in record.fields.values()} == {"unreadable"}
    assert all(r.value is None for r in record.fields.values())
    assert record.fields["roll_number"].value is None
    assert any("could not be found" in reason for reason in record.review_reasons)


class _FakeEngines:
    def page_words(self, image):
        from bubblesheet.ocr.base import Word

        return [Word(t, 0.9, (0, 0, 10, 10)) for t in ("Student", "Name", "Registration")]

    def block_words(self, image):
        return []
