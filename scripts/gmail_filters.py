"""Write var/mailFilters.xml from the filters in jobpilot.config.yaml. No contact with Gmail.

.venv/bin/python scripts/gmail_filters.py
Then in Gmail: Settings > See all settings > Filters and Blocked Addresses > Import filters >
choose the file > Open file > review the list > Create filters.
Importing twice creates duplicates; delete old JobPilot filters first if you change the config.
"""

from jobpilot.config.user_config import REPO_ROOT, ConfigError, load_config
from jobpilot.mail.filters import FilterError, build_filters_xml


def main() -> int:
    try:
        cfg = load_config()
        xml = build_filters_xml(cfg)
    except (ConfigError, FilterError) as exc:
        print("Cannot build filters:", exc)
        return 1
    out = REPO_ROOT / "var" / "mailFilters.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml)
    print(f"Wrote {out} ({len(cfg.filters)} filters, label '{cfg.gmail.label}').")
    print("Import it in Gmail: Settings > Filters and Blocked Addresses > Import filters.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
