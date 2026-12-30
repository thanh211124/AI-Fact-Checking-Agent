"""Integration tests against isolated temporary clusters, never the configured server."""
from collections import deque
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
from unittest.mock import Mock

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
import pytest
from pydantic import SecretStr
import sqlalchemy as sa

from app import database, observability as obs
from setup_postgres import KEY, ROOT, local_url, setup, snapshot

pytestmark = pytest.mark.skipif(not os.getenv("TEST_PG_BIN"), reason="Set TEST_PG_BIN to PostgreSQL bin")


@contextmanager
def local_postgres(tmp_path, monkeypatch):
    binaries = Path(os.environ["TEST_PG_BIN"])
    cluster = tmp_path / "pg"
    password = secrets.token_hex(16)
    pwfile = tmp_path / "pw"
    pwfile.write_text(password, encoding="ascii")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    def invoke(name, *args):
        subprocess.run([binaries / name, *args], check=True, timeout=60)

    invoke("initdb", "-D", cluster, "-U", "postgres", "-E", "UTF8", "--locale=C",
           "-A", "scram-sha-256", f"--pwfile={pwfile}")
    pwfile.unlink()
    invoke("pg_ctl", "-D", cluster, "-l", tmp_path / "pg.log", "-o",
           f"-h 127.0.0.1 -p {port}", "-w", "start")
    monkeypatch.setattr(obs, "DSN", None)
    try:
        with monkeypatch.context() as admin:
            admin.setenv("PGPASSWORD", password)
            invoke("createdb", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres",
                   "-w", "ai_fact_checking")
        env = tmp_path / ".env"
        env.write_text("FACTCHECK_MODE=demo\nFACTCHECK_POSTGRES_DSN=\n")
        source = tmp_path / "runs.sqlite3"
        monkeypatch.setattr(obs, "DB", source)
        yield password, env, source, port
    finally:
        if obs.DSN:
            database.engine_for(obs.DSN.get_secret_value()).dispose()
        invoke("pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop")


def test_postgres(tmp_path, monkeypatch):
    with local_postgres(tmp_path, monkeypatch) as (password, env, source, port):
        item = obs.ClaimEval(verdict="true", citation_check="valid", sources=1,
                             citations=1, cited_hosts=1)
        example = obs.Run(mode="live", evals=[item])
        example.finish()
        if os.getenv("TEST_IMPORT_HISTORY"):
            source = Path(os.environ["TEST_IMPORT_HISTORY"]).resolve()
        rows = snapshot(source)
        assert setup(password, env, source, port) == len(rows)
        values = dotenv_values(env)
        assert values["FACTCHECK_MODE"] == "demo"
        assert password not in env.read_text()
        monkeypatch.setattr(obs, "DSN", SecretStr(values[KEY]))
        assert [r.id for r in obs.recent_runs()] == [r[0] for r in reversed(rows)]
        if source != obs.DB:
            example.finish()
        obs.review(example.id, ["false"])
        setup(password, env, source, port)
        assert obs.recent_runs()[0].evals[0].expected == "false"
        for _ in range(101):
            obs.Run(mode="demo").finish()
        assert len(obs.recent_runs()) == 100
        assert setup(password, env, source, port) == 100
        assert obs.review(example.id, ["true"]) is None
        assert snapshot(source) == rows
        verify_accounts(monkeypatch, password, env, source, port)
        print("Verified rows:", len(rows))


