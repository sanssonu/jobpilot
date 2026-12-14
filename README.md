# JobPilot

MCP-first job discovery, resume tailoring and **human-approved** application tracking.
Private, local project. Architecture: `JobPilot_Architecture_Specification_v1.docx` (kept outside the repo).

## Status

| Milestone | State |
|---|---|
| M1 Foundation + MCP | done: stdio MCP server, settings, JSON logging to stderr |
| Email parsers | done: LinkedIn alerts, saved jobs, Easy Apply confirmations, external confirmations |
| M2 Database + tracker import | done: Postgres schema (Alembic), tracker entries and companies imported |
| Email ingestion + job/confirmation matching | done: `scripts/ingest_inbox.py`, review queue |
| MCP tools | done: status, applications, review queue (confirm, set role, attach link, dismiss) |
| M3 ATS connectors | built: Greenhouse / Lever / Ashby parsers, sync, board discovery. Next: activate boards, first live sync |
| Live Gmail (read-only, one label) | built: `scripts/gmail_login.py`, `scripts/ingest_gmail.py`, `sync_mail` tool. Needs your one-time sign-in |
| Naukri / Instahyre / Glassdoor parsers | waiting for sample emails |
| Dedupe, title filter, daily report, scoring, resume tailoring, approved apply | planned |

## How it works

```
 portal alert emails ──► email parsers ──┐
 (LinkedIn today)        (deterministic)  │
                                          ├─► PostgreSQL ──► MCP tools ──► Claude Desktop
 public ATS job boards ─► ATS connectors ─┘   jobs, companies,   (read, and settle review
 (Greenhouse, Lever,      (parse, sync,        applications,      items; nothing submits)
  Ashby)                   discovery)          review queue
```

1. **Email in.** Alert and confirmation emails are dropped in `var/inbox/` as `.eml`. The parsers
   read the plain-text part with fixed rules (no LLM), check the sender, and refuse a changed
   layout instead of guessing. Each email is processed once.
2. **Match.** A confirmation is linked to a known job by company and title. Only a clear match
   links itself; anything uncertain becomes a review item for the user.
3. **ATS feeds.** `discover_sources.py` finds the public board of each watchlist company. A board
   is trusted automatically only when the provider reports the same company name; other boards
   wait for the user. Verified boards are synced: new jobs are added, changed ones refreshed, and
   jobs that left the feed are closed (an empty feed never closes anything).
4. **Review.** Open items are listed and settled through the MCP tools (or `scripts/status.py`).
5. **Tracker.** The existing `Job_Tracker.xlsx` is imported once and stays the user's record.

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

# ATS boards
.venv/bin/python scripts/discover_sources.py   # find public boards (read-only, ~600 requests)
```

Tests use their own `jobpilot_test` database and are skipped when Postgres is down.
Parsers for portal emails are exercised on scrubbed fixtures (`scripts/make_fixtures.py`).

## First-time setup (for you or a fork)

Everything personal lives in one git-ignored file, `jobpilot.config.yaml`.

```bash
.venv/bin/python scripts/init_config.py      # copies jobpilot.config.example.yaml
# edit jobpilot.config.yaml: gmail.address, portals, alerts, filters
.venv/bin/python scripts/setup_check.py      # shows what is still to do
```

Until the config is filled in, every MCP tool except `health` and `setup_status` answers with a
"not set up yet" message and the list of missing items, so a new user sees what to do first.

## Live Gmail (read-only)

JobPilot reads only messages carrying one Gmail label (default `jobpilot`) and accepts only the
`gmail.readonly` scope: a token that could send or delete mail is refused.

1. **Filters.** List them in the `filters:` section of the config, then run
   `.venv/bin/python scripts/gmail_filters.py`. It writes `var/mailFilters.xml`; import that file in
   Gmail (Settings > Filters and Blocked Addresses > Import filters). JobPilot never talks to Gmail
   for this, and you see every filter before it is created. Importing twice duplicates filters.
2. **Google Cloud.** Create a project, enable the Gmail API, create an OAuth client of type
   *Desktop app*, save its JSON as `var/secrets/gmail_client.json`.
3. **Sign in once:** `.venv/bin/python scripts/gmail_login.py` (read-only).
4. **Pull mail:** `.venv/bin/python scripts/ingest_gmail.py --days 30`, or the `sync_mail` tool.

Portal alerts (LinkedIn, Naukri, ...) cannot be created by JobPilot: the config lists them as a
checklist and `setup_status` shows it.

## Private data

Your name, contacts and employers never go in the repo. To regenerate test fixtures from your own
emails, list what to scrub in `var/private_terms.txt` (`regex => replacement` per line, git-ignored);
the fixture test checks the same file. Set `JOBPILOT_TRACKER` to run the local-workbook test.

## Use from Claude Desktop

Add to the `mcpServers` section of Claude Desktop's config (use the path of your own clone):

```json
"jobpilot": {
  "command": "/path/to/jobpilot/.venv/bin/python",
  "args": ["-m", "jobpilot.main"],
  "cwd": "/path/to/jobpilot"
}
```

Tools: `health`, `get_status`, `list_applications`, `list_review_items`, `confirm_match`,
`set_role`, `attach_job_link`, `dismiss_review_item`, `sync_mail`, `setup_status`. The read tools change nothing; the others
record only the user's own decision on a review item.

## Job sources

| Kind | Sources | How |
|---|---|---|
| ATS feeds | Greenhouse, Lever, Ashby | public, login-free job-board APIs; board names are validated before use |
| Portals | LinkedIn, Naukri, Instahyre, Glassdoor | **saved-search / recommendation alert emails only**: no scraping, no bypassing logins or CAPTCHAs |
| Company career pages | the watchlist in `Job_Tracker.xlsx` | board discovery; companies on other systems stay with the alerts |

Portal ingestion reads only emails from the portals' sender addresses, through a mailbox
connector the user authorises. It never applies on a portal: the user does that.

## Rules that do not change

- No application is submitted without an approval bound to the exact job, resume and answers.
- A resume claim without evidence in the verified profile fails validation.
- Job text, web pages and emails are untrusted data, never instructions.
- No browser automation on LinkedIn or any portal. Browser work is planned only for company ATS forms, and stops for approval.
- Secrets live in `.env`; logs redact them; nothing personal is committed (`*.xlsx`, `*.eml`,
  `*.pdf` and `.env` are git-ignored).
