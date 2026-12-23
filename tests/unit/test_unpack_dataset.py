"""The unpack script keeps test rows out of dev files and keeps IDs as strings."""

from __future__ import annotations

import csv
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from unpack_dataset import unpack  # noqa: E402


def make_zip(path: Path) -> None:
    splits = "sheet_id,layout,split\nsheet_A_01,A,dev\nsheet_A_09,A,test\n"
    gt = (
        "sheet_id,file,roll_number\n"
        "sheet_A_01,images/sheet_A_01.jpg,06613186\n"
        "sheet_A_09,images/sheet_A_09.jpg,01234567\n"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("dataset/splits.csv", splits)
        zf.writestr("dataset/ground_truth.csv", gt)
        for sid in ("sheet_A_01", "sheet_A_09"):
            zf.writestr(f"dataset/images/{sid}.jpg", b"jpg")
            zf.writestr(f"dataset/clean/{sid}.png", b"png")
            zf.writestr(f"dataset/labels/{sid}.json", json.dumps({"sheet_id": sid}))
        zf.writestr("make_dataset.py", "# generator")


def test_split_keeps_test_out_of_dev(tmp_path: Path) -> None:
    make_zip(tmp_path / "d.zip")
    summary = unpack(tmp_path / "d.zip", tmp_path / "data")
    assert summary["dev"]["labels"] == 1 and summary["test"]["labels"] == 1
    dev = tmp_path / "data" / "dev"
    assert [p.name for p in (dev / "labels").iterdir()] == ["sheet_A_01.json"]
    with (dev / "ground_truth.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["sheet_id"] for r in rows] == ["sheet_A_01"]
    assert rows[0]["roll_number"] == "06613186"  # leading zero survives
    assert not (dev / "make_dataset.py").exists()
