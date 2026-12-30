"""Email and Google Identity Services integrations for public sign-in."""
from email.message import EmailMessage
from functools import partial
import re
import smtplib
import ssl

from email_validator import validate_email
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token

from .config import Settings

settings = Settings()


def canonical(address: str) -> str:
    # The local login identifier is case-insensitive. Avoid display names and
    # unsupported SMTPUTF8 addresses; international domains use ASCII IDNA.
    value = validate_email(address.strip(), check_deliverability=False, allow_smtputf8=False)
    return value.ascii_email.lower()


def email_configured() -> bool:
    if not settings.smtp_host.strip() or not 1 <= settings.smtp_port <= 65535:
        return False
    try:
        canonical(settings.smtp_from)
    except ValueError:
        return False
    # A trusted relay can omit both fields, but never silently ignore one.
    return bool(settings.smtp_username) == bool(settings.smtp_password)


def client_id() -> str | None:
    value = settings.google_client_id.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com", value):
        return value
    return None


def send_code(address: str, code: str):
    message = EmailMessage()
    message["From"] = canonical(settings.smtp_from)
    message["To"] = address
    message["Subject"] = "Mã xác nhận đăng ký Fact Check"
    message.set_content(
        f"Mã xác nhận của bạn là {code}. Mã có hiệu lực trong 10 phút.\n"
        "Vui lòng giữ bí mật mã này. Nếu bạn không đăng ký, hãy bỏ qua thư này."
    )
    context = ssl.create_default_context()
    host, port = settings.smtp_host.strip(), settings.smtp_port
    implicit = settings.smtp_security == "ssl"
    transport = (smtplib.SMTP_SSL(host, port, timeout=10, context=context)
                 if implicit else smtplib.SMTP(host, port, timeout=10))
    with transport as server:
        if not implicit:
            server.starttls(context=context)
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        server.send_message(message)


def verify_google(credential: str, audience: str):
    # Let google-auth validate the signature, expiry, issuer and audience.
    return id_token.verify_oauth2_token(
        credential, partial(GoogleRequest(), timeout=8), audience=audience
    )
