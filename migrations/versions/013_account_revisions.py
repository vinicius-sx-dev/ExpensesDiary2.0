"""Version account changes and add tenant/date indexes to movement tables."""
import sqlalchemy as sa
from alembic import op
from app.models import AccountRevision

revision = "013_account_revisions"
down_revision = "012_auth_enrollment"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("financial_accounts")}
    if "version" not in columns:
        op.add_column("financial_accounts", sa.Column("version", sa.Integer(), nullable=False, server_default="0"))
    if "archived" not in columns:
        op.add_column("financial_accounts", sa.Column("archived", sa.Boolean(), nullable=False, server_default="0"))
    AccountRevision.__table__.create(bind, checkfirst=True)
    for table in ("finance_entries", "finance_contributions", "account_transfers", "purchase_refunds", "finance_goal_withdrawals"):
        name = f"ix_{table}_tenant_date"
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes(table)}
        if name not in indexes:
            op.create_index(name, table, ["user_id", "on_date", "id"])


def downgrade():
    raise RuntimeError("Restore a verified backup to retain coherent account revisions.")
