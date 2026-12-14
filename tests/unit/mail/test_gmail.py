import base64
import json

import httpx
import pytest

from jobpilot.mail.gmail import READONLY_SCOPE, GmailReader, MailError, build_query, load_token

TOKEN = {
    "client_id": "cid",
    "client_secret": "SECRET-VALUE",
    "refresh_token": "REFRESH-VALUE",
    "scopes": [READONLY_SCOPE],
}


def write(tmp_path, data):
    p = tmp_path / "token.json"
    p.write_text(json.dumps(data))
    return p


def raw(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def gmail(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def happy(req: httpx.Request) -> httpx.Response:
    url = str(req.url)
    if url.startswith("https://oauth2.googleapis.com/token"):
        return httpx.Response(200, json={"access_token": "AT", "expires_in": 3600})
    assert req.headers["authorization"] == "Bearer AT"
    if url.endswith("/messages/m1?format=raw"):
        return httpx.Response(200, json={"raw": raw("Subject: hi\n\nbody"), "internalDate": "5"})
    if "/messages?" in url:
        return httpx.Response(200, json={"messages": [{"id": "m1"}]})
    return httpx.Response(404)


def test_query_is_limited_to_the_label_and_sanitised():
    assert build_query("jobpilot", 7) == "label:jobpilot newer_than:7d"
    assert build_query("job pilot!", 3) == "label:jobpilot newer_than:3d"
    with pytest.raises(MailError):
        build_query("!!", 3)


def test_a_token_that_could_send_or_delete_mail_is_refused(tmp_path):
    for scopes in (
        [READONLY_SCOPE, "https://mail.google.com/"],
        ["https://www.googleapis.com/auth/gmail.modify"],
        [],
    ):
        with pytest.raises(MailError) as e:
            load_token(write(tmp_path, {**TOKEN, "scopes": scopes}))
        assert e.value.code == "SCOPE_TOO_BROAD"


def test_missing_or_broken_token_file_gives_clear_codes(tmp_path):
    with pytest.raises(MailError) as e:
        load_token(tmp_path / "nope.json")
    assert e.value.code == "NOT_CONNECTED"
    with pytest.raises(MailError) as e:
        load_token(write(tmp_path, {"client_id": "x"}))
    assert e.value.code == "BAD_TOKEN_FILE"


async def test_fetch_lists_then_downloads_and_decodes(tmp_path):
    async with gmail(happy) as http:
        msgs = await GmailReader(write(tmp_path, TOKEN), http).fetch("label:jobpilot", 10)
    assert [m.gmail_id for m in msgs] == ["m1"]
    assert msgs[0].raw == b"Subject: hi\n\nbody" and msgs[0].internal_date_ms == 5


async def test_only_read_endpoints_are_ever_called(tmp_path):
    seen = []

    def spy(req):
        seen.append((req.method, req.url.path))
        return happy(req)

    async with gmail(spy) as http:
        await GmailReader(write(tmp_path, TOKEN), http).fetch("label:jobpilot", 10)
    assert {m for m, _ in seen} <= {"GET", "POST"}
    assert [p for m, p in seen if m == "POST"] == ["/token"]  # POST only to refresh the token


async def test_expired_authorisation_and_rate_limits_are_reported_without_secrets(tmp_path):
    def expired(req):
        return httpx.Response(400, json={"error": "invalid_grant", "echo": "REFRESH-VALUE"})

    async with gmail(expired) as http:
        with pytest.raises(MailError) as e:
            await GmailReader(write(tmp_path, TOKEN), http).fetch("q", 1)
    assert e.value.code == "AUTH_EXPIRED"
    assert "REFRESH-VALUE" not in str(e.value) and "SECRET-VALUE" not in str(e.value)

    def limited(req):
        if "oauth2" in str(req.url):
            return httpx.Response(200, json={"access_token": "AT", "expires_in": 3600})
        return httpx.Response(429)

    async with gmail(limited) as http:
        with pytest.raises(MailError) as e:
            await GmailReader(write(tmp_path, TOKEN), http).fetch("q", 1)
    assert e.value.code == "RATE_LIMITED"


async def test_the_limit_is_respected(tmp_path):
    def many(req):
        if "oauth2" in str(req.url):
            return httpx.Response(200, json={"access_token": "AT", "expires_in": 3600})
        if "/messages?" in str(req.url):
            return httpx.Response(200, json={"messages": [{"id": f"m{i}"} for i in range(5)]})
        return httpx.Response(200, json={"raw": raw("Subject: x\n\ny"), "internalDate": "1"})

    async with gmail(many) as http:
        msgs = await GmailReader(write(tmp_path, TOKEN), http).fetch("q", 3)
    assert len(msgs) == 3
