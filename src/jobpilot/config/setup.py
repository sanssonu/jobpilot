"""What is still to do before JobPilot works for this user. Read-only: it changes nothing."""

from __future__ import annotations

import json
from pathlib import Path

from jobpilot.config.settings import Settings
from jobpilot.config.user_config import (
    EXAMPLE_NAME,
    REPO_ROOT,
    ConfigError,
    config_path,
    is_placeholder,
    load_config,
)
from jobpilot.mail.gmail import READONLY_SCOPE


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else REPO_ROOT / p


def _check(id_: str, title: str, ok: bool, how: str, *, manual: bool = False) -> dict:
    status = "OK" if ok else ("MANUAL" if manual else "TODO")
    return {"id": id_, "title": title, "status": status, **({} if ok else {"how": how})}


def setup_status(settings: Settings, database_ok: bool) -> dict:
    """A checklist: TODO items block use; MANUAL items are steps only the user can do."""
    cfg_file = config_path(settings)
    checks = [
        _check(
            "config_file",
            "Config file exists",
            cfg_file.exists(),
            f"Copy {EXAMPLE_NAME} to {cfg_file.name} (or run scripts/init_config.py)",
        )
    ]
    cfg = None
    if cfg_file.exists():
        try:
            cfg = load_config(cfg_file)
            checks.append(_check("config_valid", "Config is valid", True, ""))
        except ConfigError as exc:
            checks.append(_check("config_valid", "Config is valid", False, "; ".join(exc.problems)))
    if cfg:
        checks.append(
            _check(
                "gmail_address",
                "Gmail account filled in",
                not is_placeholder(cfg.gmail.address),
                "Set gmail.address in the config",
            )
        )
    checks.append(
        _check(
            "database",
            "Database reachable",
            database_ok,
            "docker compose up -d postgres, then .venv/bin/alembic upgrade head",
        )
    )
    client = _path(settings.gmail_client_secret_path)
    checks.append(
        _check(
            "gmail_client",
            "Google OAuth client file present",
            client.exists(),
            "Create a Desktop OAuth client in Google Cloud and save it as "
            + settings.gmail_client_secret_path,
        )
    )
    token = _path(settings.gmail_token_path)
    connected = False
    if token.exists():
        try:
            connected = set(json.loads(token.read_text()).get("scopes", [])) == {READONLY_SCOPE}
        except (OSError, ValueError):
            connected = False
    checks.append(
        _check(
            "gmail_connected",
            "Gmail connected (read-only)",
            connected,
            "Run scripts/gmail_login.py and allow read-only access",
        )
    )
    if cfg:
        checks.append(
            _check(
                "gmail_filters",
                "Gmail filter file generated",
                (REPO_ROOT / "var" / "mailFilters.xml").exists(),
                "Run scripts/gmail_filters.py, then import var/mailFilters.xml in Gmail "
                "(Settings > Filters and Blocked Addresses > Import filters)",
                manual=True,
            )
        )
        for name, portal in cfg.portals.items():
            if not portal.enabled:
                continue
            todo = [
                f"{a.name}: keywords '{a.keywords}', location '{a.location}', {a.frequency}"
                for a in portal.alerts
            ] or ["(no alerts listed in the config)"]
            checks.append(
                _check(
                    f"alerts_{name}",
                    f"{name.title()} alerts created",
                    False,
                    "Create these on the site yourself (JobPilot cannot): " + " | ".join(todo),
                    manual=True,
                )
            )
    blocking = [c["id"] for c in checks if c["status"] == "TODO"]
    return {"ready": not blocking, "blocking": blocking, "checks": checks}
