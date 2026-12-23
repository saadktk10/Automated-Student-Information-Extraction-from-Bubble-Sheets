"""Config loading: the real files load, and mistakes give a message naming the file and setting."""

import shutil
from pathlib import Path

import pytest
import yaml

from bubblesheet.config import DEFAULT_CONFIG_DIR, ConfigError, load_config


@pytest.fixture
def cfg_dir(tmp_path: Path) -> Path:
    for name in ("default.yaml", "fields.yaml"):
        shutil.copyfile(DEFAULT_CONFIG_DIR / name, tmp_path / name)
    return tmp_path


def _edit(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def test_real_config_loads():
    cfg = load_config()
    assert cfg.settings.omr.filled_min == 0.25
    assert cfg.fields.fields["roll_number"].source == "omr"
    assert "roll_number_written" not in cfg.fields.output_fields
    assert cfg.fields.output_fields[0] == "student_name"
    assert len(cfg.config_hash) == 12


def test_hash_changes_when_a_setting_changes(cfg_dir):
    before = load_config(cfg_dir).config_hash
    _edit(cfg_dir / "default.yaml", lambda d: d["omr"].update(filled_min=0.3))
    assert load_config(cfg_dir).config_hash != before


def test_missing_file(cfg_dir):
    (cfg_dir / "fields.yaml").unlink()
    with pytest.raises(ConfigError, match=r"fields\.yaml: file not found"):
        load_config(cfg_dir)


def test_broken_yaml(cfg_dir):
    (cfg_dir / "default.yaml").write_text("page: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"default\.yaml: not valid YAML"):
        load_config(cfg_dir)


def test_misspelt_setting_is_named(cfg_dir):
    _edit(cfg_dir / "default.yaml", lambda d: d["omr"].update(filed_min=0.3))
    with pytest.raises(ConfigError, match=r"default\.yaml: omr\.filed_min: unknown setting"):
        load_config(cfg_dir)


def test_wrong_type_is_named(cfg_dir):
    _edit(cfg_dir / "default.yaml", lambda d: d["omr"].update(filled_min="high"))
    with pytest.raises(ConfigError, match=r"default\.yaml: omr\.filled_min"):
        load_config(cfg_dir)


def test_threshold_out_of_range(cfg_dir):
    _edit(cfg_dir / "default.yaml", lambda d: d["omr"].update(second_mark_max=2))
    with pytest.raises(ConfigError, match=r"omr\.second_mark_max"):
        load_config(cfg_dir)


def test_broken_regex_is_named(cfg_dir):
    _edit(cfg_dir / "fields.yaml", lambda d: d["fields"]["section"].update(pattern="^[A-Z$"))
    with pytest.raises(ConfigError, match=r"fields\.section\.pattern.*not a valid regular expression"):
        load_config(cfg_dir)


def test_unknown_hint(cfg_dir):
    _edit(cfg_dir / "fields.yaml", lambda d: d["fields"]["section"].update(hint="letters"))
    with pytest.raises(ConfigError, match=r"fields\.section\.hint"):
        load_config(cfg_dir)


def test_group_with_unknown_field(cfg_dir):
    _edit(cfg_dir / "fields.yaml", lambda d: d.update(exactly_one_of=[["class", "grade"]]))
    with pytest.raises(ConfigError, match="unknown fields: grade"):
        load_config(cfg_dir)


def test_env_var_picks_the_folder(cfg_dir, monkeypatch):
    _edit(cfg_dir / "default.yaml", lambda d: d["batch"].update(workers=3))
    monkeypatch.setenv("BUBBLESHEET_CONFIG_DIR", str(cfg_dir))
    assert load_config().settings.batch.workers == 3
