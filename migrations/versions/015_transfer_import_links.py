"""Bind verified source and destination receipts to the same economic transfer."""
from alembic import op
from app.models import TransferImportLink

revision = "015_transfer_import_links"
down_revision = "014_statement_jobs"
branch_labels = None
depends_on = None


def upgrade():
    TransferImportLink.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup to preserve receipt-to-transfer links.")
