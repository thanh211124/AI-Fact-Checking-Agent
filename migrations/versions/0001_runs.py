from alembic import op
import sqlalchemy as sa

revision = "0001_runs"
down_revision = None


def upgrade():
    op.create_table("runs",
        sa.Column("seq", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("id", sa.Text, nullable=False, unique=True),
        sa.Column("data", sa.Text, nullable=False),
        schema="factcheck")


def downgrade():
    op.drop_table("runs", schema="factcheck")
