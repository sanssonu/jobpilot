from jobpilot.emails import EmailKind


def test_ripplehire_confirmation_has_title_id_and_company(fx):
    p = fx("ust_ripplehire_confirmation")
    assert p.kind == EmailKind.EXTERNAL_CONFIRMATION
    c = p.confirmation
    assert c.company_name == "UST"
    assert c.title == "AI Engineer + Data Scientist- Lead"
    assert c.application_id == "RH1234567"
    assert c.ats_hint == "RIPPLEHIRE"  # known from the Reply-To domain
    assert c.sender_domain == "ust.com"


def test_company_only_confirmation_has_no_title_or_id(fx):
    p = fx("deshaw_confirmation")
    assert p.kind == EmailKind.EXTERNAL_CONFIRMATION
    c = p.confirmation
    assert c.company_name == "D. E. Shaw"
    assert c.company_source == "subject"
    assert c.title is None and c.application_id is None
    assert c.sender_domain == "deshaw.com"  # a subdomain (hyd.deshaw.com) maps to its parent


def test_registrable_domain():
    from jobpilot.emails.confirmation import registrable_domain

    assert registrable_domain("a@hyd.deshaw.com") == "deshaw.com"
    assert registrable_domain("x@careers.example.co.uk") == "example.co.uk"
    assert registrable_domain("nonsense") is None
