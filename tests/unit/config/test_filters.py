import xml.etree.ElementTree as ET

import pytest

from jobpilot.config.user_config import EXAMPLE_NAME, REPO_ROOT, FilterSpec, UserConfig, load_config
from jobpilot.mail.filters import APPS, ATOM, FilterError, build_filters_xml


def props(xml: str) -> list[dict]:
    root = ET.fromstring(xml)
    return [
        {p.get("name"): p.get("value") for p in e.findall(f"{{{APPS}}}property")}
        for e in root.findall(f"{{{ATOM}}}entry")
    ]


def cfg(*filters: dict) -> UserConfig:
    return UserConfig(filters=[FilterSpec.model_validate(f) for f in filters])


def test_the_template_produces_the_expected_filters():
    entries = props(build_filters_xml(load_config(REPO_ROOT / EXAMPLE_NAME)))
    assert len(entries) == 3
    first = entries[0]
    assert first["from"].startswith("jobalerts-noreply@linkedin.com OR jobs-noreply@linkedin.com")
    assert first["label"] == "jobpilot" and first["shouldNeverSpam"] == "true"
    assert "shouldArchive" not in first  # options that are off are not written
    assert entries[2]["hasTheWord"].startswith('subject:("application received" OR')


def test_label_override_and_options():
    xml = build_filters_xml(
        cfg({"name": "a", "from": ["x@y.com"], "label": "custom",
             "options": {"skip_inbox": True, "mark_read": True, "star": True}})
    )  # fmt: skip
    (e,) = props(xml)
    assert e["label"] == "custom"
    assert e["shouldArchive"] == e["shouldMarkAsRead"] == e["shouldStar"] == "true"


def test_a_filter_without_criteria_is_refused_because_it_would_label_everything():
    with pytest.raises(FilterError, match="at least one"):
        build_filters_xml(cfg({"name": "all-mail"}))


def test_duplicate_names_and_empty_lists_are_refused():
    with pytest.raises(FilterError, match="duplicate"):
        build_filters_xml(
            cfg({"name": "a", "from": ["x@y.com"]}, {"name": "a", "from": ["z@y.com"]})
        )
    with pytest.raises(FilterError):
        build_filters_xml(UserConfig())


def test_phrases_cannot_break_out_of_the_search_expression():
    for bad in ['x" OR from:boss', "a\nb", "  "]:
        with pytest.raises(FilterError):
            build_filters_xml(cfg({"name": "n", "subject_any": [bad]}))


def test_special_characters_are_escaped_in_the_xml():
    xml = build_filters_xml(cfg({"name": "a<b>", "from": ["x@y.com"], "exclude_words": "a & b"}))
    assert "a<b>" not in xml and props(xml)[0]["doesNotHaveTheWord"] == "a & b"
