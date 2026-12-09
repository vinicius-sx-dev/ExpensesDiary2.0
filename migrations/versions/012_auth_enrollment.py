"""Add expiring enrollment and purpose-bound recovery challenges."""
from alembic import op
from app.models import PasswordReset, PendingRegistration

revision = "012_auth_enrollment"
down_revision = "011_goal_withdrawals"
branch_labels = None
depends_on = None


def upgrade():
    for model in (PendingRegistration, PasswordReset):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup to preserve account recovery state.")
