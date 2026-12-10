from jobpilot.sources.discovery import board_from_link, candidate_boards, names_agree


def test_board_from_a_tracker_link():
    assert board_from_link("https://job-boards.greenhouse.io/acme/jobs/55") == (
        "GREENHOUSE",
        "acme",
    )
    assert board_from_link("https://jobs.lever.co/acme/abc") == ("LEVER", "acme")
    assert board_from_link("https://jobs.ashbyhq.com/acme") == ("ASHBY", "acme")
    assert board_from_link("https://www.linkedin.com/jobs/view/1/") is None
    assert board_from_link("https://evil.example/jobs.lever.co/acme") is None
    assert board_from_link(None) is None


def test_candidates_are_plain_and_capped():
    assert candidate_boards(["Hugging Face"], []) == ["huggingface", "hugging-face"]
    assert candidate_boards(["Acme Inc"], ["acme.com"]) == ["acme"]
    assert candidate_boards(["AI"], []) == []  # too short to guess safely
    assert len(candidate_boards(["a b c d", "e f g h", "i j k l"], ["x1y2.com"])) <= 4


def test_name_agreement_is_exact_not_fuzzy():
    assert names_agree("Hugging Face", "HuggingFace")
    assert names_agree("Stripe Inc.", "Stripe")
    assert not names_agree("Meta", "Meta Platforms Ltd Trading")
    assert not names_agree("Apple", "Applied Intuition")
