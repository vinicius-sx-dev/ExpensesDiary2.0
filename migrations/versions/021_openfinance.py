"""Bank connections through Pluggy. Additive and restartable."""

from alembic import op

from app.models import PluggyAccount, PluggyEvent, PluggyItem, PluggyRevocation, PluggyTransaction

revision = "021_openfinance"
down_revision = "020_operations"


def upgrade():
    bind = op.get_bind()
    for model in (PluggyItem, PluggyAccount, PluggyTransaction, PluggyEvent, PluggyRevocation):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Restore verified backup.")
