"""One pending privacy action per owner. Deletion markers are independent of user rows."""

from alembic import op
import sqlalchemy as sa

revision = "019_privacy"
down_revision = "018_reversals"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("privacy_challenges"):
        op.create_table(
            "privacy_challenges",
            sa.Column(
                "user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("id", sa.String(64), unique=True, nullable=False),
            sa.Column("session_id", sa.String(64), nullable=False),
            sa.Column("purpose", sa.String(12), nullable=False),
            sa.Column("target", sa.LargeBinary, nullable=False),
            sa.Column("code_hash", sa.String(64), nullable=False),
            sa.Column("attempts", sa.Integer, nullable=False),
            sa.Column("expires_at", sa.BigInteger, nullable=False),
        )
    if not inspector.has_table("erasure_log"):
        op.create_table(
            "erasure_log",
            sa.Column("marker", sa.String(64), primary_key=True),
            sa.Column("occurred_at", sa.BigInteger, nullable=False),
        )


def downgrade():
    raise RuntimeError("Restore verified backup and reapply erasure journal.")
