"""Build small synthetic emails for ingestion tests (no real data)."""

from email.message import EmailMessage


def eml(
    body: str,
    subject: str,
    sender: str,
    message_id: str,
    date="Tue, 08 Dec 2026 03:08:06 +0000",
    **h,
):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"], m["Date"] = (
        sender, "me@example.com", subject, f"<{message_id}@test.invalid>", date,
    )  # fmt: skip
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return bytes(m)


def card(title: str, company: str, job_id: int, location="Pune") -> str:
    return (
        f"{title}\n{company}\n{location}\nApply with resume & profile\n"
        f"View job: https://www.linkedin.com/comm/jobs/view/{job_id}/?trk=x\n"
        "---------------------------------------------------------\n"
    )


def alert(message_id: str, *cards: str, date="Tue, 08 Dec 2026 03:08:06 +0000") -> bytes:
    body = (
        "Hi Test,\nSome Co is hiring. This is based on your alert for “AI Engineer”.\n"
        + "".join(cards)
    )
    return eml(
        body, "New jobs", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", message_id, date,
        X_LinkedIn_Template="email_job_alert_digest_01",
    )  # fmt: skip


def company_confirmation(
    message_id: str, company: str, title: str | None = None, app_id: str | None = None,
    date="Wed, 09 Dec 2026 10:00:00 +0000",
) -> bytes:  # fmt: skip
    body = "Your application has been received.\n"
    if app_id:
        body += f"Application ID: {app_id}\n"
    if title:
        body += f"We have received your application for the position of {title} at {company}.\n"
    return eml(
        body,
        f"Your application to {company}",
        f"{company} HR <hr@{company.lower()}.example>",
        message_id,
        date,
    )
