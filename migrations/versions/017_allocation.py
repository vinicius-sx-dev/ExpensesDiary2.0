"""NULL allocation means no evidence of the source in pre-V4 data."""

from alembic import op
import sqlalchemy as sa

revision = "017_allocation"
down_revision = "016_wallet"


def upgrade():
    for name in ("finance_contributions", "finance_goal_withdrawals"):
        inspector = sa.inspect(op.get_bind())
        columns = {c["name"] for c in inspector.get_columns(name)}
        if "account_id" not in columns:
            op.add_column(name, sa.Column("account_id", sa.Integer, nullable=True))
        if "allocation" not in columns:
            op.add_column(name, sa.Column("allocation", sa.String(20), nullable=True))
        if not any(
            fk["constrained_columns"] == ["account_id"] for fk in inspector.get_foreign_keys(name)
        ):
            with op.batch_alter_table(name) as batch:
                batch.create_foreign_key(
                    "fk_" + name + "_account", "financial_accounts", ["account_id"], ["id"]
                )


def downgrade():
    raise RuntimeError("Restore verified backup.")
