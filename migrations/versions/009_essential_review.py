"""Explicitly confirmed discretionary spending is distinguishable from unknown."""
import sqlalchemy as sa
from alembic import op

revision = "009_essential_review"
down_revision = "008_purchase_refunds"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    if "essential_reviewed" not in {c["name"] for c in sa.inspect(conn).get_columns("finance_entries")}:
        op.add_column("finance_entries", sa.Column("essential_reviewed", sa.Boolean(), nullable=False, server_default=sa.false()))
    conn.execute(sa.text("UPDATE finance_entries SET essential_reviewed = true WHERE essential = true"))


def downgrade():
    raise RuntimeError("Restore a verified backup.")
