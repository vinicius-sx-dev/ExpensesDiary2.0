"""Add explicit accounts and atomic transfers. NULL entry account is the legacy wallet."""
import sqlalchemy as sa
from alembic import op
from app.models import AccountTransfer, FinancialAccount

revision = "007_financial_accounts"
down_revision = "006_learning_evidence"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    FinancialAccount.__table__.create(conn, checkfirst=True)
    AccountTransfer.__table__.create(conn, checkfirst=True)
    if "account_id" not in {c["name"] for c in sa.inspect(conn).get_columns("finance_entries")}:
        constraints = (sa.CheckConstraint("amount_cents > 0", name="ck_entry_positive_amount"),) if conn.dialect.name == "sqlite" else ()
        with op.batch_alter_table("finance_entries", table_args=constraints) as batch:
            batch.add_column(sa.Column("account_id", sa.Integer()))
            batch.create_foreign_key("fk_entry_financial_account", "financial_accounts", ["account_id"], ["id"])
            batch.create_index("ix_finance_entries_account_id", ["account_id"])


def downgrade():
    raise RuntimeError("Restore a verified backup.")
