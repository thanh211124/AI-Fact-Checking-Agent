"""Exercise provider boundaries without sending email or contacting Google."""
from unittest.mock import Mock, call, ANY

from pydantic import SecretStr
import pytest

from app import identity
from app.config import Settings


@pytest.fixture
def config(monkeypatch):
    settings = Settings(_env_file=None, smtp_host="smtp.example.com", smtp_port=587,
                        smtp_security="starttls", smtp_username="sender",
                        smtp_password="smtp-test-secret", smtp_from="sender@example.com",
                        google_client_id="12345-test.apps.googleusercontent.com")
    monkeypatch.setattr(identity, "settings", settings)
    return settings


def test_canonical_email():
    assert identity.canonical(" Reader+Test@Example.com ") == "reader+test@example.com"
    assert identity.canonical("reader@bücher.de") == "reader@xn--bcher-kva.de"
    for invalid in ("not-an-address", "Name <reader@example.com>", "a@b.com\r\nBcc:x@b.com"):
        with pytest.raises(ValueError):
            identity.canonical(invalid)


def test_disabled_providers(config):
    assert identity.email_configured()
    config.smtp_password = SecretStr("")
    assert not identity.email_configured()
    config.smtp_username = ""
    assert identity.email_configured()
    config.smtp_from = ""
    assert not identity.email_configured()
    config.google_client_id = "not-a-client-id"
    assert identity.client_id() is None


@pytest.mark.parametrize("security,port", [("starttls", 587), ("ssl", 465)])
def test_smtp_delivery(monkeypatch, config, security, port):
    config.smtp_security = security
    config.smtp_port = port
    server = Mock()
    smtp, ssl = Mock(), Mock()
    monkeypatch.setattr(identity.smtplib, "SMTP", smtp)
    monkeypatch.setattr(identity.smtplib, "SMTP_SSL", ssl)
    transport, unused = (ssl, smtp) if security == "ssl" else (smtp, ssl)
    transport.return_value.__enter__ = Mock(return_value=server)
    transport.return_value.__exit__ = Mock(return_value=False)
    identity.send_code("reader@example.com", "093714")
    unused.assert_not_called()
    assert transport.call_args.args[:2] == ("smtp.example.com", port)
    expected = [call.login("sender", "smtp-test-secret"), call.send_message(ANY)]
    if security == "starttls":
        expected.insert(0, call.starttls(context=ANY))
    else:
        assert transport.call_args.kwargs["context"].check_hostname
    assert server.method_calls == expected
    message = server.send_message.call_args.args[0]
    assert message["From"] == config.smtp_from
    assert message["To"] == "reader@example.com"
    assert "093714" in message.get_content()
    assert "smtp-test-secret" not in message.as_string()


def test_google_verification_checks_configured_audience(monkeypatch, config):
    verifier = Mock(return_value={"sub":"12345"})
    monkeypatch.setattr(identity.id_token, "verify_oauth2_token", verifier)
    result = identity.verify_google("mock.token.value", identity.client_id())
    assert result == {"sub":"12345"}
    verifier.assert_called_once_with("mock.token.value", ANY, audience=config.google_client_id)


def test_public_endpoints_require_admin_setup(monkeypatch):
    from fastapi.testclient import TestClient
    from app import auth, main, observability

    monkeypatch.setattr(observability, "DSN", None)
    monkeypatch.setattr(auth, "send_code", Mock())
    monkeypatch.setattr(auth, "verify_google", Mock())
    with TestClient(main.app, headers={"X-FactCheck": "1"}) as client:
        state = client.get("/api/v1/auth/me").json()
        assert not state["enabled"] and not state["auth_ready"]
        assert not state["email_signup"] and not state["google_client_id"]
        assert client.post("/api/v1/auth/register", json={"email":"a@example.com"}).status_code == 409
        assert client.post("/api/v1/auth/google", json={"credential":"mock.token.value"}).status_code == 409
        auth.send_code.assert_not_called()
        auth.verify_google.assert_not_called()
