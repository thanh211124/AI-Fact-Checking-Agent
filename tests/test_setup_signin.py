import pytest
from dotenv import dotenv_values

from app.config import Settings
import setup_signin as cli


ID = "987-test.apps.googleusercontent.com"


def answers(monkeypatch, *responses):
    prompts = iter(responses)
    monkeypatch.setattr("builtins.input", lambda prompt: next(prompts))


def test_google_only_keeps_unrelated_secrets_and_comments(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    original = (b"\xef\xbb\xbf# comment\r\nSMTP_PASSWORD='odd$#value'\r\n"
                b"\r\nexport GOOGLE_CLIENT_ID = \"old\"  # Web\r\n"
                b"OTHER='first line\r\nGOOGLE_CLIENT_ID=ignored'\r\nFACTCHECK_MODE=demo")
    env.write_bytes(original)
    answers(monkeypatch, "c", ID, "")
    cli.configure(env)
    assert env.read_bytes() == original.replace(b'"old"', f"'{ID}'".encode())
    assert "odd$" not in capsys.readouterr().out


def test_email_only_password_round_trip(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_bytes(b"SMTP_PASSWORD='old'\r\nGOOGLE_CLIENT_ID=existing\r\n")
    secret = """ #%pa'ss\\word "$HOME" ${USER}$$'\\ """
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    monkeypatch.setattr(cli, "getpass", lambda prompt: secret)
    answers(monkeypatch, "", "c", "smtp.example.com", "", "", "send@example.com", "mailer")
    cli.configure(env)
    assert Settings(_env_file=env).smtp_password.get_secret_value() == secret
    assert b"\n" not in env.read_bytes().replace(b"\r\n", b"")
    assert dotenv_values(env)["SMTP_PORT"] == "587"
    assert dotenv_values(env)["SMTP_SECURITY"] == "starttls"
    assert dotenv_values(env)["GOOGLE_CLIENT_ID"] == "existing"
    assert "word" not in capsys.readouterr().out


def test_both_methods_with_authenticated_relay_skipped(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    answers(monkeypatch, "y", ID, "yes", "mail.example.com", "SSL", "", "a@example.com", "")
    cli.configure(env)
    assert dotenv_values(env) == {
        "GOOGLE_CLIENT_ID": ID, "SMTP_HOST": "mail.example.com", "SMTP_SECURITY": "ssl",
        "SMTP_PORT": "465", "SMTP_USERNAME": "", "SMTP_PASSWORD": "", "SMTP_FROM": "a@example.com",
    }


def test_skip_all_does_not_create_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    answers(monkeypatch, "", "")
    cli.configure(env)
    assert not env.exists()


@pytest.mark.parametrize("fields", [
    ("c", "client_secret"),
    ("c", ID, "c", "smtp.example.com", "plaintext"),
    ("c", ID, "c", "smtp.example.com", "", "65536"),
    ("c", ID, "c", "smtp.example.com", "", "", "invalid"),
    ("c", ID, "c", "smtp.example.com", "", "", "a@example.com", "mailer"),
])
def test_invalid_fields_never_partially_write(tmp_path, monkeypatch, fields):
    env = tmp_path / ".env"
    env.write_bytes(b"SMTP_PASSWORD=untouched")
    answers(monkeypatch, *fields)
    monkeypatch.setattr(cli, "getpass", lambda prompt: "")
    with pytest.raises(ValueError):
        cli.configure(env)
    assert env.read_bytes() == b"SMTP_PASSWORD=untouched"


def test_conflicting_edit_keeps_user_file_and_removes_temp(tmp_path):
    env = tmp_path / ".env"
    env.write_bytes(b"FACTCHECK_MODE=live")
    with pytest.raises(ValueError):
        cli.save(env, b"", {"GOOGLE_CLIENT_ID": ID})
    assert env.read_bytes() == b"FACTCHECK_MODE=live"
    assert list(tmp_path.iterdir()) == [env]
