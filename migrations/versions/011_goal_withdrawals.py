"""Add auditable reserve withdrawals without modifying legacy contributions."""
from alembic import op
from app.models import GoalWithdrawal

revision = "011_goal_withdrawals"
down_revision = "010_external_receipts"
branch_labels = None
depends_on = None


def upgrade():
    GoalWithdrawal.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup to preserve the withdrawal ledger.")
