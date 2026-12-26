"""Birth dates, guardians, news, security events and scheduled jobs. Additive and restartable."""

from alembic import op

from app.models import (
    BankConsent,
    GuardianInvite,
    GuardianLink,
    JobRun,
    NewsItem,
    SecurityEvent,
    UserProfile,
)

revision = "024_family"
down_revision = "023_planning"


def upgrade():
    bind = op.get_bind()
    for model in (UserProfile, GuardianLink, GuardianInvite, BankConsent, NewsItem, SecurityEvent, JobRun):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Restore verified backup.")
