from pathlib import Path

import openpyxl

APPLICATION_HEADER = [
    "ID", "Company", "Role", "Job link", "Source", "Country", "Location", "Mode", "Applied on",
    "Stage", "Closed reason", "Fit", "Excitement (1-5)", "Resume version", "Contact", "Next step",
    "Next date", "Last updated", "Days idle (auto)", "Rounds logged (auto)", "Heard back (auto)",
    "Salary range", "Notice period", "Notes", "Sort key (auto)",
]  # fmt: skip
INTERVIEW_HEADER = [
    "App ID", "Company (auto)", "Role (auto)", "Round #", "Round type", "Date", "Interviewer",
    "Questions asked", "How it went (1-5)", "Outcome", "Learnings / prep for next time",
]  # fmt: skip


def make_workbook(path: Path, rows: list[dict], interviews: list[dict] | None = None) -> Path:
    """A synthetic tracker (no real data) shaped like the user's Job_Tracker.xlsx."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Applications"
    ws.append(APPLICATION_HEADER)
    for r in rows:
        ws.append([r.get(h) for h in APPLICATION_HEADER])
    wi = wb.create_sheet("Interview log")
    wi.append(INTERVIEW_HEADER)
    for r in interviews or []:
        wi.append([r.get(h) for h in INTERVIEW_HEADER])
    wb.create_sheet("Dashboard")
    wb.create_sheet("Lists")
    wb.save(path)
    return path


def row(i: int, company: str, country="India", url=None, **kw) -> dict:
    return {
        "ID": f"A-{i:03d}", "Company": company, "Country": country, "Job link": url,
        "Stage": kw.pop("Stage", "Wishlist"), **kw,
    }  # fmt: skip
