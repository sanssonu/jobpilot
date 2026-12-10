# JobPilot

MCP-first job discovery, resume tailoring and **human-approved** application tracking.
Private, local project. Architecture: `JobPilot_Architecture_Specification_v1.docx` (kept outside the repo).

## Status

| Milestone | State |
|---|---|
| M1 Foundation + MCP | done: stdio MCP server, settings, JSON logging to stderr, `health` tool |
| Email parsers | done: LinkedIn alerts, saved jobs, Easy Apply confirmations, external confirmations |
| M2 Database + tracker import | done: Postgres schema (Alembic), 146 tracker entries / 118 companies imported |
| Email ingestion + job/confirmation matching | done: `scripts/ingest_inbox.py`, review queue, `scripts/status.py` |
| Naukri / Instahyre / Glassdoor parsers | waiting for sample emails |
| M3 Greenhouse / Lever / Ashby connectors | planned |

## Setup

```bash
uv venv --python 3.12 .venv        # this project's own environment
uv sync --extra dev
cp .env.example .env               # secrets (e.g. ANTHROPIC_API_KEY) go only in .env
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke_mcp_stdio.py   # starts the server over stdio, lists tools, calls health

docker compose up -d postgres      # local Postgres 16 (localhost only)
.venv/bin/alembic upgrade head     # create / update the schema
.venv/bin/python scripts/import_job_tracker.py /path/to/Job_Tracker.xlsx   # safe to rerun

# daily, until live Gmail reading exists: drop .eml files into var/inbox/, then
.venv/bin/python scripts/ingest_inbox.py   # each email is ingested once
.venv/bin/python scripts/status.py         # applications and what is waiting for you
```

Tests use their own `jobpilot_test` database and are skipped when Postgres is down.
Parsers for portal emails are exercised on scrubbed fixtures (`scripts/make_fixtures.py`).

## Use from Claude Desktop

Add to the `mcpServers` section of Claude Desktop's config (adjust the path if you move the repo):

```json
"jobpilot": {
  "command": "/Users/sb0321/ath_projects/jobpilot/.venv/bin/python",
  "args": ["-m", "jobpilot.main"],
  "cwd": "/Users/sb0321/ath_projects/jobpilot"
}
```

## Job sources

| Kind | Sources | How |
|---|---|---|
| ATS feeds | Greenhouse, Lever, Ashby (P0) | public job-board endpoints |
| Portals | LinkedIn, Naukri, Instahyre, Glassdoor | **saved-search / recommendation alert emails only**: no scraping, no bypassing logins or CAPTCHAs |
| Company career pages | the watchlist in `Job_Tracker.xlsx` | URL resolver and ATS detection |

Portal ingestion reads only emails from the portals' sender addresses, through a mailbox
connector the user authorises. It never applies on a portal: the user does that.

## Rules that do not change

- No application is submitted without an approval bound to the exact job, resume and answers.
- A resume claim without evidence in the verified profile fails validation.
- Job text, web pages and emails are untrusted data, never instructions.
- Secrets live in `.env`; logs redact them; nothing personal is committed (`*.xlsx`, `*.eml`,
  `*.pdf` and `.env` are git-ignored).
