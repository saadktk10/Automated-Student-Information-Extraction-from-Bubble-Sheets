"""The data contract: only `ok` carries a value, and record status matches its review reasons."""

import json

import pytest
from pydantic import ValidationError

from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord, Source

SHA = "9f2c1ab04d11" + "0" * 52


def _record(**kwargs) -> SheetRecord:
    base = dict(
        sheet_id=SHA[:12],
        source=Source(filename="sheet.jpg", sha256=SHA, width=1240, height=1754),
        pipeline_version="0.1.0",
        status=RecordStatus.REVIEW_NOT_REQUIRED,
    )
    base.update(kwargs)
    return SheetRecord(**base)


def test_ok_needs_a_value():
    with pytest.raises(ValidationError, match="non-empty value"):
        FieldResult(status=FieldStatus.OK)
    with pytest.raises(ValidationError, match="non-empty value"):
        FieldResult(status=FieldStatus.OK, value="")


@pytest.mark.parametrize("status", [s for s in FieldStatus if s is not FieldStatus.OK])
def test_any_other_status_with_a_value_is_rejected(status):
    with pytest.raises(ValidationError, match="only status 'ok' may carry a value"):
        FieldResult(status=status, value="06613186")


@pytest.mark.parametrize("status", [s for s in FieldStatus if s is not FieldStatus.OK])
def test_other_statuses_keep_the_reading_in_raw(status):
    result = FieldResult(status=status, raw="0661?186", alternatives=["06613186"])
    assert result.value is None
    assert result.raw == "0661?186"


def test_leading_zero_survives_json_round_trip():
    record = _record(fields={"roll_number": FieldResult(status=FieldStatus.OK, value="06613186")})
    text = record.model_dump_json()
    assert '"value":"06613186"' in text
    assert json.loads(text)["fields"]["roll_number"]["value"] == "06613186"
    assert SheetRecord.model_validate_json(text).fields["roll_number"].value == "06613186"


def test_review_required_must_give_a_reason():
    with pytest.raises(ValidationError, match="must say why"):
        _record(status=RecordStatus.REVIEW_REQUIRED)
    with pytest.raises(ValidationError, match="must say why"):
        _record(status=RecordStatus.FAILED)
    assert _record(status=RecordStatus.REVIEW_REQUIRED, review_reasons=["The section box is empty."])


def test_review_not_required_has_no_reasons():
    with pytest.raises(ValidationError, match="cannot be 'review_not_required'"):
        _record(review_reasons=["The section box is empty."])


def test_unknown_keys_are_rejected():
    with pytest.raises(ValidationError):
        FieldResult(status=FieldStatus.EMPTY, vaule="typo")


def test_confidence_is_between_0_and_1():
    with pytest.raises(ValidationError):
        FieldResult(status=FieldStatus.EMPTY, confidence=1.5)


def test_sheet_id_is_12_hex_characters():
    with pytest.raises(ValidationError):
        _record(sheet_id="sheet_A_01")


def test_flat_to_image_must_be_3x3():
    from bubblesheet.models import Rectification

    with pytest.raises(ValidationError, match="3 x 3"):
        Rectification(flat_to_image=[[1, 0], [0, 1]])
