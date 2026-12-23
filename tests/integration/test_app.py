"""The Streamlit app, driven by Streamlit's own test runner, on a temporary data folder."""

import shutil

import pytest
import yaml

from bubblesheet.config import DEFAULT_CONFIG_DIR, REPO_ROOT, load_config
from bubblesheet.models import FieldResult, FieldStatus, RecordStatus, SheetRecord, Source
from bubblesheet.storage.db import Database

APP = str(REPO_ROOT / "app" / "streamlit_app.py")
SHEET = "a1b2c3d4e5f6"


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    shutil.copyfile(DEFAULT_CONFIG_DIR / "fields.yaml", cfg_dir / "fields.yaml")
    data = yaml.safe_load((DEFAULT_CONFIG_DIR / "default.yaml").read_text(encoding="utf-8"))
    data["storage"]["root"] = str(tmp_path / "store")
    (cfg_dir / "default.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("BUBBLESHEET_CONFIG_DIR", str(cfg_dir))
    import streamlit as st

    st.cache_resource.clear()  # each test gets a service on its own data folder
    return tmp_path / "store" / load_config(cfg_dir).settings.storage.database


def seed(db_path):
    db = Database(db_path)
    db.save(
        SheetRecord(
            sheet_id=SHEET,
            source=Source(filename="sheet.png", sha256=SHEET * 5 + "0000", width=1, height=1),
            pipeline_version="t",
            status=RecordStatus.REVIEW_REQUIRED,
            review_reasons=["The section box is empty."],
            fields={
                "roll_number": FieldResult(status=FieldStatus.OK, value="06613186", raw="06613186"),
                "section": FieldResult(status=FieldStatus.EMPTY),
            },
        )
    )
    db.close()


@pytest.mark.slow
def test_empty_review_queue_says_so(app_env):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Review queue").run()
    assert any("Nothing to review" in s.value for s in at.success)


@pytest.mark.slow
def test_fix_a_flagged_sheet_and_see_the_audit_entry(app_env):
    from streamlit.testing.v1 import AppTest

    seed(app_env)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Review queue").run()
    assert any("The section box is empty." in m.value for m in at.markdown)
    at.text_input(key=f"{SHEET}-section-value").set_value("B")
    at.radio(key=f"{SHEET}-section-status").set_value("Value as typed")
    at.text_input(key="reviewer").set_value("Reviewer One").run()  # a browser reruns on typing
    save = next(b for b in at.button if b.label == "Save and go to next")
    assert not save.disabled  # enabled only once a name is given
    save.click().run()
    assert any("Nothing to review" in s.value for s in at.success)

    db = Database(app_env)
    record = db.get(SHEET)
    history = db.corrections(SHEET)
    db.close()
    assert record.status is RecordStatus.REVIEWED and record.fields["section"].value == "B"
    assert record.fields["roll_number"].value == "06613186"
    assert [h["corrected_by"] for h in history] == ["Reviewer One", "Reviewer One"]


def seed_ambiguous_roll(db_path):
    db = Database(db_path)
    db.save(
        SheetRecord(
            sheet_id=SHEET,
            source=Source(filename="sheet.png", sha256=SHEET * 5 + "0000", width=1, height=1),
            pipeline_version="t",
            status=RecordStatus.REVIEW_REQUIRED,
            review_reasons=["Roll number column 5 has no filled bubble."],
            fields={
                "roll_number": FieldResult(
                    status=FieldStatus.AMBIGUOUS, raw="0661?186", alternatives=["06613186"]
                ),
                "section": FieldResult(status=FieldStatus.AMBIGUOUS, raw="B?"),
            },
        )
    )
    db.close()


@pytest.mark.slow
def test_choosing_a_suggestion_saves_it_and_untouched_fields_stay_as_they_were(app_env):
    # Found in the Phase 6 review: an unclear field opened on "Unreadable", so the chosen value was dropped
    from streamlit.testing.v1 import AppTest

    seed_ambiguous_roll(app_env)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Review queue").run()
    next(b for b in at.button if b.label == "Use 06613186").click().run()
    at.text_input(key="reviewer").set_value("Reviewer One").run()
    next(b for b in at.button if b.label == "Save and go to next").click().run()
    db = Database(app_env)
    record, history = db.get(SHEET), db.corrections(SHEET)
    db.close()
    assert record.fields["roll_number"].status is FieldStatus.OK
    assert record.fields["roll_number"].value == "06613186"
    assert record.fields["section"].status is FieldStatus.AMBIGUOUS  # not touched, not changed
    assert [h["field_name"] for h in history] == ["roll_number", "(sheet)"]


@pytest.mark.slow
def test_monitoring_page_and_a_crafted_file_name_shown_as_plain_text(app_env):
    from streamlit.testing.v1 import AppTest

    db = Database(app_env)
    db.save(
        SheetRecord(
            sheet_id=SHEET,
            source=Source(filename="[click](http://x).png", sha256=SHEET * 5 + "0000", width=1, height=1),
            pipeline_version="t",
            status=RecordStatus.REVIEW_REQUIRED,
            review_reasons=["The section box is empty."],
            fields={"section": FieldResult(status=FieldStatus.EMPTY)},
        )
    )
    db.close()
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Monitoring").run()
    assert any(m.label == "Sheets" and m.value == "1" for m in at.metric)
    at.sidebar.radio[0].set_value("Review queue").run()
    titles = [h.value for h in at.subheader]
    assert any(t.startswith(r"\[click\]") for t in titles)  # escaped: shown as text, not a link
