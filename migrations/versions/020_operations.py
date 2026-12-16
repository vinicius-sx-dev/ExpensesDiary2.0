"""Store operational pulses separately from protected ledger audit rows."""

import sqlalchemy as sa
from alembic import op

revision = "020_operations"
down_revision = "019_privacy"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("worker_pulse"):
        op.create_table(
            "worker_pulse",
            sa.Column("instance", sa.String(32), primary_key=True),
            sa.Column("seen_at", sa.BigInteger, nullable=False),
        )
    if not inspector.has_table("wallet_audit"):
        op.create_table(
            "wallet_audit",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
            ),
            sa.Column("entity", sa.String(40), nullable=False),
            sa.Column("record_id", sa.Integer, nullable=False),
            sa.Column("occurred_at", sa.BigInteger, nullable=False),
            sa.Column("action", sa.String(12), nullable=False),
            sa.Column("protected_data", sa.LargeBinary, nullable=False),
        )
    for table, column in (("wallet_audit", "user_id"), ("worker_pulse", "seen_at")):
        name = f"ix_{table}_{column}"
        if not any(idx["name"] == name for idx in inspector.get_indexes(table)):
            op.create_index(name, table, [column])


def downgrade():
    raise RuntimeError("Restore verified backup.")
