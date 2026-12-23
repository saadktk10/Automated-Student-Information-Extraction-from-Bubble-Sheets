"""Phase 4 layout test: is a new layout a config change only?

1. Copy the config and remove every label word that only layout C uses (MASTER_PROMPT section 3):
   Candidate, S/O, D/O, Class, Sec, Reg. No, Code, Date, Seat / Roll No. A field left with no label
   (class) is dropped, with its exactly_one_of group.
2. Run the pipeline on the 24 dev sheets with that config, then with the full config.
3. Report field detection and roll numbers per layout for both runs.

Code is the same in both runs; only `fields.yaml` differs. Writes outputs/phase4/layout_test.md.

Run: uv run python scripts/layout_test.py
"""

from __future__ import annotations

import shutil

import yaml

from bubblesheet.config import DEFAULT_CONFIG_DIR, REPO_ROOT, load_config
from bubblesheet.evaluation.evaluate import evaluate
from bubblesheet.pipeline.run import Engines, run

C_ONLY = {"Candidate", "S/O, D/O", "Class", "Sec", "Reg. No", "Code", "Date", "Seat / Roll No."}
OUT = REPO_ROOT / "outputs" / "phase4" / "layout_test"


def without_layout_c() -> str:
    folder = OUT / "config_without_C"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DEFAULT_CONFIG_DIR / "default.yaml", folder / "default.yaml")
    data = yaml.safe_load((DEFAULT_CONFIG_DIR / "fields.yaml").read_text(encoding="utf-8"))
    dropped = []
    for name in list(data["fields"]):
        labels = [label for label in data["fields"][name]["labels"] if label not in C_ONLY]
        if labels:
            data["fields"][name]["labels"] = labels
        else:
            dropped.append(name)
            del data["fields"][name]
    data["exactly_one_of"] = [g for g in data.get("exactly_one_of", []) if not set(g) & set(dropped)]
    (folder / "fields.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(folder)


def measure(config_dir: str | None, name: str) -> dict:
    cfg = load_config(config_dir)
    engines = Engines(cfg)

    def pipeline(path):
        return run(path, cfg, engines)[0].record

    _, summary = evaluate("dev", pipeline, name, cfg, out_root=OUT / name)
    rows = {}
    for layout, head in summary["breakdown"]["layout"].items():
        rows[layout] = {
            "detection": head["field_detection"],
            "roll": head["roll_single_mark"],
            "refusal": head["correct_refusal"],
        }
    return rows


def main() -> None:
    before = measure(without_layout_c(), "without_C")
    after = measure(None, "with_C")
    lines = [
        "# Layout test: layout C added through config only",
        "",
        "Same code in both runs. First run: `fields.yaml` without layout C's label words "
        "(the `class` field, which only C has, is dropped). Second run: the full `fields.yaml`.",
        "",
        "| Layout | Field detection without C words | with C words | Roll number without | with | "
        "Refusals without | with |",
        "|---|---|---|---|---|---|---|",
    ]
    for layout in sorted(after):
        b, a = before[layout], after[layout]
        lines.append(
            f"| {layout} | {b['detection']} | {a['detection']} | {b['roll']} | {a['roll']} | "
            f"{b['refusal']} | {a['refusal']} |"
        )
    text = "\n".join(lines) + "\n"
    (OUT / "layout_test.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
