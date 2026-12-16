"""Expand only. Run app.reconcile --repair under maintenance before cutover."""

from alembic import op
import sqlalchemy as sa

revision = "016_wallet"
down_revision = "015_transfer_import_links"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("wallet_days"):
        op.create_table(
            "wallet_days",
            sa.Column(
                "user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("on_date", sa.Date, primary_key=True),
            *(
                sa.Column(name, sa.BigInteger, nullable=False)
                for name in (
                    "cash_delta",
                    "reserve_delta",
                    "funds",
                    "events",
                    "available",
                    "reserved",
                )
            ),
        )
    if not inspector.has_table("wallet_state"):
        op.create_table(
            "wallet_state",
            sa.Column(
                "user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("version", sa.Integer, nullable=False),
        )
    if not any(
        i["name"] == "ix_contribution_goal_day"
        for i in inspector.get_indexes("finance_contributions")
    ):
        op.create_index(
            "ix_contribution_goal_day",
            "finance_contributions",
            ["user_id", "goal_id", "on_date", "id"],
        )


def downgrade():
    raise RuntimeError("Restore verified backup.")
