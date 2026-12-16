"""Index only private, explicitly labeled merchant examples. Stop writers for upgrade."""
import sqlalchemy as sa
from alembic import op
from app.crypto import unseal
from app.learning_keys import evidence_key

revision = "006_learning_evidence"
down_revision = "005_statement_receipts"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    name = "finance_entries"
    if "merchant_evidence" not in {c["name"] for c in sa.inspect(conn).get_columns(name)}:
        op.add_column(name, sa.Column("merchant_evidence", sa.String(64)))
    table = sa.Table(name, sa.MetaData(), autoload_with=conn)
    cursor = 0
    while True:
        batch = conn.execute(sa.select(table).where(
            table.c.id > cursor, table.c.protected_context.is_not(None)
        ).order_by(table.c.id).limit(250)).mappings().all()
        if not batch:
            break
        for row in batch:
            data = unseal(row["protected_context"], row["user_id"], "entry", row["request_id"])
            digest = evidence_key(row["user_id"], data)
            if digest:
                conn.execute(table.update().where(table.c.id == row["id"]).values(merchant_evidence=digest))
        cursor = batch[-1]["id"]
    index = "ix_entry_merchant_evidence"
    if index not in {i["name"] for i in sa.inspect(conn).get_indexes(name)}:
        op.create_index(index, name, ["user_id", "merchant_evidence", "kind", "category"])


def downgrade():
    raise RuntimeError("Restore a verified backup.")
