"""Every OCR engine reads one dev crop. Slow: loads all three models.

EasyOCR and Tesseract must match the printed label exactly (ignoring case and spaces),
which also proves the crop is cut from the right place. TrOCR is a handwriting model,
so on a printed crop it only has to return text; its accuracy is measured in Phase 5.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import smoke_ocr  # noqa: E402

SHEET, FIELD = "sheet_A_01", "student_name"


@pytest.mark.slow
@pytest.mark.parametrize("engine", sorted(smoke_ocr.ENGINES))
def test_engine_reads_dev_crop(engine: str) -> None:
    cfg = smoke_ocr.load_config()
    crop = smoke_ocr.dev_crop(SHEET, FIELD, cfg)
    text, conf = smoke_ocr.ENGINES[engine](crop, cfg)
    assert text.strip()
    assert 0.0 <= conf <= 1.0
    if engine in ("easyocr", "tesseract"):
        truth = smoke_ocr.load_label(SHEET)["ground_truth"][FIELD]
        assert smoke_ocr.same_text(text, truth)
