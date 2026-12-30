from alembic import op

revision = "0002_accounts"
down_revision = "0001_runs"


def upgrade():
    op.execute("""
        CREATE TABLE factcheck.accounts (
            username text PRIMARY KEY,
            password_hash text NOT NULL,
            role text NOT NULL CHECK (role IN ('user','reviewer','admin')),
            active boolean NOT NULL DEFAULT true
        )
    """)
    op.execute("""
        CREATE TABLE factcheck.sessions (
            digest text PRIMARY KEY,
            username text NOT NULL REFERENCES factcheck.accounts(username),
            expires_at timestamptz NOT NULL DEFAULT now() + interval '8 hours'
        )
    """)
    op.execute("ALTER TABLE factcheck.runs ADD COLUMN owner_name text REFERENCES factcheck.accounts(username)")
    op.execute("CREATE INDEX runs_owner_seq ON factcheck.runs (owner_name, seq DESC)")


def downgrade():
    op.execute("ALTER TABLE factcheck.runs DROP COLUMN owner_name")
    op.execute("DROP TABLE factcheck.sessions")
    op.execute("DROP TABLE factcheck.accounts")
