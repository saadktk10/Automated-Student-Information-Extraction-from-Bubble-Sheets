"""Unpack bubble_sheet_dataset.zip into data/dev/ and data/test_locked/.

The split comes from dataset/splits.csv inside the zip. ground_truth.csv and
splits.csv are split too, so no test answer sits in a dev file. The script
prints counts only, never field values.

Usage: python scripts/unpack_dataset.py [--zip bubble_sheet_dataset.zip] [--out data]
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import zipfile
from pathlib import Path, PurePosixPath

SPLIT_DIRS = {"dev": "dev", "test": "test_locked"}
SUBFOLDERS = ("images", "clean", "labels")
TABLES = ("ground_truth.csv", "splits.csv")


def read_split_map(zf: zipfile.ZipFile) -> dict[str, str]:
    with zf.open("dataset/splits.csv") as f:
        rows = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline="")))
    split_map = {r["sheet_id"]: r["split"] for r in rows}
    unknown = set(split_map.values()) - set(SPLIT_DIRS)
    if unknown:
        raise SystemExit(f"Unknown split names in splits.csv: {sorted(unknown)}")
    return split_map


def split_table(zf: zipfile.ZipFile, name: str, split_map: dict[str, str], out: Path) -> dict[str, int]:
    """Write one copy of a CSV per split, keeping only that split's rows. Values stay strings."""
    with zf.open(f"dataset/{name}") as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8", newline=""))
        header = next(reader)
        rows = list(reader)
    sid_col = header.index("sheet_id")
    counts = {}
    for split, folder in SPLIT_DIRS.items():
        keep = [r for r in rows if split_map.get(r[sid_col]) == split]
        target = out / folder / name
        with target.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(keep)
        counts[split] = len(keep)
    missing = [r[sid_col] for r in rows if r[sid_col] not in split_map]
    if missing:
        raise SystemExit(f"{name}: {len(missing)} rows have no split")
    return counts


def unpack(zip_path: Path, out: Path) -> dict[str, dict[str, int]]:
    if not zip_path.exists():
        raise SystemExit(f"{zip_path} not found. Put the dataset zip in the repository root.")
    summary: dict[str, dict[str, int]] = {s: {k: 0 for k in SUBFOLDERS} for s in SPLIT_DIRS}
    with zipfile.ZipFile(zip_path) as zf:
        split_map = read_split_map(zf)
        for folder in SPLIT_DIRS.values():
            for sub in SUBFOLDERS:
                (out / folder / sub).mkdir(parents=True, exist_ok=True)
        for info in zf.infolist():
            p = PurePosixPath(info.filename)
            if info.is_dir() or len(p.parts) != 3 or p.parts[0] != "dataset" or p.parts[1] not in SUBFOLDERS:
                continue
            sheet_id = p.stem
            split = split_map.get(sheet_id)
            if split is None:
                raise SystemExit(f"File {p.name} has no entry in splits.csv")
            target = out / SPLIT_DIRS[split] / p.parts[1] / p.name  # name from zip, no directories
            target.write_bytes(zf.read(info))
            summary[split][p.parts[1]] += 1
        for name in TABLES:
            for split, n in split_table(zf, name, split_map, out).items():
                summary[split][name] = n
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--zip", type=Path, default=Path("bubble_sheet_dataset.zip"))
    ap.add_argument("--out", type=Path, default=Path("data"))
    a = ap.parse_args(argv)
    summary = unpack(a.zip, a.out)
    for split, counts in summary.items():
        print(f"{SPLIT_DIRS[split]:<12} " + "  ".join(f"{k}={v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
