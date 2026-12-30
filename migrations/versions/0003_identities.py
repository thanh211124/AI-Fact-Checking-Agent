"""Add verified email and Google sign-in without changing existing logins."""

import sqlalchemy as sa
from alembic import op

revision = "0003_identities"
down_revision = "0002_accounts"


def upgrade():
    op.execute("""
        ALTER TABLE factcheck.accounts
            ADD COLUMN email text,
            ADD COLUMN google_sub text UNIQUE,
            ALTER COLUMN password_hash DROP NOT NULL,
            ADD CONSTRAINT account_login_method CHECK (
                (google_sub IS NULL AND password_hash IS NOT NULL) OR
                (google_sub IS NOT NULL AND email IS NOT NULL AND password_hash IS NULL)
            ),
            ADD CONSTRAINT public_account_role CHECK (email IS NULL OR role = 'user')
    """)
    op.execute("CREATE UNIQUE INDEX accounts_email ON factcheck.accounts (lower(email))")
    op.execute("""
        CREATE TABLE factcheck.email_codes (
            email text PRIMARY KEY,
            digest text NOT NULL,
            expires_at timestamptz NOT NULL,
            sent_at timestamptz NOT NULL,
            failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0)
        )
    """)
    op.execute("CREATE INDEX email_codes_expiration ON factcheck.email_codes (expires_at)")


def downgrade():
    # The old schema cannot identify email users or authenticate Google users.
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM factcheck.accounts WHERE email IS NOT NULL)"
    )):
        raise RuntimeError("Cannot remove sign-in methods while email or Google accounts exist.")
    op.execute("DROP TABLE factcheck.email_codes")
    op.execute("""
        ALTER TABLE factcheck.accounts
            DROP CONSTRAINT account_login_method,
            DROP CONSTRAINT public_account_role,
            DROP COLUMN google_sub,
            DROP COLUMN email,
            ALTER COLUMN password_hash SET NOT NULL
    """)
