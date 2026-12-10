from jobpilot.tracker.normalize import company_aliases, employer_domain, normalize_company


def test_normalize_company():
    assert normalize_company("D. E. Shaw") == "d e shaw"
    assert normalize_company("  Amazon / AWS ") == "amazon aws"


def test_aliases_split_slashes_and_brackets():
    assert company_aliases("Amazon / AWS") == ["amazon aws", "amazon", "aws"]
    assert company_aliases("Krutrim (Ola)") == ["krutrim ola", "krutrim", "ola"]


def test_aliases_drop_legal_suffixes():
    assert "acme" in company_aliases("Acme Technologies Pvt Ltd")


def test_employer_domain():
    assert employer_domain("https://careers.google.com") == "google.com"
    assert employer_domain("https://deepmind.google/about/careers/") == "deepmind.google"
    assert employer_domain("https://www.amazon.jobs") == "amazon.jobs"


def test_platform_domains_never_identify_an_employer():
    for url in (
        "https://boards.greenhouse.io/acme",
        "https://jobs.lever.co/acme",
        "https://www.linkedin.com/company/acme/jobs",
        "https://acme.myworkdayjobs.com/en-US/careers",
    ):
        assert employer_domain(url) is None
    assert employer_domain(None) is None