def verify_accounts(monkeypatch, password, env, source, port):
    from fastapi.testclient import TestClient
    from app import main, auth

    monkeypatch.setattr(main.settings, "factcheck_mode", "demo")
    def client():
        return TestClient(main.app, headers={"X-FactCheck": "1"})

    root, user, reviewer = client(), client(), client()
    api = "/api/v1"
    history = api + "/runs"
    login = api + "/auth/login"
    accounts = api + "/admin/accounts"
    check = api + "/check"
    assert root.get(history).status_code == 200
    assert root.get(accounts).status_code == 403
    secret = secrets.token_urlsafe(22)
    setup(password, env, source, port, first_admin=auth.hasher.hash(secret))
    assert root.get(history).status_code == 401
    assert root.post(check, json={"text":"demo"}).status_code == 401
    credentials = {"username":"admin", "password":secret}
    assert TestClient(main.app).post(login, json=credentials).status_code == 403
    assert root.post(login, json={**credentials,"password":secret+"a"}).status_code == 401
    assert root.post(login, json=credentials).status_code == 200
    assert root.get(accounts).json() == [{"username":"admin","role":"admin","active":True}]
    assert root.put(accounts+"/admin/active?active=false").status_code == 409
    for name, session in (("user",user),("reviewer",reviewer)):
        fields = {"username":name,"password":secret}
        assert root.post(accounts,json={**fields,"role":name}).status_code == 201
        assert session.post(login,json=fields).status_code == 200
        assert session.get(accounts).status_code == 403
        assert session.get(history).json()["runs"] == []
    run_id = user.post(check,json={"text":"demo"}).json()["run"]["id"]
    assert len(user.get(history).json()["runs"]) == 1
    assert reviewer.get(history).json()["runs"] == []
    assert root.get(history).json()["runs"][0]["id"] == run_id
    path = history+"/"+run_id+"/evals"
    assert user.put(path,json=[]).status_code == 403
    assert reviewer.put(path,json=[]).status_code == 404
    example = obs.Run(mode="live", evals=[obs.ClaimEval(
        verdict="true", citation_check="valid", sources=1, citations=1, cited_hosts=1)])
    example._owner = "reviewer"
    example.finish()
    assert reviewer.put(history+"/"+example.id+"/evals",json=["true"]).status_code == 200
    assert root.put(accounts+"/user/active?active=false").status_code == 200
    assert user.get(history).status_code == 401
    assert reviewer.post(api+"/auth/logout").status_code == 200
    assert reviewer.get(history).status_code == 401


AUTH = "/api/v1/auth"
ACCOUNTS = "/api/v1/admin/accounts"
CLIENT_ID = "12345-test.apps.googleusercontent.com"


