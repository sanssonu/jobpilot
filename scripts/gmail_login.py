"""One-time Gmail sign-in (you do this; JobPilot never sees your password).

1. In Google Cloud Console create a project, enable the Gmail API, and create an OAuth client of
   type "Desktop app". Download its JSON to var/secrets/gmail_client.json.
2. Run:  .venv/bin/python scripts/gmail_login.py
   A browser opens; sign in and allow *read-only* access. The token is saved with mode 600.
"""

import json
import os
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from jobpilot.config.settings import get_settings
from jobpilot.mail.gmail import READONLY_SCOPE


def main() -> None:
    settings = get_settings()
    client_file, token_file = (
        Path(settings.gmail_client_secret_path),
        Path(settings.gmail_token_path),
    )
    if not client_file.exists():
        raise SystemExit(f"Put the downloaded OAuth client JSON at {client_file} first.")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), [READONLY_SCOPE])
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(
        json.dumps(
            {
                "client_id": creds.client_id,
                "client_secret": creds.client_secret,
                "refresh_token": creds.refresh_token,
                "scopes": [READONLY_SCOPE],
            }
        )
    )
    os.chmod(token_file, 0o600)
    print(f"Connected (read-only). Token saved to {token_file}")


if __name__ == "__main__":
    main()
