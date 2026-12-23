"""Phase 5: compare EasyOCR, Tesseract and TrOCR on the same crops.

Crops are cut from the labelled value boxes on each dev page after it is made flat and upright, so
field-location errors do not affect the comparison (docs/EVALUATION.md). Every crop goes through the
same preparation (ruled lines erased, trimmed, enlarged). CER here is on the raw engine text: names and
free text ignore case and extra spaces, codes, digits and dates are compared exactly.

Writes outputs/phase5/engine_readings.csv and outputs/phase5/engine_comparison.md.
Run: uv run python scripts/compare_engines.py
"""

from __future__ import annotations

import csv
import json
import time
from collections import defaultdict

from bubblesheet.config import REPO_ROOT, Hint, load_config
from bubblesheet.evaluation import metrics as m
from bubblesheet.ocr.easyocr_engine import EasyOcrEngine
from bubblesheet.ocr.tesseract_engine import TesseractEngine
from bubblesheet.ocr.trocr_engine import TrOcrEngine
from bubblesheet.pipeline import enhance, recognise
from bubblesheet.pipeline.run import Engines, run

DEV = REPO_ROOT / "data" / "dev"
OUT = REPO_ROOT / "outputs" / "phase5"
MODES = {"print": "printed", "hand": "handwritten"}


def main() -> None:
    cfg = load_config()
    s = cfg.settings
    OUT.mkdir(parents=True, exist_ok=True)
    pipeline_engines = Engines(cfg)
    engines = [EasyOcrEngine(s.ocr), TesseractEngine(s.ocr), TrOcrEngine(s.ocr)]
    rows = []
    for label_path in sorted((DEV / "labels").glob("*.json")):
        label = json.loads(label_path.read_text(encoding="utf-8"))
        output = run(DEV / label["file"], cfg, pipeline_engines)[0]
        if "flat" not in output.images:
            print(f"{label['sheet_id']}: page not found, skipped")
            continue
        norm = enhance.for_omr(output.images["flat"], s.omr)
        truth_all = {**label["ground_truth"]}
        for name, info in label["field_boxes_clean"].items():
            spec = cfg.fields.fields.get(name)
            truth = truth_all.get(name)
            if spec is None or spec.source != "ocr" or name in label["empty_fields"]:
                continue
            if truth is None and name == "roll_number_written":
                truth = label["ground_truth"]["roll_number"]
            if truth is None:
                continue
            prepared = recognise.prepare(norm, tuple(info["box"]), s.recognise)
            mode = MODES.get(label["field_modes"].get(name) or label["field_modes"].get("roll_number"), "?")
            for engine in engines:
                start = time.perf_counter()
                text, conf = (
                    ("", 0.0) if prepared.image is None else engine.recognise(prepared.image, spec.hint)
                )
                rows.append(
                    {
                        "sheet": label["sheet_id"],
                        "field": name,
                        "hint": spec.hint.value,
                        "writing": mode,
                        "engine": engine.name,
                        "truth": truth,
                        "read": recognise.tidy(text),
                        "confidence": round(conf, 3),
                        "ms": round((time.perf_counter() - start) * 1000),
                    }
                )
        print(f"{label['sheet_id']} done", flush=True)

    with (OUT / "engine_readings.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    words = {Hint.NAME.value, Hint.TEXT.value}
    pairs: dict[tuple[str, str, str], list] = defaultdict(list)
    exact: dict[tuple[str, str, str], list] = defaultdict(list)
    times: dict[str, list] = defaultdict(list)
    for r in rows:
        truth, read = r["truth"], r["read"]
        if r["hint"] in words:
            truth, read = m.collapse(truth), m.collapse(read)
        key = (r["hint"], r["writing"], r["engine"])
        pairs[key].append((truth, read))
        exact[key].append(truth == read)
        times[r["engine"]].append(r["ms"])

    names = [e.name for e in engines]
    lines = [
        "# Engine comparison on dev (raw engine text, same crops for every engine)",
        "",
        "CER = total edit distance / total true characters. Exact = whole value right. Lower CER is better.",
        "",
        "| Field type | Writing | Crops | " + " | ".join(f"{n} CER (exact)" for n in names) + " |",
        "|---|---|---|" + "---|" * len(names),
    ]
    for hint in ("name", "digits", "code", "date", "text"):
        for writing in ("printed", "handwritten"):
            if (hint, writing, names[0]) not in pairs:
                continue
            cells = []
            for n in names:
                c = m.cer(pairs[(hint, writing, n)])
                ok = m.count(exact[(hint, writing, n)])
                cells.append(f"{100 * c.rate:.1f}% ({ok.count}/{ok.total})")
            lines.append(
                f"| {hint} | {writing} | {len(pairs[(hint, writing, names[0])])} | "
                + " | ".join(cells)
                + " |"
            )
    lines += [
        "",
        "Mean time per crop (CPU, models already loaded): "
        + ", ".join(f"{n} {sum(times[n]) / len(times[n]):.0f} ms" for n in names),
        "",
    ]
    (OUT / "engine_comparison.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
