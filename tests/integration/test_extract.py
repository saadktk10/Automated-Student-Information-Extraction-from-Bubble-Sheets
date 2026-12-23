"""`extract` end to end on dev sheets (Tesseract runs for orientation, so this is slow)."""

import json

import pytest
from typer.testing import CliRunner

from bubblesheet.cli import app
from bubblesheet.config import REPO_ROOT

DEV = REPO_ROOT / "data" / "dev" / "images"


@pytest.mark.slow
def test_extract_prints_and_saves_the_roll_number_with_its_zero(tmp_path):
    out = tmp_path / "record.json"
    picture = tmp_path / "annotated.png"
    result = CliRunner().invoke(
        app, ["extract", str(DEV / "sheet_A_01.jpg"), "--json", str(out), "--annotate", str(picture)]
    )
    assert result.exit_code == 0, result.output
    assert "roll_number: 06613186" in result.output
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["fields"]["roll_number"]["value"] == "06613186"
    assert picture.is_file()


@pytest.mark.slow
def test_extract_refuses_a_double_marked_roll_number():
    result = CliRunner().invoke(app, ["extract", str(DEV / "sheet_C_05.jpg")])
    assert result.exit_code == 0, result.output
    assert "roll_number: none (ambiguous)" in result.output
    assert "two filled bubbles" in result.output


@pytest.mark.slow
def test_extract_reports_an_unreadable_file(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"\xff\xd8\xff garbage")
    result = CliRunner().invoke(app, ["extract", str(bad)])
    assert result.exit_code == 2
    assert "failed" in result.output and "damaged" in result.output
