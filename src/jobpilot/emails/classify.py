"""Decide what kind of email this is. LinkedIn stamps its emails with a template header, which is
far more stable than subject wording; external confirmations are recognised by their wording."""

from __future__ import annotations

import re
from email.message import EmailMessage
from email.utils import parseaddr

from jobpilot.emails.confirmation import is_confirmation, is_rejection, registrable_domain
from jobpilot.emails.loader import body_text
from jobpilot.emails.models import EmailKind, Incident, IncidentCode

_LINKEDIN_TEMPLATES = {
    "email_job_alert_digest_01": EmailKind.LINKEDIN_JOB_ALERT,
    "email_jobs_saved_job_reminder_01": EmailKind.LINKEDIN_SAVED_JOB,
    "email_application_confirmation_with_nba_01": EmailKind.LINKEDIN_APPLICATION_CONFIRMATION,
}


def classify(msg: EmailMessage) -> tuple[EmailKind, list[Incident]]:
    sender_domain = registrable_domain(parseaddr(str(msg.get("From", "")))[1])
    template = str(msg.get("X-LinkedIn-Template", "")).strip()

    if template or sender_domain == "linkedin.com":
        if sender_domain != "linkedin.com":  # LinkedIn headers on someone else's email
            return EmailKind.UNKNOWN, [
                Incident(code=IncidentCode.SENDER_MISMATCH, detail=f"sender {sender_domain}")
            ]
        if template.startswith("email_hire_inmail"):
            return EmailKind.LINKEDIN_RECRUITER_MESSAGE, []
        kind = _LINKEDIN_TEMPLATES.get(template)
        if kind is not None:
            return kind, []
        return EmailKind.LINKEDIN_OTHER, [
            Incident(code=IncidentCode.UNHANDLED_TEMPLATE, detail=template or "no template header")
        ]

    subject, text = str(msg.get("Subject", "")), body_text(msg)
    if sender_domain == "instahyre.com":
        if re.search(r"viewed your resume", f"{subject} {text[:600]}", re.I):
            return EmailKind.INSTAHYRE_RESUME_VIEWED, []
        return EmailKind.UNKNOWN, [
            Incident(code=IncidentCode.UNHANDLED_TEMPLATE, detail="instahyre: unknown email")
        ]
    if is_rejection(subject, text):
        return EmailKind.UNKNOWN, [Incident(code=IncidentCode.STATUS_UPDATE_NOT_SUPPORTED)]
    if is_confirmation(subject, text):
        return EmailKind.EXTERNAL_CONFIRMATION, []
    return EmailKind.UNKNOWN, [Incident(code=IncidentCode.UNKNOWN_EMAIL)]
