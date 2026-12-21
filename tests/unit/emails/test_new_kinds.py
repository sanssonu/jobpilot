from email.message import EmailMessage
from pathlib import Path

from jobpilot.emails import EmailKind, parse_email
from jobpilot.ingest.jobs import normalize_title

FX = Path(__file__).resolve().parents[2] / "fixtures" / "emails"


def test_recruiter_message_yields_only_the_job():
    p = parse_email(FX / "linkedin_recruiter_message.eml")
    assert p.kind == EmailKind.LINKEDIN_RECRUITER_MESSAGE and not p.incidents
    (card,) = p.cards
    assert (card.company, card.title, card.external_job_id) == (
        "Qure.ai",
        "SDE-3, LLM Engineer",
        "4499597316",
    )
    assert card.job_url == "https://www.linkedin.com/jobs/view/4499597316/"
    assert card.work_mode.value == "HYBRID" and "Bangalore" in card.location
    stored = card.model_dump_json().lower()  # what reaches the database
    assert "recruiter" not in stored and "talent acquisition" not in stored


def test_recruiter_message_without_a_job_is_reported_not_guessed():
    msg = EmailMessage()
    msg["From"] = "Someone <inmail-hit-reply@linkedin.com>"
    msg["X-LinkedIn-Template"] = "email_hire_inmail_initial_single_01"
    msg["Subject"] = "Hello"
    msg.set_content("Please send me your bank details.")
    p = parse_email(msg)
    assert p.cards == [] and [i.code.value for i in p.incidents] == ["SCHEMA_CHANGED"]


def test_external_confirmation_reads_the_title_and_a_dotted_company_name():
    c = parse_email(FX / "qure_confirmation.eml").confirmation
    assert (c.company_name, c.title, c.sender_domain) == ("Qure.ai", "SDE - III, LLM", "qure.ai")


def test_instahyre_resume_viewed_is_a_signal_without_the_recruiter():
    p = parse_email(FX / "instahyre_resume_viewed.eml")
    assert p.kind == EmailKind.INSTAHYRE_RESUME_VIEWED and p.cards == []
    assert p.signal == {
        "portal": "Instahyre",
        "event": "RESUME_VIEWED",
        "count": 1,
        "role": "Lead Technical Consultant - AI, LLM, Java",
    }
    assert "recruit firm" not in p.model_dump_json().lower()


def test_resume_viewed_from_someone_else_is_not_an_instahyre_signal():
    msg = EmailMessage()
    msg["From"] = "Instahyre <alerts@instahyre-careers.example>"
    msg["Subject"] = "Your resume was viewed by 1 recruiter today!"
    msg.set_content("1 recruiter has recently viewed your resume")
    assert parse_email(msg).kind != EmailKind.INSTAHYRE_RESUME_VIEWED


def test_other_instahyre_mail_is_reported_as_unhandled():
    msg = EmailMessage()
    msg["From"] = "Instahyre <noreply@instahyre.com>"
    msg["Subject"] = "New opportunities for you"
    msg.set_content("Here are some jobs")
    p = parse_email(msg)
    assert p.kind == EmailKind.UNKNOWN and p.incidents


def test_roman_numeral_levels_match_digits():
    assert normalize_title("SDE - III, LLM") == normalize_title("SDE-3 LLM") == "sde 3 llm"
    assert normalize_title("Engineer II") == "engineer 2"
