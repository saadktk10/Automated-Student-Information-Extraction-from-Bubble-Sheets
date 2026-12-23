"""Phase 0 smoke test: each OCR engine reads one dev crop.

The crop is cut from the captured dev image using the label's own homography, so this
checks the engines, not field location. Not an accuracy measurement.

Usage: uv run python scripts/smoke_ocr.py [--sheet sheet_A_01] [--field student_name]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "data" / "dev"


def load_config() -> dict:
    with (ROOT / "config" / "default.yaml").open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_label(sheet: str) -> dict:
    return json.loads((DEV / "labels" / f"{sheet}.json").read_text(encoding="utf-8"))


def same_text(a: str, b: str) -> bool:
    """Match after trimming, collapsing spaces and ignoring case (EVALUATION.md)."""
    return " ".join(a.split()).lower() == " ".join(b.split()).lower()


def dev_crop(sheet: str, field: str, cfg: dict) -> np.ndarray:
    """Warp the captured image back to the clean page and cut the labelled value box."""
    label = load_label(sheet)
    image = cv2.imread(str(DEV / "images" / f"{sheet}.jpg"), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SystemExit(f"Could not read the image for {sheet}")
    clean_to_image = np.array(label["clean_to_image_homography"], dtype=np.float64)
    size = (cfg["page"]["width"], cfg["page"]["height"])
    flat = cv2.warpPerspective(
        image, np.linalg.inv(clean_to_image), size, flags=cv2.INTER_LINEAR, borderValue=255
    )
    x0, y0, x1, y1 = label["field_boxes_clean"][field]["box"]
    crop = flat[y0 + 4 : y1 - 4, x0 + 4 : x1 - 4]  # step inside the printed box border
    return cv2.copyMakeBorder(crop, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)


def run_easyocr(crop: np.ndarray, cfg: dict) -> tuple[str, float]:
    import easyocr

    reader = easyocr.Reader(cfg["ocr"]["easyocr_languages"], gpu=False, verbose=False)
    results = reader.readtext(crop, detail=1, paragraph=False)
    text = " ".join(r[1] for r in results)
    conf = float(np.mean([r[2] for r in results])) if results else 0.0
    return text, conf


def run_tesseract(crop: np.ndarray, cfg: dict) -> tuple[str, float]:
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = os.environ.get("TESSERACT_CMD", cfg["ocr"]["tesseract_cmd"])
    data = pytesseract.image_to_data(crop, config="--psm 7", output_type=pytesseract.Output.DICT)
    words = [(w, float(c)) for w, c in zip(data["text"], data["conf"], strict=True) if w.strip()]
    text = " ".join(w for w, _ in words)
    conf = float(np.mean([c for _, c in words])) / 100 if words else 0.0
    return text, conf


def run_trocr(crop: np.ndarray, cfg: dict) -> tuple[str, float]:
    import torch
    from PIL import Image
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    name = cfg["ocr"]["trocr_model"]
    if (ROOT / name).is_dir():  # a local folder, relative to the repository root
        name = str(ROOT / name)
    processor = TrOCRProcessor.from_pretrained(name)
    model = VisionEncoderDecoderModel.from_pretrained(name).eval()
    pixels = processor(images=Image.fromarray(crop).convert("RGB"), return_tensors="pt").pixel_values
    with torch.no_grad():
        out = model.generate(pixels, max_new_tokens=32, output_scores=True, return_dict_in_generate=True)
    text = processor.batch_decode(out.sequences, skip_special_tokens=True)[0]
    # Mean token probability: a rough score, not comparable with the other engines.
    probs = [torch.softmax(s, dim=-1).max().item() for s in out.scores]
    return text, float(np.mean(probs)) if probs else 0.0


ENGINES = {"easyocr": run_easyocr, "tesseract": run_tesseract, "trocr": run_trocr}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", default="sheet_A_01")
    ap.add_argument("--field", default="student_name")
    ap.add_argument("--save", type=Path, default=ROOT / "outputs" / "smoke")
    ap.add_argument("--engines", nargs="+", choices=sorted(ENGINES), default=list(ENGINES))
    ap.add_argument(
        "--show-text",
        action="store_true",
        help="also print the text read (synthetic data only; never with real sheets)",
    )
    a = ap.parse_args(argv)
    cfg = load_config()
    truth = load_label(a.sheet)["ground_truth"].get(a.field) or ""
    crop = dev_crop(a.sheet, a.field, cfg)
    a.save.mkdir(parents=True, exist_ok=True)
    crop_path = a.save / f"{a.sheet}_{a.field}.png"
    cv2.imwrite(str(crop_path), crop)
    print(f"crop: {crop_path.resolve()}  size={crop.shape[1]}x{crop.shape[0]}")
    failed = 0
    for name in a.engines:
        fn = ENGINES[name]
        start = time.perf_counter()
        try:
            text, conf = fn(crop, cfg)
        except Exception as exc:  # report every engine, then fail at the end
            failed += 1
            print(f"{name:<10} FAILED  {type(exc).__name__}: {exc}")
            continue
        secs = time.perf_counter() - start
        status = "ok" if text.strip() else "EMPTY"
        failed += status != "ok"
        match = "yes" if same_text(text, truth) else "no"
        shown = f"  text={text!r}" if a.show_text else ""
        print(
            f"{name:<10} {status:<6} matches_label={match:<3} chars={len(text.strip()):<3} "
            f"conf={conf:.2f}  time={secs:.1f}s (incl. model load){shown}"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