@pytest.fixture
def signup(tmp_path, monkeypatch):
    """Only database calls are real. No provider contacts or API keys are needed."""
    from fastapi.testclient import TestClient
    from app import auth, main

    monkeypatch.setattr(main.settings, "factcheck_mode", "demo")
    monkeypatch.setattr(auth.settings, "smtp_from", "signup@example.com")
    monkeypatch.setattr(auth.settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(auth.settings, "smtp_username", "")
    monkeypatch.setattr(auth.settings, "smtp_password", SecretStr(""))
    monkeypatch.setattr(auth.settings, "smtp_port", 587)
    monkeypatch.setattr(auth.settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(auth, "send_code", Mock())
    monkeypatch.setattr(auth, "verify_google", Mock())
    for name in ("attempts", "signup_attempts", "google_attempts"):
        monkeypatch.setattr(auth, name, deque())
    with local_postgres(tmp_path, monkeypatch) as args:
        secret = secrets.token_urlsafe(22)
        setup(*args, first_admin=auth.hasher.hash(secret))
        monkeypatch.setattr(obs, "DSN", SecretStr(dotenv_values(args[1])[KEY]))
        with TestClient(main.app, headers={"X-FactCheck": "1"}) as client:
            yield client, {"username": "admin", "password": secret}, args


def fake_check(monkeypatch):
    from app import main
    from app.background import Background, Grounding
    from app.agent import ContextExplanation, Plan
    from app.config import Settings
    from app.evidence import EvidenceReview

    quote = "Hà Nội là thủ đô của Việt Nam."
    weather = "Khí hậu tại địa phương A mang tính chất nhiệt đới gió mùa."

    def tavily(self, action, **kwargs):
        if kwargs.get("purpose") == "background":
            return [{"url":"https://weather.example/a", "title":"Khí hậu", "content":weather}]
        if "tuyết" in kwargs.get("query",""):
            return []
        if action == "extract":
            return [{"raw_content": quote}]
        if "Tô Lâm" in kwargs["query"]:
            return [{"url":"https://www.facebook.com/test", "title":"Bình chọn",
                     "content":"Tô Lâm và danh sách ứng viên bạo chúa của năm"}]
        if any(s in kwargs["query"] for s in ("Hoàng Sa", "Việt Nam Cộng Hòa")) or kwargs.get("purpose") != "event":
            return []
        return [{"url": "https://example.net/document", "title": "Tài liệu minh họa",
                 "content": quote + " Nội dung thô cần bỏ qua."}]

    def generate(self, prompt, data, schema):
        if schema is Plan and "tuyết" in data:
            return Plan(claims=[dict(text=data, kind="fact", sensitive=False, background_query="khí hậu A")])
        if schema is Background:
            return schema(points=[dict(id=1, sentence=1, explanation=weather)], limitation="Cần dữ liệu trạm.")
        if schema is Grounding:
            return schema(supported=True, same_subject=True, scope_respected=True)
        if isinstance(data, dict) and "tuyết" in data.get("claim",""):
            if schema is EvidenceReview:
                return schema(assessments=[dict(id=1, stance="context", basis="unclear", origin="", quote="")],
                              unresolved_conflict=False, opinion=False, attribution_only=False)
            return schema(verdict="insufficient_evidence", confidence="low", explanation="Cần dữ liệu trạm.")
        if schema is ContextExplanation:
            return schema(explanation="Cần xem xét bối cảnh lịch sử và phạm vi của từng tư liệu.")
        if schema is Plan:
            return Plan(claims=[dict(text=quote, kind="fact", sensitive=False)])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=1, stance="supports", basis="independent",
                                            origin="archive", quote=quote)],
                          unresolved_conflict=False, opinion=False, attribution_only=False)
        return schema(verdict="true", confidence="medium", supporting=[1],
                      assessment="Thông tin về thủ đô phù hợp với tài liệu.",
                      explanation="Tài liệu nêu rõ tên thủ đô là Hà Nội [1].")

    monkeypatch.setattr(main, "settings", Settings(_env_file=None, factcheck_mode="live",
                                                  tavily_api_key="test", llm_api_key="test"))
    monkeypatch.setattr(main.Providers, "tavily", tavily)
    monkeypatch.setattr(main.Providers, "generate", generate)


def test_private_reports(signup, monkeypatch):
    client, admin, _ = signup
    fake_check(monkeypatch)
    assert client.post(AUTH + "/login", json=admin).is_success
    reader = {**admin, "username": "reader"}
    assert client.post(ACCOUNTS, json={**reader, "role":"user"}).is_success
    client.post(AUTH + "/logout")
    assert client.post(AUTH + "/login", json=reader).is_success
    path = "/api/v1/runs"
    for kind, original in [("text", "Kiểm tra giúp tôi thủ đô Việt Nam."),
                           ("url", "https://example.com/story?id=123")]:
        report = client.post("/api/v1/check", json={kind:original}).json()
        result = client.get(path)
        run = result.json()["runs"][0]
        record = run["record"]
        assert record["original"] == original and record["kind"] == kind
        saved = record["findings"][0]
        for key in ("claim", "assessment", "explanation", "references", "verdict"):
            assert saved[key] == report["findings"][0][key]
        assert saved["references"][0]["url"] == "https://example.net/document"
        assert "Nội dung thô" not in result.text
    client.post(AUTH + "/logout")
    assert client.post(AUTH + "/login", json=admin).is_success
    assert all(row["record"] is None for row in client.get(path).json()["runs"])
    grade = client.put(path + "/" + run["id"] + "/evals", json=["true"])
    assert grade.json()["record"] is None
    client.post(AUTH + "/logout")
    assert client.post(AUTH + "/login", json=reader).is_success
    updated = client.get(path).json()["runs"][0]
    assert updated["record"] == record and updated["evals"][0]["expected"] == "true"


