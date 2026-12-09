"""Persist encrypted, short-lived originals for explicit OCR jobs."""
from alembic import op
from app.models import StatementJob

revision = "014_statement_jobs"
down_revision = "013_account_revisions"
branch_labels = None
depends_on = None


def upgrade():
    StatementJob.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup after draining and expiring queued originals.")
