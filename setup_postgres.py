"""Set up or upgrade PostgreSQL. Run with the backend stopped and use --admin only once."""
from contextlib import closing
from getpass import getpass
from pathlib import Path
import secrets
import socket
import sqlite3
import sys

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
import sqlalchemy as sa

from app import database
from app.observability import DB, Run

ROOT = Path(__file__).resolve().parent
KEY = "FACTCHECK_POSTGRES_DSN"


def local_url(username, password, port=5432):
    return sa.URL.create("postgresql+psycopg", username, password,
                         "127.0.0.1", port, "ai_fact_checking")


def snapshot(path):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id, data FROM runs ORDER BY rowid").fetchall()
    for key, data in rows:
        if Run.model_validate_json(data).id != key:
            raise ValueError("ID SQLite không khớp.")
    return rows


def migrate(conn, rows, password, configured):
    exists = conn.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname='factcheck_app'"))
    if exists and not configured:
        raise ValueError("Role factcheck_app đã tồn tại. Dừng để tránh đổi mật khẩu đang dùng.")
    if not exists:
        raw = conn.connection.driver_connection
        verifier = raw.pgconn.encrypt_password(password.encode(), b"factcheck_app", b"scram-sha-256")
        conn.exec_driver_sql("CREATE ROLE factcheck_app LOGIN PASSWORD '" +
                             verifier.decode("ascii") + "'")
    if conn.scalar(sa.text("SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication "
                           "OR rolbypassrls FROM pg_roles WHERE rolname='factcheck_app'")):
        raise ValueError("Role ứng dụng có quyền quản trị.")
    conn.exec_driver_sql("GRANT CONNECT ON DATABASE ai_fact_checking TO factcheck_app")
    conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS factcheck AUTHORIZATION postgres")
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["connection"] = conn
    command.upgrade(cfg, "head")
    conn.exec_driver_sql("GRANT SELECT,INSERT,UPDATE(active) ON factcheck.accounts TO factcheck_app")
    conn.exec_driver_sql("GRANT SELECT,INSERT,DELETE ON factcheck.sessions TO factcheck_app")
    conn.exec_driver_sql("GRANT SELECT,INSERT,UPDATE,DELETE ON factcheck.email_codes TO factcheck_app")
    conn.exec_driver_sql("GRANT USAGE ON SCHEMA factcheck TO factcheck_app")
    conn.exec_driver_sql("GRANT SELECT,INSERT,UPDATE,DELETE ON factcheck.runs TO factcheck_app")
    conn.exec_driver_sql("GRANT USAGE ON SEQUENCE factcheck.runs_seq_seq TO factcheck_app")
    database.import_history(conn, rows)


def setup(admin_password, env, source, port=5432, first_admin=None):
    pending = env.with_name(".env.pg-pending")
    original = env.read_bytes() if env.exists() else b""
    old = dotenv_values(env, interpolate=False).get(KEY)
    if pending.exists() and not old:
        old = pending.read_text(encoding="utf-8").strip()
    url = sa.make_url(old) if old else local_url("factcheck_app", secrets.token_urlsafe(32), port)
    if not url.password or url != local_url("factcheck_app", url.password, port):
        raise ValueError("Cấu hình PostgreSQL không khớp máy cục bộ.")
    app = database.engine_for(url)
    if old:
        with app.connect() as check:
            check.execute(sa.text("SELECT 1"))
    # Once switched, re-running upgrades must not resurrect expired SQLite rows.
    rows = [] if old else snapshot(source)
    admin = sa.create_engine(local_url("postgres", admin_password, port),
                             hide_parameters=True, connect_args={"connect_timeout": 5})
    dsn = url.render_as_string(hide_password=False)
    try:
        with admin.begin() as conn:
            migrate(conn, rows, url.password, bool(old))
            if first_admin:
                if conn.scalar(sa.text("SELECT EXISTS(SELECT 1 FROM factcheck.accounts WHERE role='admin')")):
                    raise ValueError("Admin đã tồn tại. Đăng nhập để quản lý tài khoản.")
                conn.execute(sa.text("INSERT INTO factcheck.accounts(username,password_hash,role) "
                                     "VALUES ('admin',:hash,'admin')"), {"hash": first_admin})
            if not old:
                with pending.open("x", encoding="utf-8") as f:
                    f.write(dsn)
    finally:
        admin.dispose()
    with app.connect() as check:
        count = check.scalar(sa.select(sa.func.count()).select_from(database.runs))
        if count < len(rows):
            raise ValueError("Thiếu lịch sử sau khi chuyển.")
    if not dotenv_values(env, interpolate=False).get(KEY):
        updated = env.with_name(".env.pg-new")
        lines = original.decode("utf-8").splitlines(keepends=True)
        with updated.open("x", encoding="utf-8", newline="") as f:
            for line in lines:
                if line.partition("=")[0].strip() != KEY:
                    f.write(line)
            f.write(f"\n{KEY}={dsn}\n")
        if (env.read_bytes() if env.exists() else b"") != original:
            raise ValueError(".env đã thay đổi trong quá trình cài đặt.")
        updated.replace(env)
    pending.unlink(missing_ok=True)
    return count


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("Cần chạy trực tiếp trong terminal.")
    print("Dừng backend trước khi chuyển. PostgreSQL 127.0.0.1:5432 / ai_fact_checking")
    try:
        first_admin = None
        if "--admin" in sys.argv:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", 8000)) == 0:
                    sys.exit("Dừng backend cổng 8000 bằng Ctrl+C trước khi tạo Admin.")
            from app.auth import hasher
            password = getpass("Mật khẩu mới cho admin ứng dụng (12–128 ký tự): ")
            if not 12 <= len(password) <= 128 or password != getpass("Nhập lại mật khẩu admin: "):
                sys.exit("Mật khẩu không khớp hoặc độ dài không hợp lệ.")
            first_admin = hasher.hash(password)
            del password
        total = setup(getpass("Mật khẩu postgres (nhập ẩn): "), ROOT / ".env", DB,
                      first_admin=first_admin)
    except ValueError as exc:
        sys.exit(str(exc))
    except sa.exc.SQLAlchemyError as exc:
        code = getattr(getattr(exc, "orig", None), "sqlstate", None)
        sys.exit(f"Lỗi PostgreSQL ({code or type(exc).__name__}). Kiểm tra database, tài khoản và mật khẩu.")
    print(f"Đã kết nối bằng factcheck_app. PostgreSQL có {total} lượt. Chạy lại run.cmd.")
