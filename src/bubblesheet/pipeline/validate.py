"""Stage 7, validate: check each reading against its format and decide what needs a person.

Order (docs/DESIGN.md): trim, normalise, allowed look-alike swaps, format check, cross-check,
confidence. Rules live in config/fields.yaml and config/default.yaml (`validate`, `review`), so
another institution can change them.

- Look-alike swaps (O for 0, I for 1, ...) only happen in a part of the value whose type the format
  fixes: a digits part such as the last five characters of `2024-GCU-74115`, or a letters part.
  Every swap is logged in `issues`, and the text as read stays in `raw`. Names are never changed.
- A failed format check gives `unreadable`, keeping the text in `raw`.
- A reading that passes but has low confidence gives `ambiguous`, with the text as an alternative.
- Every reason is a sentence a person can understand, without the value itself (rule 12).
"""

from __future__ import annotations

import re
from datetime import datetime

from bubblesheet.config import AppConfig, FieldSpec, Hint
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord

SEPARATORS = "-/"


def readable(name: str) -> str:
    return name.replace("_", " ")


def _date_parts(date_format: str) -> list[str]:
    """`%d/%m/%Y` -> ['\\d{2}', '\\d{2}', '\\d{4}'] (one regex part per separated piece)."""
    sizes = {"%d": r"\d{1,2}", "%m": r"\d{1,2}", "%Y": r"\d{4}", "%y": r"\d{2}"}
    return [sizes.get(piece, ".*") for piece in re.split(r"[-/.]", date_format)]


def pattern_parts(spec: FieldSpec) -> tuple[list[str], str] | None:
    """The format as parts between separators, and the separator. None if it has no clear parts."""
    if spec.date_format:
        sep = next((c for c in spec.date_format if c in SEPARATORS + "."), "/")
        return _date_parts(spec.date_format), sep
    if not spec.pattern:
        return None
    body = spec.pattern.removeprefix("^").removesuffix("$")
    for sep in SEPARATORS:
        parts = split_outside_brackets(body, sep)
        if len(parts) > 1:
            return parts, sep
    return [body], ""


def split_outside_brackets(pattern: str, sep: str) -> list[str]:
    """Split a regular expression at `sep`, but not inside a character class such as `[A-Z]`."""
    parts, current, depth = [], "", 0
    for ch in pattern:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return parts


def part_kind(part: str) -> str | None:
    """digits, letters, or None when the format does not fix the character type."""
    if part.startswith(r"\d"):
        return "digits"
    if part.startswith("[A-Z]") or part.startswith("[A-Z]{"):
        return "letters"
    return None


def swap_lookalikes(text: str, spec: FieldSpec, cfg: AppConfig) -> tuple[str, list[str]]:
    """Fix characters that look alike, only where the format fixes the type. Returns the text and a
    note per change (positions, not the value)."""
    if spec.hint is Hint.NAME:
        return text, []  # names are never changed (rule 6)
    parsed = pattern_parts(spec)
    if parsed is None:
        return text, []
    parts, sep = parsed
    pieces = text.split(sep) if sep else [text]
    if len(pieces) != len(parts):
        return text, []
    v = cfg.settings.lookalike
    notes, fixed = [], []
    for index, (piece, part) in enumerate(zip(pieces, parts, strict=True)):
        kind = part_kind(part)
        table = v.to_digit if kind == "digits" else v.to_letter if kind == "letters" else {}
        out = []
        for ch in piece:
            new = table.get(ch, ch)
            if kind == "letters":
                new = new.upper()
            if new != ch and not (kind == "letters" and new == ch.upper()):
                notes.append(
                    f"Read a look-alike character in part {index + 1}; changed it to fit the format."
                )
            out.append(new)
        fixed.append("".join(out))
    return sep.join(fixed), notes


