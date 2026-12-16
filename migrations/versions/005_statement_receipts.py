"""Retain opaque line receipts when an encrypted preview expires."""
import sqlalchemy as sa
from alembic import op

revision = "005_statement_receipts"
down_revision = "004_advisor"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "statement_receipts",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("line_index", sa.Integer(), primary_key=True),
    )


def downgrade():
    raise RuntimeError("Restore a verified backup to preserve line receipts.")