def test_existing_admin_upgrade(signup):
    from app import auth

    client, admin, args = signup
    password, env, source, port = args
    # Reproduce an existing installation with the original account schema.
    superuser = sa.create_engine(local_url("postgres", password, port))
    try:
        with superuser.begin() as conn:
            config = Config()
            config.set_main_option("script_location", str(ROOT / "migrations"))
            config.attributes["connection"] = conn
            command.downgrade(config, "0002_accounts")
    finally:
        superuser.dispose()
    assert client.post(AUTH + "/login", json=admin).status_code == 200
    assert client.get(AUTH + "/me").json()["auth_ready"] is False
    assert client.post(AUTH + "/register", json={"email":"test@example.com"}).status_code == 503
    auth.send_code.assert_not_called()
    setup(password, env, source, port)
    assert client.get(AUTH + "/me").json()["role"] == "admin"
    assert client.get(AUTH + "/me").json()["auth_ready"] is True
    assert client.post(AUTH + "/login", json=admin).status_code == 200
    with auth.engine().connect() as conn:
        for column in ("email", "google_sub", "role", "password_hash"):
            assert not conn.scalar(sa.text(
                "SELECT has_column_privilege(current_user, 'factcheck.accounts', :name, 'UPDATE')"
            ), {"name": column})


def test_email_signup(signup):
    from app import auth

    client, admin, args = signup
    email = "reader@example.com"
    secret = secrets.token_urlsafe(22)
    profile = client.get(AUTH + "/me").json()
    assert profile["email_signup"] and profile["google_client_id"] == CLIENT_ID
    register = AUTH + "/register"
    verify = AUTH + "/verify"
    login = AUTH + "/login"
    assert client.post(register, json={"email": email, "role": "admin"}).status_code == 422
    assert client.post(register, json={"email": "invalid"}).status_code == 422
    assert client.post(register, headers={"Sec-Fetch-Site":"cross-site"},
                       json={"email": email}).status_code == 403
    auth.send_code.assert_not_called()
    send = client.post(register, json={"email": email.upper()})
    assert send.status_code == 200
    assert client.post(register, json={"email": email}).json() == send.json()
    auth.send_code.assert_called_once()
    recipient, code = auth.send_code.call_args.args
    assert recipient == email and len(code) == 6 and code.isdigit()
    assert code not in send.text
    with auth.engine().connect() as conn:
        stored = conn.scalar(sa.text("SELECT digest FROM factcheck.email_codes"))
        assert stored and stored != code
        assert not conn.scalar(sa.text("SELECT count(*) FROM factcheck.accounts WHERE email IS NOT NULL"))
    assert client.post(login, json={"username": email, "password": secret}).status_code == 401
    payload = {"email": email, "password": secret, "code": code}
    for bad in ({"role": "admin"}, {"password": "short"}):
        result = client.post(verify, json={**payload, **bad})
        assert result.status_code == 422
        assert secret not in result.text and code not in result.text
    created = client.post(verify, json=payload)
    assert created.status_code == 200
    profile = created.json()
    assert profile["email"] == email and profile["role"] == "user"
    assert secret not in created.text and "password_hash" not in created.text
    assert "httponly" in created.headers["set-cookie"].lower()
    assert client.get(ACCOUNTS).status_code == 403
    assert client.post(AUTH + "/logout").status_code == 200
    assert client.post(verify, json=payload).status_code == 400
    assert client.post(register, json={"email": email}).json() == send.json()
    auth.send_code.assert_called_once()
    setup(*args)
    assert client.post(login, json={"username": email.upper(), "password": secret}).status_code == 200
    assert client.get(AUTH + "/me").json()["username"] == profile["username"]
    client.post(AUTH + "/logout")
    auth.verify_google.return_value = {"email": email, "email_verified": True,
                                       "hd": "example.com", "sub": "123456789"}
    assert client.post(AUTH + "/google", json={"credential": "mock.token.value"}).status_code == 409
    assert client.post(login, json=admin).status_code == 200
    accounts = client.get(ACCOUNTS).json()
    assert any(row.get("email") == email for row in accounts)
    assert all("password_hash" not in row and "google_sub" not in row for row in accounts)


