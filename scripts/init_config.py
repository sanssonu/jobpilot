"""Create jobpilot.config.yaml from the template (never overwrites an existing file).

.venv/bin/python scripts/init_config.py
"""

import shutil

from jobpilot.config.user_config import EXAMPLE_NAME, REPO_ROOT, config_path


def main() -> None:
    target = config_path()
    if target.exists():
        raise SystemExit(f"{target} already exists; edit it instead.")
    shutil.copyfile(REPO_ROOT / EXAMPLE_NAME, target)
    print(f"Created {target}\nOpen it and fill in gmail.address, your portals and your alerts.")
    print("Then run: .venv/bin/python scripts/setup_check.py")


if __name__ == "__main__":
    main()