def normalise(text: str, spec: FieldSpec) -> str:
    """Trim and collapse spaces. Codes, digits and dates lose inner spaces and stray end punctuation."""
    text = " ".join(text.split())
    if spec.hint in (Hint.CODE, Hint.DIGITS, Hint.DATE):
        text = text.replace(" ", "").strip(".,;:")
    elif spec.hint is Hint.TEXT:
        text = text.strip(".,;:")
    return text


def check_value(
    name: str, result: FieldResult, spec: FieldSpec, cfg: AppConfig
) -> tuple[FieldResult, list[str]]:
    """Validate one `ok` reading. Other statuses pass through unchanged. Returns the result and the
    review sentences it adds."""
    if result.status is not FieldStatus.OK or result.value is None:
        return result, []
    text = normalise(result.value, spec)
    text, notes = swap_lookalikes(text, spec, cfg)
    issues = [*result.issues, *notes]
    raw = result.raw if result.raw is not None else result.value

    value: str | None = text
    if spec.one_of:
        match = next((o for o in spec.one_of if o.casefold() == text.casefold()), None)
        value = match
    if value is not None and spec.pattern and not re.fullmatch(spec.pattern, value):
        value = None
    if value is not None and spec.date_format:
        try:
            value = datetime.strptime(value, spec.date_format).date().isoformat()
        except ValueError:
            value = None
    if value is None:
        reason = f"The {readable(name)} was read, but it does not look like a valid {readable(name)}."
        bad = result.model_copy(
            update={"status": FieldStatus.UNREADABLE, "value": None, "raw": raw, "issues": [*issues, reason]}
        )
        return FieldResult.model_validate(bad.model_dump()), [reason]

    floor = cfg.settings.review.min_confidence.get(name)
    if floor is not None and result.confidence < floor:
        reason = f"The {readable(name)} was read with low confidence; check it."
        unsure = FieldResult(
            status=FieldStatus.AMBIGUOUS,
            raw=raw,
            confidence=result.confidence,
            method=result.method,
            box=result.box,
            crop_path=result.crop_path,
            alternatives=sorted({value, *result.alternatives}),
            issues=[*issues, reason],
        )
        return unsure, [reason]
    return result.model_copy(update={"value": value, "raw": raw, "issues": issues}), []


def check_record(record: SheetRecord, cfg: AppConfig) -> SheetRecord:
    """Validate every field and set the record's status and reasons from everything known."""
    if record.status is RecordStatus.FAILED:
        return record
    fields = dict(record.fields)
    reasons = [r for r in record.review_reasons]
    for name, result in record.fields.items():
        spec = cfg.fields.fields.get(name)
        if spec is None:
            continue
        fields[name], added = check_value(name, result, spec, cfg)
        reasons += added
    # Expected fields that are not usable need a person, even when no sentence was added yet
    for name, spec in cfg.fields.fields.items():
        result = fields.get(name)
        if spec.cross_check_of is not None or result is None:
            continue
        if result.status in (FieldStatus.EMPTY, FieldStatus.UNREADABLE, FieldStatus.AMBIGUOUS):
            sentence = f"The {readable(name)} needs checking."
            if not any(readable(name) in r for r in reasons):
                reasons.append(sentence)
    for group in cfg.fields.exactly_one_of:
        found = [n for n in group if n in fields and fields[n].status is FieldStatus.OK]
        if len(found) > 1:
            reasons.append(
                f"Both {' and '.join(readable(n) for n in group)} were filled; only one is expected."
            )
    if cfg.settings.review.quality_warnings_need_review:
        reasons += [w for w in record.quality.warnings if w not in reasons]
    reasons = list(dict.fromkeys(reasons))  # keep order, drop repeats
    status = RecordStatus.REVIEW_REQUIRED if reasons else RecordStatus.REVIEW_NOT_REQUIRED
    data = record.model_dump()
    data.update(fields={n: f.model_dump() for n, f in fields.items()}, review_reasons=reasons, status=status)
    return SheetRecord.model_validate(data)
