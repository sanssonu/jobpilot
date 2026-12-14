import shutil
from pathlib import Path

import pytest
import yaml

from jobpilot.config.settings import Settings
from jobpilot.config.setup import setup_status
from jobpilot.config.user_config import (
    EXAMPLE_NAME,
    REPO_ROOT,
    ConfigError,
    SetupNeeded,
    load_config,
    missing_required,
    require_config,
)

EXAMPLE = REPO_ROOT / EXAMPLE_NAME


def write(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "jobpilot.config.yaml"
    p.write_text(yaml.safe_dump(data))
    return p


def test_the_shipped_template_is_valid_but_not_filled_in():
    cfg = load_config(EXAMPLE)
    assert cfg.gmail.label == "jobpilot" and cfg.portals["linkedin"].enabled
    assert missing_required(cfg)  # the placeholder address counts as missing


def test_a_filled_in_config_passes(tmp_path):
    data = yaml.safe_load(EXAMPLE.read_text())
    data["gmail"]["address"] = "real.person@gmail.com"
    cfg = require_config(write(tmp_path, data))
    assert cfg.gmail.address == "real.person@gmail.com"


def test_a_fresh_fork_gets_a_set_up_message_not_a_crash(tmp_path):
    with pytest.raises(SetupNeeded, match="setup_status"):
        require_config(tmp_path / "missing.yaml")
    with pytest.raises(SetupNeeded, match="gmail.address"):
        require_config(EXAMPLE)


@pytest.mark.parametrize(
    "patch",
    [
        {"gmail": {"label": "bad label!"}},
        {"gmail": {"lookback_days": 0}},
        {"gmail": {"address": "not-an-email"}},
        {"gmial": {}},  # a typo in a key is an error
        {"portals": {"linkedin": {"sender_addresses": ["nope"]}}},
    ],
)
def test_invalid_config_is_reported_in_plain_words(tmp_path, patch):
    with pytest.raises(ConfigError) as e:
        load_config(write(tmp_path, patch))
    assert e.value.problems


def test_broken_yaml_is_an_error_not_a_traceback(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("gmail: [unclosed")
    with pytest.raises(ConfigError):
        load_config(p)


def test_setup_status_lists_what_blocks_and_what_only_you_can_do(tmp_path):
    cfg = tmp_path / "jobpilot.config.yaml"
    shutil.copyfile(EXAMPLE, cfg)
    settings = Settings(
        _env_file=None,
        config_path=str(cfg),
        gmail_client_secret_path=str(tmp_path / "none.json"),
        gmail_token_path=str(tmp_path / "none-token.json"),
    )
    result = setup_status(settings, database_ok=False)
    by_id = {c["id"]: c for c in result["checks"]}
    assert not result["ready"]
    assert {"gmail_address", "database", "gmail_client", "gmail_connected"} <= set(
        result["blocking"]
    )
    assert by_id["alerts_linkedin"]["status"] == "MANUAL"  # only the user can create alerts
    assert "GenAI Lead India" in by_id["alerts_linkedin"]["how"]
    assert "naukri" not in " ".join(by_id)  # disabled portals are not nagged about


def test_setup_status_without_a_config_says_to_copy_the_template(tmp_path):
    settings = Settings(_env_file=None, config_path=str(tmp_path / "missing.yaml"))
    result = setup_status(settings, database_ok=True)
    assert result["blocking"][0] == "config_file"
    assert EXAMPLE_NAME in result["checks"][0]["how"]
