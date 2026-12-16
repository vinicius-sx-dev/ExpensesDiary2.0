"""Full, dated compensations only, without deleting receipts."""

from alembic import op
import sqlalchemy as sa

revision = "018_reversals"
down_revision = "017_allocation"


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("financial_reversals"):
        op.create_table(
            "financial_reversals",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
            ),
            sa.Column("request_id", sa.String(36), nullable=False),
            sa.Column("refund_id", sa.Integer, sa.ForeignKey("purchase_refunds.id"), unique=True),
            sa.Column(
                "transfer_id", sa.Integer, sa.ForeignKey("account_transfers.id"), unique=True
            ),
            sa.Column("amount_cents", sa.BigInteger, nullable=False),
            sa.Column("on_date", sa.Date, nullable=False),
            sa.Column("created_at", sa.BigInteger, nullable=False),
            sa.Column("reason", sa.LargeBinary, nullable=False),
            sa.UniqueConstraint("user_id", "request_id"),
            sa.CheckConstraint("(refund_id IS NULL) <> (transfer_id IS NULL)"),
            sa.CheckConstraint("amount_cents > 0"),
        )
    if not any(
        i["name"] == "ix_reversals_day"
        for i in sa.inspect(op.get_bind()).get_indexes("financial_reversals")
    ):
        op.create_index("ix_reversals_day", "financial_reversals", ["user_id", "on_date", "id"])


def downgrade():
    raise RuntimeError("Restore verified backup.")
