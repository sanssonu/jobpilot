import pytest
from pydantic import ValidationError

from jobpilot.config.settings import Settings


def test_defaults_are_safe(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = Settings(_env_file=None)
    assert s.app_env == "development"
    assert s.scheduler_enabled is False
    assert s.anthropic_api_key is None


def test_secret_never_appears_in_repr():
    s = Settings(_env_file=None, anthropic_api_key="sk-test-123")
    assert "sk-test-123" not in repr(s)
    assert "sk-test-123" not in str(s.model_dump())


def test_rejects_bad_values():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, discovery_max_concurrency=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, mcp_transport="carrier-pigeon")
