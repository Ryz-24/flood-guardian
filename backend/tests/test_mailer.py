"""Tests for send_email. The offline tests replace Google with a fake inside the test only,
so nothing is sent. The live test sends ONE real email to the team address itself."""
import base64
import email

import pytest

from app import config
from app.actions import mailer
from app.actions.mailer import _build_message, _plain_text, _recipients, send_email
from app.tools.common import ToolError

HTML = "<h2>تنبيه تجريبي</h2><p>TEST &amp; check</p><ul><li>one</li><li>two</li></ul>"
SETTINGS = {"EMAIL_FROM": "team@example.com", "GMAIL_CLIENT_ID": "id", "GMAIL_CLIENT_SECRET": "secret",
            "GMAIL_REFRESH_TOKEN": "refresh"}


@pytest.fixture
def fake_google(monkeypatch):
    """Stands in for Google: answers the token request and the send request, and remembers them."""
    calls = []

    def fake_http_json(method, url, **kwargs):
        calls.append((url, kwargs))
        if url == mailer.TOKEN_URL:
            return {"access_token": "test-access-token", "expires_in": 3600}
        if url == mailer.SEND_URL:
            return {"id": "test-gmail-id"}
        raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr(mailer, "http_json", fake_http_json)
    monkeypatch.setattr(mailer.config, "get", lambda name, default="": SETTINGS.get(name, default))
    monkeypatch.setattr(mailer, "_token", {"value": "", "expires": 0.0})
    return calls


def test_recipients_are_checked():
    assert _recipients("a@b.co") == ["a@b.co"]
    for bad in ["", "not-an-email", "a@b", "a@b.co\nBcc: x@y.co", ["a@b.co"] * 6]:
        with pytest.raises(mailer.ToolError):
            _recipients(bad)


def test_plain_text_version_is_readable():
    assert _plain_text(HTML) == "تنبيه تجريبي\nTEST & check\none\ntwo"


def test_message_has_text_html_and_attachment(tmp_path):
    pdf = tmp_path / "briefing.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    msg = _build_message("team@example.com", ["a@b.co"], "Test", HTML, [pdf])
    assert "Flash-Flood Trip Guardian" in msg["From"] and msg["To"] == "a@b.co"
    kinds = [part.get_content_type() for part in msg.walk()]
    assert "text/plain" in kinds and "text/html" in kinds and "application/pdf" in kinds
    with pytest.raises(mailer.ToolError):
        _build_message("team@example.com", ["a@b.co"], "two\nlines", HTML, [])
    with pytest.raises(mailer.ToolError):
        _build_message("team@example.com", ["a@b.co"], "Test", HTML, [tmp_path / "missing.pdf"])


def test_send_email_gets_a_token_then_sends_the_whole_message(fake_google):
    r = send_email("a@b.co", "Test subject", HTML)
    assert r["ok"] is True, r
    assert r["data"]["to"] == ["a@b.co"] and r["data"]["gmail_id"] == "test-gmail-id"
    (token_url, token_call), (send_url, send_call) = fake_google
    assert token_url == mailer.TOKEN_URL and token_call["data"]["grant_type"] == "refresh_token"
    assert send_call["headers"]["Authorization"] == "Bearer test-access-token"
    assert send_call["retries"] == 0                                  # a send is never repeated automatically
    sent = email.message_from_bytes(base64.urlsafe_b64decode(send_call["json"]["raw"]))
    assert sent["Subject"] == "Test subject" and sent["To"] == "a@b.co"

    send_email("a@b.co", "Second", HTML)                              # the access token is reused
    assert [url for url, _ in fake_google].count(mailer.TOKEN_URL) == 1


def test_missing_settings_or_expired_permission_give_ok_false(fake_google, monkeypatch):
    monkeypatch.setattr(mailer.config, "get", lambda name, default="": {"EMAIL_FROM": "t@example.com"}.get(name, default))
    r = send_email("a@b.co", "Test", HTML)
    assert r["ok"] is False and "GMAIL_REFRESH_TOKEN" in r["error"]

    def expired(method, url, **kwargs):
        raise ToolError('HTTP 400: {"error": "invalid_grant"}')
    monkeypatch.setattr(mailer.config, "get", lambda name, default="": SETTINGS.get(name, default))
    monkeypatch.setattr(mailer, "http_json", expired)
    r = send_email("a@b.co", "Test", HTML)
    assert r["ok"] is False and "gmail_authorize.py" in r["error"]


@pytest.mark.live
def test_real_email_to_the_team_address(tmp_path):
    team = config.get("EMAIL_FROM")
    if not team:
        pytest.skip("EMAIL_FROM is empty in .env")
    note = tmp_path / "test-attachment.txt"
    note.write_text("Flood-Guardian test attachment.", encoding="utf-8")
    r = send_email(team, "Flood-Guardian: test email (اختبار)", HTML, [note])
    assert r["ok"] is True, r
    print(f"\nsent to the team address, gmail id {r['data']['gmail_id']}")