def test_email_expiry_and_invalid_codes(signup, monkeypatch):
    from app import auth

    client, _, _ = signup
    register = AUTH + "/register"
    verify = AUTH + "/verify"
    secret = secrets.token_urlsafe(22)
    email = "expired@example.com"
    assert client.post(register, json={"email": email}).status_code == 200
    code = auth.send_code.call_args.args[1]
    with auth.engine().begin() as conn:
        conn.execute(sa.text("UPDATE factcheck.email_codes SET expires_at=now()-interval '1 minute'"))
    assert client.post(verify, json={"email":email, "code":code, "password":secret}).status_code == 400
    email = "invalid@example.com"
    assert client.post(register, json={"email": email}).status_code == 200
    code = auth.send_code.call_args.args[1]
    wrong = "000000" if code != "000000" else "111111"
    for value in [wrong] * 5 + [code]:
        assert client.post(verify, json={"email":email, "code":value, "password":secret}).status_code == 400
    assert client.get("/api/v1/runs").status_code == 401
    auth.send_code.side_effect = OSError("Test SMTP diagnostic")
    error = client.post(register, json={"email":"undelivered@example.com"})
    assert error.status_code == 503 and "Test SMTP diagnostic" not in error.text
    auth.send_code.side_effect = None
    auth.send_code.reset_mock()
    assert client.post(register, json={"email":"undelivered@example.com"}).status_code == 200
    auth.send_code.assert_called_once()
    monkeypatch.setattr(auth.settings, "smtp_host", "")
    assert not client.get(AUTH + "/me").json()["email_signup"]
    assert client.post(register, json={"email": "closed@example.com"}).status_code == 503


def test_google_signup(signup, monkeypatch):
    from app import auth

    client, admin, args = signup
    endpoint = AUTH + "/google"
    data = {"credential": "mock.token.value"}
    claims = {"email": "reader@gmail.com", "email_verified": True, "sub": "123456789"}
    assert client.post(endpoint, json={**data, "role":"admin"}).status_code == 422
    assert client.post(endpoint, headers={"Sec-Fetch-Site":"cross-site"}, json=data).status_code == 403
    auth.verify_google.assert_not_called()
    auth.verify_google.side_effect = ValueError("Test provider diagnostic")
    result = client.post(endpoint, json=data)
    assert result.status_code == 401 and "Test provider diagnostic" not in result.text
    auth.verify_google.side_effect = None
    for invalid in ({"email_verified":False}, {"sub":""}, {"email":"third-party@example.com"}):
        auth.verify_google.return_value = {**claims, **invalid}
        assert client.post(endpoint, json=data).status_code == 401
    auth.verify_google.return_value = claims
    response = client.post(endpoint, json=data)
    auth.verify_google.assert_called_with(data["credential"], CLIENT_ID)
    assert response.status_code == 200
    profile = response.json()
    assert profile["role"] == "user" and profile["email"] == claims["email"]
    assert "google_sub" not in profile and "password_hash" not in profile
    assert client.get(ACCOUNTS).status_code == 403
    assert client.post(AUTH + "/logout").status_code == 200
    assert client.post(AUTH + "/login", json={"username": claims["email"],
                                             "password":admin["password"]}).status_code == 401
    assert client.post(AUTH + "/register", json={"email": claims["email"]}).status_code == 200
    auth.send_code.assert_not_called()
    auth.verify_google.return_value = {**claims, "sub": "987654321"}
    assert client.post(endpoint, json=data).status_code == 409
    auth.verify_google.return_value = {**claims, "email": "other@gmail.com"}
    assert client.post(endpoint, json=data).status_code == 409
    setup(*args)
    auth.verify_google.return_value = claims
    assert client.post(endpoint, json=data).json()["username"] == profile["username"]
    client.post(AUTH + "/logout")
    assert client.post(AUTH + "/login", json=admin).status_code == 200
    assert client.put(f"{ACCOUNTS}/{profile['username']}/active?active=false").status_code == 200
    client.post(AUTH + "/logout")
    assert client.post(endpoint, json=data).status_code == 401
    monkeypatch.setattr(auth.settings, "google_client_id", "")
    assert client.post(endpoint, json=data).status_code == 503


