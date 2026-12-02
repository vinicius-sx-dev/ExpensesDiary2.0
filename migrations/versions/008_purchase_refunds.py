"""Linked refunds preserve the original purchase and its classification."""
from alembic import op
from app.models import PurchaseRefund

revision = "008_purchase_refunds"
down_revision = "007_financial_accounts"
branch_labels = None
depends_on = None


def upgrade():
    PurchaseRefund.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup.")
