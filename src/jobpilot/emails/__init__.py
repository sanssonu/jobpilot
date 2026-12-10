"""Parsing of portal alert emails and application confirmations.

Email content is untrusted input. Every parser here is deterministic (regular expressions over
text): nothing in an email can change behaviour, and extracted fields are length-capped.
"""

from jobpilot.emails.models import EmailKind, ParsedEmail
from jobpilot.emails.parse import parse_email

__all__ = ["EmailKind", "ParsedEmail", "parse_email"]
