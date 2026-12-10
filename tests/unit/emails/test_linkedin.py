from datetime import UTC, date, datetime

from jobpilot.emails import EmailKind
from jobpilot.emails.models import WorkMode


def test_single_search_alert(fx):
    p = fx("linkedin_alert_single")
    assert p.kind == EmailKind.LINKEDIN_JOB_ALERT
    assert not p.incidents
    assert len(p.cards) == 6
    first = p.cards[0]
    assert (first.title, first.company, first.location) == (
        "Generative AI Engineer (6-10 Years)",
        "KPMG India",
        "New Delhi",
    )
    assert first.external_job_id == "4485329863"
    assert first.job_url == "https://www.linkedin.com/jobs/view/4485329863/"
    assert first.search_name == "Generative AI Engineer"
    assert first.applies_with_profile
    assert p.received_at == datetime(2026, 12, 8, 3, 8, 6, tzinfo=UTC)


def test_every_card_has_a_job_id_and_no_tracking_parameters(fx):
    for name in ("linkedin_alert_single", "linkedin_alert_batch", "linkedin_alert_ai_engineer"):
        for c in fx(name).cards:
            assert c.external_job_id and c.external_job_id.isdigit()
            assert c.job_url == f"https://www.linkedin.com/jobs/view/{c.external_job_id}/"
            assert "?" not in c.job_url


def test_batch_alert_keeps_each_search_apart(fx):
    p = fx("linkedin_alert_batch")
    assert len(p.cards) == 10
    by_search: dict[str, list] = {}
    for c in p.cards:
        by_search.setdefault(c.search_name, []).append(c)
    assert {k: len(v) for k, v in by_search.items()} == {
        "Generative AI Engineer": 8,  # two alerts share this title (Delhi NCR and Gurugram)
        "Agentic AI Engineer": 2,
    }
    agentic = by_search["Agentic AI Engineer"]
    assert {c.location for c in agentic} == {"Montreal, QC", "Canada"}
    assert len({c.saved_search_id for c in agentic}) == 1
    assert agentic[0].saved_search_id is not None
    assert agentic[0].search_keywords == "Agentic AI Engineer"


def test_salary_is_captured_when_shown(fx):
    p = fx("linkedin_alert_batch")
    paid = [c for c in p.cards if c.salary_text]
    assert [c.company for c in paid] == ["TAAS Partners"]
    assert paid[0].salary_text == "₹6M-₹10M / year"


def test_tags_and_social_proof(fx):
    cards = {c.company: c for c in fx("linkedin_alert_batch").cards}
    assert cards["STMicroelectronics"].actively_hiring
    assert not cards["EXL"].actively_hiring  # "3 company alumni" is social proof, not a tag
    assert cards["EXL"].extras == []  # social proof lines are recognised, not left over


def test_saved_job_reminder_lists_all_saved_jobs(fx):
    p = fx("linkedin_saved_job")
    assert p.kind == EmailKind.LINKEDIN_SAVED_JOB
    assert [c.company for c in p.cards] == [
        "Anthropic", "Quest Global", "GlobalLogic", "Philips", "JPMorganChase",
    ]  # fmt: skip
    assert p.cards[0].title == "Applied AI Architect, Beneficial Deployment"
    assert p.cards[2].title.endswith(
        "IRC307099"
    )  # the employer's requisition id stays in the title


def test_saved_job_ignores_connection_details(fx):
    blob = fx("linkedin_saved_job").model_dump_json()
    assert "Connection Name" not in blob and "Connection Headline" not in blob


def test_application_confirmation(fx):
    p = fx("linkedin_application_confirmation")
    assert p.kind == EmailKind.LINKEDIN_APPLICATION_CONFIRMATION
    assert p.applied_on == date(2026, 12, 6)
    assert len(p.cards) == 1
    c = p.cards[0]
    assert (c.title, c.company) == (
        "Generative AI Architect / Data Architect",
        "Tata Consultancy Services",
    )
    assert c.external_job_id == "4495073628"


def test_similar_jobs_are_kept_apart_by_default(fx):
    p = fx("linkedin_application_confirmation")
    assert len(p.similar_cards) == 3
    assert [c.company for c in p.similar_cards] == ["Infosys", "Wipro", "iTCart"]
    with_similar = fx("linkedin_application_confirmation", include_similar=True)
    assert len(with_similar.cards) == 4 and not with_similar.similar_cards


def test_work_mode_is_read_from_the_location():
    from jobpilot.emails.linkedin import _work_mode

    assert _work_mode("Bengaluru (On-site)") == ("Bengaluru", WorkMode.ONSITE)
    assert _work_mode("Remote India (Remote)")[1] == WorkMode.REMOTE
    assert _work_mode("Pune (Hybrid)")[1] == WorkMode.HYBRID
    assert _work_mode("Bengaluru") == ("Bengaluru", WorkMode.UNKNOWN)
