"""Opaque account-scoped structured statement identifiers."""
from alembic import op
from app.models import ExternalStatementReceipt

revision = "010_external_receipts"
down_revision = "009_essential_review"
branch_labels = None
depends_on = None


def upgrade():
    ExternalStatementReceipt.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup.")
