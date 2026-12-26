"""Bills, expected income and anonymous app failures. Additive and restartable."""

from alembic import op

from app.models import ClientError, PlannedItem, PlannedSettlement

revision = "023_planning"
down_revision = "022_device_sessions"


def upgrade():
    bind = op.get_bind()
    for model in (PlannedItem, PlannedSettlement, ClientError):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Restore verified backup.")
