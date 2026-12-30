from collections import deque
from hashlib import sha256
import re
from secrets import randbelow, token_hex, token_urlsafe
from threading import Lock
from time import monotonic
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from google.auth.exceptions import GoogleAuthError, TransportError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import text

from . import database, observability
from .identity import canonical, client_id, email_configured, send_code, settings, verify_google

router = APIRouter(prefix="/api/v1")
hasher = PasswordHasher()
dummy = hasher.hash(token_urlsafe(32))
cookie = "factcheck_session"
attempts = deque()
signup_attempts = deque()
google_attempts = deque()
lock = Lock()


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=12, max_length=128)


class NewAccount(Credentials):
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,47}$")
    role: Literal["user", "reviewer", "admin"]


class Signup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def validate_address(cls, value):
        return canonical(value)


class VerifySignup(Signup):
    code: str = Field(pattern=r"^[0-9]{6}$")
    password: SecretStr = Field(min_length=12, max_length=128)


class GoogleCredential(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credential: SecretStr = Field(min_length=1, max_length=8192)


class Access(BaseModel):
    enabled: bool
    username: str | None = None
    email: str | None = None
    auth_ready: bool = False
    email_signup: bool = False
    google_client_id: str | None = None
    role: Literal["user", "reviewer", "admin"] | None = None

    @property
    def scope(self):
        return None if self.role == "admin" else self.username


def engine():
    return database.engine_for(observability.DSN.get_secret_value())


def digest(token):
    return sha256(token.encode()).hexdigest()


def check_origin(request: Request):
    if request.method not in {"GET", "HEAD"} and (
        request.headers.get("x-factcheck") != "1" or
        request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")
    ):
        raise HTTPException(403, "Yêu cầu không hợp lệ.")


def access(request: Request) -> Access:
    if not observability.DSN:
        return Access(enabled=False)
    with engine().connect() as conn:
        if not conn.scalar(text("SELECT to_regclass('factcheck.accounts') IS NOT NULL")):
            return Access(enabled=False)
        if not conn.scalar(text("SELECT EXISTS(SELECT 1 FROM factcheck.accounts WHERE role='admin')")):
            return Access(enabled=False)
        check_origin(request)
        ready = conn.scalar(text("SELECT to_regclass('factcheck.email_codes') IS NOT NULL"))
        state = Access(enabled=True, auth_ready=ready, email_signup=ready and email_configured(),
                       google_client_id=client_id() if ready else None)
        token = request.cookies.get(cookie)
        if token:
            # Support existing username-only databases until the migration runs.
            email = "a.email" if ready else "NULL"
            row = conn.execute(text(f"""
                SELECT a.username, a.role, {email} AS email FROM factcheck.sessions s
                JOIN factcheck.accounts a USING (username)
                WHERE s.digest=:digest AND s.expires_at>now() AND a.active
            """), {"digest": digest(token)}).mappings().first()
            if row:
                return state.model_copy(update=dict(row))
    return state


def require(user: Access = Depends(access)):
    if user.enabled and not user.username:
        raise HTTPException(401, "Vui lòng đăng nhập lại.")
    return user


def admin(user: Access = Depends(require)):
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên được phép.")
    return user


@router.get("/auth/me")
def me(response: Response, user: Access = Depends(access)):
    response.headers["Cache-Control"] = "no-store"
    return user


def limit(request, bucket):
    # Per-client guard for the local, single-worker app. Don't trust arbitrary
    # forwarded headers. A global cap also bounds memory per minute.
    client = request.client.host if request.client else "unknown"
    with lock:
        now = monotonic()
        while bucket and bucket[0][0] < now - 60:
            bucket.popleft()
        if len(bucket) >= 300 or sum(host == client for _, host in bucket) >= 15:
            raise HTTPException(429, "Vui lòng thử lại sau một phút.")
        bucket.append((now, client))


def issue_session(conn, request, response, state, username, role, email):
    token = token_urlsafe(32)
    conn.execute(text("DELETE FROM factcheck.sessions WHERE expires_at<=now() OR digest=:old"),
                 {"old": digest(request.cookies.get(cookie, ""))})
    conn.execute(text("INSERT INTO factcheck.sessions(digest,username) VALUES (:key,:name)"),
                 {"key": digest(token), "name": username})
    response.set_cookie(cookie, token, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", max_age=28800)
    response.headers["Cache-Control"] = "no-store"
    return state.model_copy(update={"username": username, "role": role, "email": email})


@router.post("/auth/login")
def login(data: Credentials, request: Request, response: Response, state: Access = Depends(access)):
    if not state.enabled:
        raise HTTPException(409, "Chưa thiết lập Admin.")
    limit(request, attempts)
    name = data.username.strip()
    by_email = state.auth_ready and "@" in name
    if by_email:
        try:
            name = canonical(name)
        except ValueError:
            raise HTTPException(422, "Địa chỉ email không hợp lệ.") from None
    elif not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,47}", name):
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
    column = "lower(email)" if by_email else "username"
    email = "email" if state.auth_ready else "NULL"
    with engine().begin() as conn:
        row = conn.execute(text(f"""
            SELECT username, role, password_hash, {email} AS email FROM factcheck.accounts
            WHERE {column}=:name AND active AND password_hash IS NOT NULL FOR SHARE
        """), {"name": name}).first()
        try:
            hasher.verify(row.password_hash if row else dummy, data.password.get_secret_value())
        except VerificationError:
            raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.") from None
        if not row:
            raise HTTPException(401, "Tài khoản không hợp lệ.")
        return issue_session(conn, request, response, state, row.username, row.role, row.email)


def public_access(state: Access = Depends(access)):
    if not state.enabled:
        raise HTTPException(409, "Chưa thiết lập Admin.")
    if not state.auth_ready:
        raise HTTPException(503, "Quản trị viên cần cập nhật cơ sở dữ liệu để bật đăng ký.")
    return state


def email_access(state: Access = Depends(public_access)):
    if not state.email_signup:
        raise HTTPException(503, "Chưa cấu hình dịch vụ xác nhận email.")
    return state


@router.post("/auth/register")
def register(data: Signup, request: Request, state: Access = Depends(email_access)):
    limit(request, signup_attempts)
    code = f"{randbelow(1_000_000):06d}"
    params = {"email": data.email, "digest": hasher.hash(code)}
    with engine().begin() as conn:
        conn.execute(text("DELETE FROM factcheck.email_codes WHERE expires_at<=now()"))
        # Reserve the email before SMTP. Concurrent requests cannot bypass cooldown.
        reserved = conn.scalar(text("""
            INSERT INTO factcheck.email_codes AS existing (email,digest,expires_at,sent_at)
            SELECT :email, :digest, now()+interval '10 minutes', now()
            WHERE NOT EXISTS (SELECT 1 FROM factcheck.accounts WHERE lower(email)=:email)
            ON CONFLICT (email) DO UPDATE SET digest=excluded.digest, sent_at=excluded.sent_at,
                expires_at=excluded.expires_at, failures=0
            WHERE existing.sent_at <= now()-interval '60 seconds'
            RETURNING email
        """), params)
    if reserved:
        try:
            send_code(data.email, code)
        except (OSError, ValueError):
            with engine().begin() as conn:
                conn.execute(text("DELETE FROM factcheck.email_codes "
                                  "WHERE email=:email AND digest=:digest"), params)
            raise HTTPException(503, "Gửi mã xác nhận thất bại. Vui lòng thử lại.") from None
    # Avoid disclosing whether this address is already registered.
    return {"ok": True}


@router.post("/auth/verify")
def verify_email(data: VerifySignup, request: Request, response: Response,
                 state: Access = Depends(email_access)):
    params = {"email": data.email}
    with engine().begin() as conn:
        stored = conn.scalar(text("""
            SELECT digest FROM factcheck.email_codes
            WHERE email=:email AND expires_at>now() AND failures<5 FOR UPDATE
        """), params)
        if stored:
            try:
                hasher.verify(stored, data.code)
            except VerificationError:
                conn.execute(text("UPDATE factcheck.email_codes SET failures=failures+1 "
                                  "WHERE email=:email"), params)
            else:
                conn.execute(text("DELETE FROM factcheck.email_codes WHERE email=:email"), params)
                username = conn.scalar(text("""
                    INSERT INTO factcheck.accounts(username, email, password_hash, role)
                    VALUES (:name, :email, :password, 'user')
                    ON CONFLICT DO NOTHING RETURNING username
                """), {"name": "user-" + token_hex(12), "email": data.email,
                       "password": hasher.hash(data.password.get_secret_value())})
                if username:
                    return issue_session(conn, request, response, state, username, "user", data.email)
    # Raise after commit so failed attempts and consumed codes stay recorded.
    raise HTTPException(400, "Mã không hợp lệ hoặc đã hết hạn. Vui lòng kiểm tra lại hoặc yêu cầu mã mới.")


@router.post("/auth/google")
def google(data: GoogleCredential, request: Request, response: Response,
           state: Access = Depends(public_access)):
    if not state.google_client_id:
        raise HTTPException(503, "Chưa cấu hình đăng nhập Google.")
    limit(request, google_attempts)
    try:
        claims = verify_google(data.credential.get_secret_value(), state.google_client_id)
        subject = claims["sub"]
        if not isinstance(subject, str) or not re.fullmatch(r"[\x21-\x7e]{1,255}", subject):
            raise ValueError
        email = canonical(claims["email"])
        if claims.get("email_verified") is not True:
            raise ValueError
        if not email.endswith("@gmail.com") and not claims.get("hd"):
            # Google is not authoritative for non-Gmail, non-Workspace addresses.
            raise ValueError
    except (TransportError, OSError):
        raise HTTPException(503, "Chưa kết nối được Google. Vui lòng thử lại.") from None
    except (GoogleAuthError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(401, "Không xác minh được tài khoản Google. Hãy dùng Gmail hoặc Google Workspace.") from None

    with engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO factcheck.accounts(username, email, google_sub, role)
            VALUES (:name, :email, :sub, 'user') ON CONFLICT DO NOTHING
        """), {"name": "user-" + token_hex(12), "email": email, "sub": subject})
        # A verified email alone never links a Google account to an existing login.
        row = conn.execute(text("""
            SELECT username, email, active FROM factcheck.accounts
            WHERE google_sub=:sub FOR SHARE
        """), {"sub": subject}).first()
        if not row or email != row.email:
            raise HTTPException(409, "Email đã liên kết với tài khoản khác hoặc đã thay đổi. Hãy dùng cách đăng nhập ban đầu.")
        if not row.active:
            raise HTTPException(401, "Tài khoản đã bị khóa.")
        return issue_session(conn, request, response, state, row.username, "user", row.email)


@router.post("/auth/logout")
def logout(request: Request, response: Response, state: Access = Depends(access)):
    if state.enabled:
        with engine().begin() as conn:
            conn.execute(text("DELETE FROM factcheck.sessions WHERE digest=:key"),
                         {"key": digest(request.cookies.get(cookie, ""))})
    response.delete_cookie(cookie)
    return {"ok": True}


@router.get("/admin/accounts")
def accounts(user: Access = Depends(admin)):
    fields = "username, role, active" + (", email" if user.auth_ready else "")
    with engine().connect() as conn:
        return [{key: value for key, value in row.items() if value is not None}
                for row in conn.execute(text(
                    f"SELECT {fields} FROM factcheck.accounts ORDER BY username")).mappings()]


@router.post("/admin/accounts", status_code=201)
def create(data: NewAccount, user: Access = Depends(admin)):
    password_hash = hasher.hash(data.password.get_secret_value())
    with engine().begin() as conn:
        created = conn.scalar(text("""
            INSERT INTO factcheck.accounts(username, password_hash, role)
            VALUES (:name, :password, :role) ON CONFLICT DO NOTHING RETURNING username
        """), {"name": data.username, "password": password_hash, "role": data.role})
        if not created:
            raise HTTPException(409, "Tên đăng nhập đã tồn tại.")
    return {"username": created}


@router.put("/admin/accounts/{username}/active")
def activate(username: str, active: bool, user: Access = Depends(admin)):
    if username == user.username:
        raise HTTPException(409, "Không thể tự khóa tài khoản.")
    with engine().begin() as conn:
        updated = conn.scalar(text("""
            UPDATE factcheck.accounts SET active=:active WHERE username=:name RETURNING username
        """), {"active": active, "name": username})
        if not updated:
            raise HTTPException(404, "Không tìm thấy tài khoản.")
        conn.execute(text("DELETE FROM factcheck.sessions WHERE username=:name"), {"name": username})
    return {"active": active}
