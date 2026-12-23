"""Load `config/default.yaml` and `config/fields.yaml` into typed settings.

Unknown keys, wrong types and broken regular expressions stop loading with a message that names the
file and the setting, for example `config/default.yaml: omr.filled_min: Input should be a valid number`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_DIR = REPO_ROOT / "config"


class ConfigError(Exception):
    """The configuration is missing or wrong. The message says which file and which setting."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- default.yaml ----------


class MarkerCfg(_Strict):
    margin: int = Field(ge=0)
    size: int = Field(gt=0)


class PageCfg(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    marker: MarkerCfg

    def marker_inner_corners(self) -> list[tuple[float, float]]:
        """Where each marker's inner corner sits on the flat page: top-left, top-right,
        bottom-right, bottom-left."""
        near = self.marker.margin + self.marker.size
        return [
            (near, near),
            (self.width - near, near),
            (self.width - near, self.height - near),
            (near, self.height - near),
        ]


class IntakeCfg(_Strict):
    max_file_mb: float = Field(gt=0)
    max_megapixels: float = Field(gt=0)
    pdf_dpi: float = Field(gt=0)


class QualityCfg(_Strict):
    work_width: int = Field(gt=0)
    blur_min: float | None = None
    brightness_min: float | None = Field(default=None, ge=0, le=1)
    blank_mean_min: float = Field(ge=0, le=1)
    min_short_side: int = Field(gt=0)


class RectifyCfg(_Strict):
    marker_area_min: float = Field(gt=0, lt=1)
    marker_area_max: float = Field(gt=0, lt=1)
    marker_fill_min: float = Field(gt=0, le=1)
    marker_fill_min_clipped: float = Field(gt=0, le=1)
    marker_size_spread: float = Field(gt=0)
    marker_aspect_max: float = Field(ge=1)
    background_kernel: float = Field(gt=0, lt=1)
    dark_ratio: float = Field(gt=0, lt=1)
    marker_min_side: float = Field(gt=0, lt=1)
    corner_window: float = Field(gt=0, lt=1)
    corner_max_shift: float = Field(gt=0, lt=1)
    max_candidates: int = Field(ge=4, le=20)
    side_ratio_tolerance: float = Field(gt=0, lt=1)
    min_page_area: float = Field(gt=0, lt=1)
    outline_fill_min: float = Field(gt=0, le=1)
    outline_contrast_min: float = Field(ge=0)
    outline_band: float = Field(gt=0, lt=1)
    outline_close: float = Field(gt=0, lt=1)
    outline_max_area: float = Field(gt=0, le=1)
    outline_simplify: float = Field(gt=0, lt=1)
    outline_confidence: float = Field(gt=0, le=1)
    deskew_canny: tuple[float, float]
    deskew_min_line: float = Field(gt=0, le=1)
    deskew_votes: float = Field(gt=0, le=1)
    deskew_max_gap: float = Field(gt=0, lt=1)
    deskew_min_lines: int = Field(ge=1)
    deskew_confidence: float = Field(gt=0, le=1)
    deskew_max_deg: float = Field(gt=0, le=45)


class OrientationCfg(_Strict):
    work_width: int = Field(gt=0)
    word_min_len: int = Field(ge=1)
    word_similarity: float = Field(gt=0, le=100)
    min_words: int = Field(ge=0)
    margin: int = Field(ge=0)


class OcrCfg(_Strict):
    device: Literal["cpu", "auto"] = "cpu"
    tesseract_cmd: str | None = None
    trocr_model: str
    easyocr_languages: list[str] = Field(min_length=1)
    easyocr_model_dir: str | None = None
    max_new_tokens: int = Field(gt=0)
    charset: dict[str, str | None]


class OmrCfg(_Strict):
    filled_min: float = Field(ge=0, le=1)
    second_mark_max: float = Field(ge=0, le=1)
    expected_rows: int = Field(gt=1)
    paper_kernel: float = Field(gt=0, lt=1)
    dark_levels: list[float] = Field(min_length=1)
    radius_min: float = Field(gt=0, lt=1)
    radius_max: float = Field(gt=0, lt=1)
    circle_aspect_max: float = Field(ge=1)
    circle_fill_min: float = Field(gt=0, le=1)
    link_factor: float = Field(gt=0)
    spacing_tolerance: float = Field(gt=0, lt=0.5)
    pitch_ratio_tolerance: float = Field(gt=0, lt=1)
    baseline_max: float = Field(gt=0, lt=1)
    box_pad: float = Field(ge=0)
    min_found_share: float = Field(gt=0, le=1)
    inner_radius: float = Field(gt=0, le=1)
    label_word_min_len: int = Field(ge=1)
    label_similarity: float = Field(gt=0, le=100)
    label_max_distance: float = Field(gt=0, le=1)


class Hint(StrEnum):
    NAME = "name"
    DIGITS = "digits"
    CODE = "code"
    DATE = "date"
    TEXT = "text"


class LocateCfg(_Strict):
    ink_level: float = Field(gt=0, lt=1)
    h_line_min: float = Field(gt=0, lt=1)
    v_line_min: float = Field(gt=0, lt=1)
    box_min_w: float = Field(gt=0, lt=1)
    box_min_h: float = Field(gt=0, lt=1)
    box_max_h: float = Field(gt=0, lt=1)
    box_fill_min: float = Field(gt=0, le=1)
    edge_slack: float = Field(gt=0, lt=1)
    underline_max_w: float = Field(gt=0, le=1)
    word_join: float = Field(gt=0, lt=1)
    text_min_h: float = Field(gt=0, lt=1)
    text_max_h: float = Field(gt=0, lt=1)
    bubble_block_min: int = Field(ge=2)
    mask_scale: float = Field(ge=1)
    mask_pad: float = Field(ge=0, lt=1)
    bubble_area_margin: float = Field(ge=0)
    bubble_area_left: float = Field(ge=0)
    same_line_overlap: float = Field(gt=0, le=1)
    region_overlap: float = Field(gt=0, le=1)
    region_iou_max: float = Field(gt=0, lt=1)
    line_scale: float = Field(gt=0)
    line_pad: int = Field(ge=0)
    line_gap: int = Field(ge=1)
    row_gap: float = Field(gt=0)
    label_similarity: float = Field(gt=0, le=100)
    weak_similarity: float = Field(gt=0, le=100)
    inset: float = Field(ge=0, lt=1)
    cell_label_share: float = Field(gt=0, le=1)
    right_reach: float = Field(gt=0, le=1)
    underline_below: float = Field(ge=0)
    underline_value_h: float = Field(gt=0, lt=1)
    margin: float = Field(ge=0, lt=0.5)


class RecogniseCfg(_Strict):
    ink_empty_max: float | None = None
    ink_level: float = Field(gt=0, lt=1)
    rule_min_w: float = Field(gt=0, le=1)
    rule_min_h: float = Field(gt=0, le=1)
    rule_edge: float = Field(ge=0)
    rule_span: float = Field(gt=0, le=1)
    rule_grow: int = Field(ge=1)
    keep_grow: int = Field(ge=1)
    agree_bonus: float = Field(ge=0, le=1)
    speck_max: int = Field(ge=0)
    text_height: int = Field(gt=0)
    margin: float = Field(ge=0)
    engine_for: dict[Hint, Literal["easyocr", "tesseract", "trocr"]]
    # A second engine per kind of field: agreement raises confidence, disagreement keeps both readings
    second_for: dict[Hint, Literal["easyocr", "tesseract", "trocr"]] = Field(default_factory=dict)
    writein_from: float = Field(gt=0)  # write-in roll boxes: from this many row spacings above row 0...
    writein_to: float = Field(ge=0)  # ...to this many
    writein_rule_min_h: float = Field(gt=0, le=1)  # box separators: vertical runs this share of the band
    writein_rule_min_w: float = Field(gt=0, le=1)  # box edges: horizontal runs this share of the band
    writein_min_conf: float = Field(ge=0, le=1)  # a written roll reading counts as confident from here


class LookalikeCfg(_Strict):
    to_digit: dict[str, str]
    to_letter: dict[str, str]


class ReviewCfg(_Strict):
    min_confidence: dict[str, float] = Field(default_factory=dict)
    quality_warnings_need_review: bool = True


class BatchCfg(_Strict):
    workers: int = Field(ge=1)
    sheet_timeout_s: float = Field(gt=0)


class StorageCfg(_Strict):
    root: str
    database: str = "bubblesheet.db"
    crop_margin: float = Field(default=0.15, ge=0)
    retention_days: int | None = Field(default=None, ge=1)


class EvaluationCfg(_Strict):
    iou_min: float = Field(gt=0, le=1)
    cover_min: float = Field(gt=0, le=1)
    output_dir: str
    review_exempt_capture: str  # capture type reported apart in review agreement (labels flag all of it)
    printed_mode: str  # field_modes word for printed text in the labels
    handwritten_mode: str  # field_modes word for handwritten text in the labels
    corner_error_max_px: float = Field(gt=0)


class Settings(_Strict):
    page: PageCfg
    intake: IntakeCfg
    quality: QualityCfg
    rectify: RectifyCfg
    orientation: OrientationCfg
    locate: LocateCfg
    ocr: OcrCfg
    omr: OmrCfg
    recognise: RecogniseCfg
    lookalike: LookalikeCfg
    review: ReviewCfg
    batch: BatchCfg
    storage: StorageCfg
    evaluation: EvaluationCfg


# ---------- fields.yaml ----------


class FieldSpec(_Strict):
    labels: list[str] = Field(min_length=1)
    hint: Hint
    source: Literal["ocr", "omr"] = "ocr"
    pattern: str | None = None
    one_of: list[str] | None = None
    date_format: str | None = None
    required: bool
    cross_check_of: str | None = None

    @field_validator("pattern")
    @classmethod
    def _pattern_compiles(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"not a valid regular expression ({exc})") from exc
        return value

    @field_validator("date_format")
    @classmethod
    def _date_format_works(cls, value: str | None) -> str | None:
        if value is not None:
            sample = datetime(2024, 1, 31).strftime(value)
            try:
                datetime.strptime(sample, value)
            except ValueError as exc:
                raise ValueError(f"not a usable date format ({exc})") from exc
        return value


class FieldsCfg(_Strict):
    fields: dict[str, FieldSpec] = Field(min_length=1)
    exactly_one_of: list[list[str]] = Field(default_factory=list)
    ignore_labels: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _names_exist(self) -> FieldsCfg:
        known = set(self.fields)
        for group in self.exactly_one_of:
            unknown = [name for name in group if name not in known]
            if unknown:
                raise ValueError(f"exactly_one_of names unknown fields: {', '.join(unknown)}")
        for name, spec in self.fields.items():
            if spec.cross_check_of is not None and spec.cross_check_of not in known:
                raise ValueError(f"{name}.cross_check_of names an unknown field: {spec.cross_check_of}")
        return self

    @property
    def output_fields(self) -> list[str]:
        """Fields that appear in a record. Cross-check readings are not record fields."""
        return [name for name, spec in self.fields.items() if spec.cross_check_of is None]


# ---------- loading ----------


class AppConfig(BaseModel):
    settings: Settings
    fields: FieldsCfg
    config_dir: Path

    @property
    def config_hash(self) -> str:
        """Short hash of both files' settings, stored with every run so results can be traced."""
        payload = json.dumps(
            {
                "settings": self.settings.model_dump(mode="json"),
                "fields": self.fields.model_dump(mode="json"),
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:12]


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"{path}: file not found. Restore it from git, or pass the right config folder.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: not valid YAML. {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping of settings at the top level.")
    return data


def _explain(path: Path, exc: ValidationError) -> ConfigError:
    lines = []
    for err in exc.errors():
        where = ".".join(str(part) for part in err["loc"]) or "(top level)"
        message = err["msg"]
        if err["type"] == "extra_forbidden":
            message = "unknown setting (check the spelling)"
        lines.append(f"{path}: {where}: {message}")
    return ConfigError("\n".join(lines))


def load_config(config_dir: str | Path | None = None) -> AppConfig:
    """Read both config files. `BUBBLESHEET_CONFIG_DIR` overrides the default folder."""
    folder = Path(config_dir or os.environ.get("BUBBLESHEET_CONFIG_DIR") or DEFAULT_CONFIG_DIR)
    default_path = folder / "default.yaml"
    fields_path = folder / "fields.yaml"
    try:
        settings = Settings.model_validate(_read_yaml(default_path))
    except ValidationError as exc:
        raise _explain(default_path, exc) from None
    try:
        fields = FieldsCfg.model_validate(_read_yaml(fields_path))
    except ValidationError as exc:
        raise _explain(fields_path, exc) from None
    return AppConfig(settings=settings, fields=fields, config_dir=folder)