@pytest.mark.skipif(not os.getenv("TEST_BROWSER"), reason="Set TEST_BROWSER=chrome after frontend build")
def test_signin_ui(signup, tmp_path, monkeypatch):
    from threading import Thread
    from playwright.sync_api import sync_playwright, expect
    import uvicorn
    from app import auth, main

    _, admin, _ = signup
    fake_check(monkeypatch)
    auth.verify_google.return_value = {
        "email": "sample@gmail.com", "email_verified": True, "sub": "12345678"
    }
    # Run only the local app. Simulate Google's library callback and email delivery.
    google_stub = """
        window.google = {accounts:{id:{
          initialize(config) { this.finish = config.callback },
          renderButton(container) {
            const button = document.createElement('button')
            button.innerText = 'Google test'
            button.onclick = () => this.finish({credential:'test-token'})
            container.replaceChildren(button)
          }
        }}}
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(main.app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=os.environ["TEST_BROWSER"])
                page = browser.new_page(viewport={"width": 1366, "height": 820})
                page.set_default_timeout(5000)
                page.route("https://accounts.google.com/**", lambda r: r.fulfill(
                    content_type="application/javascript", body=google_stub))
                page.goto(f"http://127.0.0.1:{port}/")
                form = page.locator(".signin-form")
                submit = form.locator(".primary")
                logout = page.get_by_role("button", name="Đăng xuất")
                page.locator(".switch button").click()
                form.locator("[name=email]").fill("reader@example.com")
                submit.click()
                code = form.locator("[name=code]")
                code.wait_for()
                code.fill(auth.send_code.call_args.args[1])
                password = secrets.token_urlsafe(22)
                form.locator("[name=password]").fill(password)
                submit.click()
                expect(page.locator(".profile")).to_contain_text("reader@example.com")
                expect(page.locator(".pages button")).to_have_count(2)
                page.locator("textarea:visible").fill("Thủ đô Việt Nam là Hà Nội.")
                page.locator(".composer:visible footer button").click()
                expect(page.locator(".answer-lead")).to_contain_text("Thông tin về thủ đô")
                logout.click()
                page.set_viewport_size({"width": 375, "height": 812})
                form.locator("[name=username]").fill("reader@example.com")
                form.locator("[name=password]").fill(password)
                submit.click()
                page.get_by_role("button", name="Lịch sử").click()
                page.get_by_role("searchbox").fill("thu do")
                row = page.locator(".run")
                expect(row).to_have_count(1)
                expect(row.locator("summary")).to_contain_text("Thủ đô Việt Nam là Hà Nội.")
                row.locator("summary").click()
                expect(row.locator(".answer-lead")).to_contain_text("Thông tin về thủ đô")
                expect(row.locator(".inline-ref")).to_have_attribute("href","https://example.net/document")
                expect(row.locator("blockquote q")).to_contain_text("Hà Nội là thủ đô")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.get_by_role("searchbox").fill("không khớp")
                expect(row).to_have_count(0)
                page.locator(".pages button").first.click()
                page.locator("textarea:visible").fill("Bác Hồ ra đi tìm đường cứu nước năm 1920.")
                page.locator(".composer:visible footer button").click()
                expect(page.locator(".finding .answer-lead")).to_contain_text("1911")
                expect(page.locator(".finding .verdict")).to_have_text("Sai")
                expect(page.locator(".finding")).to_contain_text("Tours")
                expect(page.locator(".finding .cited blockquote")).to_have_count(2)
                expect(page.locator(".finding .source-details")).to_have_count(0)
                page.locator("textarea:visible").fill(
                    "Bản đồ thế giới có đường lưỡi bò.\nKhông có đất nước Việt Nam trên bản đồ vì bị Trung Quốc đóng chiếm.")
                page.locator(".composer:visible footer button").click()
                expect(page.locator(".finding")).to_have_count(2)
                expect(page.locator(".finding").first).to_contain_text("nhà xuất bản")
                expect(page.locator(".finding").last).to_contain_text("quốc gia độc lập")
                expect(page.locator(".finding").last.locator(".cited blockquote")).to_have_count(2)
                page.locator("textarea:visible").fill("Địa phương A chưa bao giờ có tuyết.")
                page.locator(".composer:visible footer button").click()
                expect(page.locator(".finding .cited h3")).to_have_text("Nguồn giải thích bối cảnh")
                expect(page.locator(".finding .inline-ref")).to_have_attribute("href","https://weather.example/a")
                page.get_by_role("button", name="Lịch sử").click()
                row.first.locator("summary").click()
                expect(row.first.locator(".cited q")).to_contain_text("nhiệt đới gió mùa")
                page.locator(".pages button").first.click()
                page.locator("textarea:visible").fill("1+1=2\n1+ 1 = 3\nCơn mưa ngang qua của SOOBIN")
                page.locator(".composer:visible footer button").click()
                expect(page.locator(".finding .verdict")).to_have_text(["Đúng","Sai","Sai"])
                expect(page.locator(".finding").first).not_to_contain_text("Chưa có trích dẫn")
                expect(page.locator(".finding").last).to_contain_text("Sơn Tùng M-TP")
                for claim, lead, count in [
                    ("Tô Lâm phản cuốc", "không đưa ra căn cứ", 4),
                    ("Việt Nam Cộng Hòa mới là chính quyền Việt Nam hiện nay", "không phải là chính quyền", 4),
                    ("Hoàng Sa, Trường Sa là của Trung Quốc", "Việt Nam khẳng định", 5),
                    ("Bác Hồ là kẻ phản động của nước VIệt Nam", "giành độc lập", 2),
                ]:
                    page.locator(".pages button").first.click()
                    page.locator("textarea:visible").fill(claim)
                    page.locator(".composer:visible footer button").click()
                    expect(page.locator(".finding .answer-lead")).to_contain_text(lead)
                    expect(page.locator(".finding .context-sections a")).to_have_count(count)
                    if "phản cuốc" in claim:
                        expect(page.locator(".finding .answer-question")).to_contain_text(claim)
                        expect(page.locator(".finding")).not_to_contain_text("bạo chúa")
                        expect(page.locator(".finding .cited")).to_have_count(0)
                    page.get_by_role("button", name="Lịch sử").click()
                    row.first.locator("summary").click()
                    expect(row.first.locator(".answer-lead")).to_contain_text(lead)
                    expect(row.first.locator(".context-sections a")).to_have_count(count)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                logout.click()
                page.locator(".google button").click()
                expect(page.locator(".profile")).to_contain_text("sample@gmail.com")
                page.locator(".examples button").first.click()
                assert page.locator("textarea:visible").input_value()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                logout.click()
                form.locator("[name=username]").fill(admin["username"])
                form.locator("[name=password]").fill(admin["password"])
                submit.click()
                page.locator(".pages button").last.click()
                expect(page.locator(".person")).to_have_count(3)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
