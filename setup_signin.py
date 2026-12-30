"""Configure optional sign-in providers locally without sending credentials anywhere."""
from getpass import GetPassWarning, getpass
from io import StringIO
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import warnings

from dotenv import dotenv_values
from dotenv.parser import parse_stream
from email_validator import validate_email

ENV = Path(__file__).resolve().with_name(".env")


def quoted(value):
    if any(c in value for c in "\r\n\0"):
        raise ValueError("Giá trị không được chứa ký tự xuống dòng hoặc NUL.")
    # python-dotenv interpolates even in single quotes. Use its default-value
    # syntax to emit a literal dollar before a brace, without reading another key.
    escaped = value.replace("\\", "\\\\").replace("'", "\\'").replace("${", "${:-$}{")
    return "'" + escaped + "'"


def update_line(binding, value):
    """Keep blank lines, export prefixes, spacing, comments and line endings."""
    line = binding.original.string
    if binding.value is None:
        raise ValueError("Hãy thêm dấu = vào dòng cấu hình " + binding.key + ".")
    left, tail = line.split("=", 1)
    raw = tail.lstrip(" \t")
    spaces = tail[:len(tail) - len(raw)]
    match = re.match(r"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")""", raw, re.S)
    end = match.end() if match else len(binding.value)
    suffix = raw[end:]
    if suffix.startswith("#"):
        suffix = " " + suffix
    return left + "=" + spaces + quoted(value) + suffix


def edited(original, changes):
    raw = original.decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    parts = ["\ufeff"] if raw.startswith("\ufeff") else []
    remaining = dict(changes)
    for binding in parse_stream(StringIO(raw.removeprefix("\ufeff"))):
        if binding.error:
            raise ValueError(f"Lỗi cú pháp .env gần dòng {binding.original.line}.")
        key = (binding.key or "").upper()
        if key in changes:
            if key not in remaining:
                raise ValueError(f"Biến {key} xuất hiện nhiều lần trong .env.")
            parts.append(update_line(binding, remaining.pop(key)))
        else:
            parts.append(binding.original.string)
    result = "".join(parts)
    if remaining and result and not result.endswith(("\r", "\n")):
        result += newline
    result += "".join(f"{k}={quoted(v)}{newline}" for k, v in remaining.items())
    loaded = dotenv_values(stream=StringIO(result.removeprefix("\ufeff")))
    parsed = {key.upper(): val for key, val in loaded.items()}
    if any(parsed.get(k) != v for k, v in changes.items()):
        raise ValueError("Không thể lưu chính xác giá trị đã nhập.")
    return result.encode("utf-8")


def save(env, original, changes):
    content = edited(original, changes)
    target = NamedTemporaryFile(dir=env.parent, prefix=".env.signin-", delete=False)
    temp = Path(target.name)
    try:
        with target:
            target.write(content)
        if (env.read_bytes() if env.exists() else b"") != original:
            raise ValueError(".env vừa thay đổi. Hãy chạy lại để tránh ghi đè.")
        temp.replace(env)
    finally:
        temp.unlink(missing_ok=True)


def selected(label):
    while True:
        reply = input(f"Cấu hình {label}? [c/k, Enter để giữ nguyên] ").strip().lower()
        if reply in {"", "k", "không", "n", "no"}:
            return False
        if reply in {"c", "có", "y", "yes"}:
            return True
        print("Nhập c để cấu hình hoặc nhấn Enter để bỏ qua.")


def smtp():
    host = input("Máy chủ SMTP, ví dụ smtp.gmail.com: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise ValueError("Chỉ nhập tên máy chủ SMTP, không kèm giao thức hoặc cổng.")
    security = input("Kiểu kết nối starttls hoặc ssl [starttls]: ").strip().lower() or "starttls"
    if security not in {"starttls", "ssl"}:
        raise ValueError("Kiểu kết nối phải là starttls hoặc ssl.")
    default = "465" if security == "ssl" else "587"
    port = input(f"Cổng SMTP [{default}]: ").strip() or default
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("Cổng SMTP cần nằm trong khoảng 1–65535.")
    sender = input("Địa chỉ email gửi mã xác nhận: ").strip()
    try:
        sender = validate_email(sender, check_deliverability=False, allow_smtputf8=False).ascii_email
    except ValueError:
        raise ValueError("Địa chỉ email gửi mã không hợp lệ.") from None
    user = input("Tên đăng nhập SMTP (chỉ để trống nếu máy chủ không yêu cầu): ").strip()
    password = getpass("Mật khẩu ứng dụng SMTP (nhập ẩn): ") if user else ""
    if user and not password:
        raise ValueError("Thiếu mật khẩu SMTP.")
    return dict(SMTP_HOST=host, SMTP_PORT=port, SMTP_SECURITY=security, SMTP_FROM=sender,
                SMTP_USERNAME=user, SMTP_PASSWORD=password)


def configure(env):
    original = env.read_bytes() if env.exists() else b""
    changes = {}
    if selected("đăng nhập Google"):
        client = input("Client ID loại Web application (không dùng Client Secret): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client):
            raise ValueError("Client ID phải có đuôi .apps.googleusercontent.com.")
        changes["GOOGLE_CLIENT_ID"] = client
    if selected("gửi mã đăng ký qua email"):
        changes.update(smtp())
    if not changes:
        print("Giữ nguyên cấu hình hiện tại.")
        return
    save(env, original, changes)
    print("Đã lưu cấu hình vào .env. Khởi động lại backend bằng run.cmd để áp dụng.")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("Hãy chạy trực tiếp trong terminal.")
    warnings.simplefilter("error", GetPassWarning)
    try:
        configure(ENV)
    except (KeyboardInterrupt, EOFError, GetPassWarning):
        sys.exit("Đã hủy cấu hình.")
    except (OSError, UnicodeError):
        sys.exit("Không thể đọc hoặc ghi .env. Hãy kiểm tra quyền truy cập và mã hóa UTF-8.")
    except ValueError as exc:
        sys.exit(str(exc))
