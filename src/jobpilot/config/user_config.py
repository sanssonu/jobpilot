"""The user's own configuration (jobpilot.config.yaml) and a checklist of what is still to do.

The file holds no secrets. A value that still looks like a template placeholder is treated as
missing, so a fresh fork starts with a clear "fill these in" list instead of a half-working tool.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from jobpilot.config.settings import Settings, get_settings

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLE_NAME = "jobpilot.config.example.yaml"
_EMAIL = re.compile(r"^[^@\s,;<>()\"']+@[^@\s,;<>()\"']+\.[A-Za-z]{2,}$")
_LABEL = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in a key is an error, not silently ignored


def is_placeholder(value: str) -> bool:
    v = value.strip().lower()
    return not v or "example.com" in v or "<" in v or v.startswith("your")


class GmailConfig(_Strict):
    address: str = ""
    label: str = "jobpilot"
    lookback_days: Annotated[int, Field(ge=1, le=90)] = 7
    max_messages: Annotated[int, Field(ge=1, le=500)] = 200

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not _LABEL.match(v):
            raise ValueError("label may contain only letters, digits, '-' and '_'")
        return v

    @field_validator("address")
    @classmethod
    def _address(cls, v: str) -> str:
        if v and not _EMAIL.match(v):
            raise ValueError("not an email address")
        return v


class Targets(_Strict):
    roles: list[str] = []
    locations: list[str] = []


class PortalAlert(_Strict):
    name: str
    keywords: str = ""
    location: str = ""
    frequency: str = "daily"


class PortalConfig(_Strict):
    enabled: bool = False
    profile_url: str = ""  # optional; Naukri, Instahyre and Glassdoor have no personal URL
    sender_addresses: list[str] = []
    alerts: list[PortalAlert] = []

    @field_validator("sender_addresses")
    @classmethod
    def _senders(cls, v: list[str]) -> list[str]:
        for a in v:
            if not _EMAIL.match(a):
                raise ValueError(f"not an email address: {a!r}")
        return v


class FilterOptions(_Strict):
    skip_inbox: bool = False
    mark_read: bool = False
    never_spam: bool = True
    star: bool = False
    important: bool = False


class FilterSpec(_Strict):
    name: str
    label: str | None = None  # default: the Gmail label above
    from_: Annotated[list[str], Field(alias="from")] = []
    subject_any: list[str] = []
    has_words: str = ""
    exclude_words: str = ""
    options: FilterOptions = FilterOptions()

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @field_validator("from_")
    @classmethod
    def _from(cls, v: list[str]) -> list[str]:
        for a in v:
            if not _EMAIL.match(a):
                raise ValueError(f"not an email address: {a!r}")
        return v

    @field_validator("label")
    @classmethod
    def _label(cls, v: str | None) -> str | None:
        if v is not None and not _LABEL.match(v):
            raise ValueError("label may contain only letters, digits, '-' and '_'")
        return v


class Watchlist(_Strict):
    tracker_path: str = ""


class UserConfig(_Strict):
    gmail: GmailConfig = GmailConfig()
    targets: Targets = Targets()
    portals: dict[str, PortalConfig] = {}
    watchlist: Watchlist = Watchlist()
    filters: list[FilterSpec] = []


class ConfigError(Exception):
    """The config file is missing or invalid. ``problems`` are plain sentences for the user."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def config_path(settings: Settings | None = None) -> Path:
    raw = (settings or get_settings()).config_path
    return Path(raw) if raw else REPO_ROOT / "jobpilot.config.yaml"


def load_config(path: Path | None = None) -> UserConfig:
    path = path or config_path()
    if not path.exists():
        raise ConfigError([f"{path.name} not found: copy {EXAMPLE_NAME} to {path.name}"])
    try:
        data = yaml.safe_load(path.read_text()) or {}
        return UserConfig.model_validate(data)
    except yaml.YAMLError:
        raise ConfigError([f"{path.name} is not valid YAML"]) from None
    except ValidationError as exc:
        raise ConfigError(
            [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        ) from None


def missing_required(cfg: UserConfig) -> list[str]:
    out = []
    if is_placeholder(cfg.gmail.address):
        out.append("gmail.address: put the Gmail account that receives your job emails")
    return out


class SetupNeeded(RuntimeError):
    """Raised by tools when JobPilot has not been configured yet; the text says what to do."""


def require_config(path: Path | None = None) -> UserConfig:
    try:
        cfg = load_config(path)
    except ConfigError as exc:
        problems = exc.problems
    else:
        problems = missing_required(cfg)
        if not problems:
            return cfg
    raise SetupNeeded(
        "JobPilot is not set up yet. " + " | ".join(problems) + ". Call `setup_status` for the "
        "full checklist."
    )
