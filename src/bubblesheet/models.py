"""Core data types: the contract every stage, the service and the evaluator share.

The JSON shape follows `MASTER_PROMPT.md` section 5. Two rules are enforced here, so they cannot be
broken by accident anywhere else:
- a field has a `value` if, and only if, its status is `ok` ("never guess");
- a record that needs review, or failed, says why in `review_reasons`, and one that does not, has none.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0"


class FieldStatus(StrEnum):
    OK = "ok"  # read, and passed its checks
    EMPTY = "empty"  # the label is there but nothing is written
    ABSENT = "absent"  # this layout does not have the field
    UNREADABLE = "unreadable"  # there is writing but it cannot be read reliably
    AMBIGUOUS = "ambiguous"  # conflicting evidence, such as two bubbles in one column


class RecordStatus(StrEnum):
    REVIEW_NOT_REQUIRED = "review_not_required"
    REVIEW_REQUIRED = "review_required"
    REVIEWED = "reviewed"
    FAILED = "failed"


Box = tuple[int, int, int, int]  # x0, y0, x1, y1 on the flat 1240 x 1754 page


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldResult(_Strict):
    value: str | None = None
    raw: str | None = None
    status: FieldStatus
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    method: str | None = None
    box: Box | None = None
    crop_path: str | None = None
    alternatives: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    corrected_by_human: bool = False

    @model_validator(mode="after")
    def _value_only_when_ok(self) -> FieldResult:
        if self.status is FieldStatus.OK:
            if self.value is None or self.value == "":
                raise ValueError("a field with status 'ok' must have a non-empty value")
        elif self.value is not None:
            raise ValueError(
                f"only status 'ok' may carry a value; status is '{self.status}'. "
                "Put the reading in 'raw' or 'alternatives' instead"
            )
        return self


class Source(_Strict):
    filename: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    width: int = Field(ge=0)
    height: int = Field(ge=0)
    page_number: int = Field(default=1, ge=1)


class Quality(_Strict):
    blur: float = 0.0
    brightness: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class Rectification(_Strict):
    method: str | None = None  # markers, outline, deskew, or None when it failed
    rotation_deg: int = 0
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    # 3 x 3 matrix from the flat page to the original image, so boxes can be drawn on the original
    flat_to_image: list[list[float]] | None = None

    @model_validator(mode="after")
    def _matrix_is_3x3(self) -> Rectification:
        m = self.flat_to_image
        if m is not None and (len(m) != 3 or any(len(row) != 3 for row in m)):
            raise ValueError("flat_to_image must be a 3 x 3 matrix")
        return self


def _now() -> datetime:
    return datetime.now(UTC)


class SheetRecord(_Strict):
    schema_version: str = SCHEMA_VERSION
    sheet_id: str = Field(pattern=r"^[0-9a-f]{12}$")
    source: Source
    processed_at: datetime = Field(default_factory=_now)
    pipeline_version: str
    status: RecordStatus
    review_reasons: list[str] = Field(default_factory=list)
    quality: Quality = Field(default_factory=Quality)
    rectification: Rectification = Field(default_factory=Rectification)
    fields: dict[str, FieldResult] = Field(default_factory=dict)
    other_fields: dict[str, str] = Field(default_factory=dict)
    timings_ms: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _reasons_match_status(self) -> SheetRecord:
        needs_reason = {RecordStatus.REVIEW_REQUIRED, RecordStatus.FAILED}
        if self.status in needs_reason and not self.review_reasons:
            raise ValueError(f"a record with status '{self.status}' must say why in review_reasons")
        if self.status is RecordStatus.REVIEW_NOT_REQUIRED and self.review_reasons:
            raise ValueError("a record with review reasons cannot be 'review_not_required'")
        return self

    @property
    def needs_review(self) -> bool:
        """True when a person has to look at this sheet (flagged or failed)."""
        return self.status in (RecordStatus.REVIEW_REQUIRED, RecordStatus.FAILED)
