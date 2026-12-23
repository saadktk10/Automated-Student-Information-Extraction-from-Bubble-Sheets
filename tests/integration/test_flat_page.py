"""End to end on dev sheets (Tesseract runs, so this is slow): one sheet per layout and per capture
type, plus the hard cases, must come out flat and upright."""

import json

import pytest

from bubblesheet.config import REPO_ROOT, load_config
from bubblesheet.evaluation.metrics import corner_error
from bubblesheet.models import RecordStatus
from bubblesheet.pipeline.run import Engines, run

CFG = load_config()
DEV = REPO_ROOT / "data" / "dev"
# A: scan_clean, B: photo, C: photo_dark; A_02 all markers clipped; A_06 upside down; B_06 two clipped
SHEETS = ["sheet_A_01", "sheet_B_03", "sheet_C_04", "sheet_A_02", "sheet_A_06", "sheet_B_06"]


@pytest.fixture(scope="module")
def engines():
    return Engines(CFG)


@pytest.mark.slow
@pytest.mark.parametrize("name", SHEETS)
def test_dev_sheet_is_flat_and_upright(name, engines):
    label = json.loads((DEV / "labels" / f"{name}.json").read_text(encoding="utf-8"))
    record = run(DEV / label["file"], CFG, engines)[0].record
    assert record.status is not RecordStatus.FAILED
    page = CFG.settings.page
    err = corner_error(
        record.rectification.flat_to_image, label["clean_to_image_homography"], page.width, page.height
    )
    assert err <= CFG.settings.evaluation.corner_error_max_px
    assert record.rectification.rotation_deg == (180 if name == "sheet_A_06" else 0)
