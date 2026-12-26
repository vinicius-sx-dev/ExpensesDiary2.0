"""Longer device sessions, tolerant refresh and a readable device list. Additive."""

import sqlalchemy as sa
from alembic import op

revision = "022_device_sessions"
down_revision = "021_openfinance"
COLUMNS = (
    sa.Column("previous_hash", sa.String(64), nullable=True),
    sa.Column("rotation", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    sa.Column("created_at", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("last_used_at", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("device_label", sa.String(60), nullable=False, server_default=""),
)


def upgrade():
    # MySQL commits each DDL, so a restarted upgrade skips the columns already added.
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("login_sessions")}
    for column in COLUMNS:
        if column.name not in existing:
            op.add_column("login_sessions", column.copy() if hasattr(column, "copy") else column)
    # Sessions were always created 30 days before their end.
    op.execute("UPDATE login_sessions SET created_at = expires_at - 2592000, last_used_at = expires_at - 2592000 WHERE created_at = 0")


def downgrade():
    raise RuntimeError("Restore verified backup.")
