import time
from datetime import date

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.crypto import protected_field, seal, unseal
from app.db import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class UserProfile(Base):
    """Age and what it implies. The birth date stays encrypted."""

    __tablename__ = "user_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # True from a registration under 18; the date decides when it stops being true.
    minor: Mapped[bool] = mapped_column(default=False)
    # When an account without a guardian is erased. None while there is an authorization.
    purge_at: Mapped[int | None] = mapped_column(BigInteger, index=True)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "profile", self.user_id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "profile", self.user_id)


class GuardianLink(Base):
    """The authorization of one adult for one minor, with its evidence."""

    __tablename__ = "guardian_links"
    __table_args__ = (UniqueConstraint("minor_id"), CheckConstraint("guardian_id <> minor_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    guardian_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    minor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    paused: Mapped[bool] = mapped_column(default=False)
    bank_allowed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[int] = mapped_column(BigInteger)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary(length=1024 * 1024))

    @property
    def data(self):
        return unseal(self.protected_data, self.minor_id, "guardian", self.id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.minor_id, "guardian", self.id)


class GuardianInvite(Base):
    """Waits for the adult who owns this e-mail to sign in and decide."""

    __tablename__ = "guardian_invites"
    minor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    protected_email: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[int] = mapped_column(BigInteger)


class BankConsent(Base):
    """Who opened a bank connection, so that it is not lost if the app closes at the bank."""

    __tablename__ = "bank_consents"
    reference: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    accepted_at: Mapped[int] = mapped_column(BigInteger)


class NewsItem(Base):
    __tablename__ = "news_items"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(240))
    url: Mapped[str] = mapped_column(String(400))
    section: Mapped[str] = mapped_column(String(20))
    score: Mapped[int]
    published_at: Mapped[int] = mapped_column(BigInteger, index=True)


class SecurityEvent(Base):
    """Suspicious behaviour per hour and origin. The address is stored only as a keyed hash."""

    __tablename__ = "security_events"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(64))
    hint: Mapped[str] = mapped_column(String(40))
    hour: Mapped[int] = mapped_column(BigInteger, index=True)
    times: Mapped[int] = mapped_column(BigInteger)
    blocked_until: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    alert: Mapped[bool] = mapped_column(default=False)
    notified: Mapped[bool] = mapped_column(default=False)


class JobRun(Base):
    """Last run of each scheduled job. The row is also the lock between two schedulers."""

    __tablename__ = "job_runs"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    started_at: Mapped[int] = mapped_column(BigInteger, default=0)
    finished_at: Mapped[int] = mapped_column(BigInteger, default=0)
    error: Mapped[str] = mapped_column(String(60), default="")
    notified: Mapped[bool] = mapped_column(default=False)


class PendingRegistration(Base):
    __tablename__ = "pending_registrations"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    challenge_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    code_hash: Mapped[str | None] = mapped_column(String(64))
    challenge_expires_at: Mapped[int | None] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0)


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    device_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    consumed: Mapped[bool] = mapped_column(default=False)


class LoginChallenge(Base):
    __tablename__ = "login_challenges"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    device_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0)
    consumed: Mapped[bool] = mapped_column(default=False)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_hash: Mapped[str] = mapped_column(String(64))
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    revoked: Mapped[bool] = mapped_column(default=False)
    # A lost answer must not log the owner out: the replaced token still works until the
    # app proves, by using the newer access token, that it received the newer pair.
    previous_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    rotation: Mapped[int] = mapped_column(default=0, server_default="0")
    confirmed: Mapped[bool] = mapped_column(default=False, server_default="0")
    created_at: Mapped[int] = mapped_column(BigInteger, default=lambda: int(time.time()), server_default="0")
    last_used_at: Mapped[int] = mapped_column(BigInteger, default=lambda: int(time.time()), server_default="0")
    device_label: Mapped[str] = mapped_column(String(60), default="", server_default="")


class RateBucket(Base):
    __tablename__ = "rate_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class Entry(Base):
    __tablename__ = "finance_entries"
    __table_args__ = (
        Index("ix_entry_merchant_evidence", "user_id", "merchant_evidence", "kind", "category"),
        CheckConstraint("amount_cents > 0"),
        UniqueConstraint("user_id", "request_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(60))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    on_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(240), default="")
    essential_reviewed: Mapped[bool] = mapped_column(default=False)
    essential: Mapped[bool] = mapped_column(default=False)
    payment_method: Mapped[str] = mapped_column(String(20))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"), index=True)
    merchant_evidence: Mapped[str | None] = mapped_column(String(64))
    protected_context: Mapped[bytes | None] = mapped_column(LargeBinary)

    @property
    def context(self):
        return unseal(self.protected_context, self.user_id, "entry", self.request_id) if self.protected_context else {}

    @context.setter
    def context(self, value):
        from app.learning_keys import evidence_key

        self.merchant_evidence = evidence_key(self.user_id, value or {})
        self.protected_context = seal(value, self.user_id, "entry", self.request_id) if value else None



class Budget(Base):
    __tablename__ = "finance_budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "month", "category"),
        CheckConstraint("limit_cents > 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    month: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(60))
    limit_cents: Mapped[int] = mapped_column(BigInteger)


class Goal(Base):
    __tablename__ = "finance_goals"
    __table_args__ = (CheckConstraint("target_cents > 0"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Legacy columns retain only inert sentinels for a restartable additive migration.
    legacy_title: Mapped[str] = mapped_column("title", String(100), default="")
    legacy_motivation: Mapped[str] = mapped_column("motivation", String(240), default="")
    legacy_target: Mapped[int] = mapped_column("target_cents", BigInteger, default=1)
    legacy_deadline: Mapped[date] = mapped_column("deadline", Date, default=date(2000, 1, 1))
    crypto_id: Mapped[str] = mapped_column(String(36))
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)
    title = protected_field("title", "")
    motivation = protected_field("motivation", "")
    target_cents = protected_field("target_cents", 0)
    deadline = protected_field("deadline", as_date=True)
    planned_monthly_cents = protected_field("planned_monthly_cents", 0)
    contribution_day = protected_field("contribution_day", 1)


class Contribution(Base):
    __tablename__ = "finance_contributions"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id"),
        CheckConstraint("amount_cents > 0"),
    )
    account_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"))
    allocation: Mapped[str | None] = mapped_column(String(20))

    @property
    def allocation_status(self):
        return self.allocation or "legacy_unallocated"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("finance_goals.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[str] = mapped_column(String(36))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    on_date: Mapped[date] = mapped_column(Date)


class GoalWithdrawal(Base):
    __tablename__ = "finance_goal_withdrawals"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id"),
        CheckConstraint("amount_cents > 0"),
        Index("ix_withdrawal_tenant_goal_day", "user_id", "goal_id", "on_date"),
    )
    account_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"))
    allocation: Mapped[str | None] = mapped_column(String(20))

    @property
    def allocation_status(self):
        return self.allocation or "legacy_unallocated"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("finance_goals.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[str] = mapped_column(String(36))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    on_date: Mapped[date] = mapped_column(Date)


class WeeklyReport(Base):
    __tablename__ = "finance_reports"
    __table_args__ = (UniqueConstraint("user_id", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    week_start: Mapped[date] = mapped_column(Date)
    legacy_data: Mapped[dict] = mapped_column("data", JSON, default=dict)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary(length=1024 * 1024))

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "report", self.week_start)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "report", self.week_start)


class StatementImport(Base):
    __tablename__ = "statement_imports"
    __table_args__ = (UniqueConstraint("user_id", "fingerprint"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    payload: Mapped[bytes] = mapped_column(LargeBinary(length=1024 * 1024))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    status: Mapped[str] = mapped_column(String(12))
    imported_count: Mapped[int] = mapped_column(default=0)


class StatementJob(Base):
    __tablename__ = "statement_jobs"
    __table_args__ = (UniqueConstraint("user_id", "fingerprint"),
                      Index("ix_statement_job_queue", "status", "lease_until", "expires_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    format: Mapped[str] = mapped_column(String(8))
    payload: Mapped[bytes] = mapped_column(LargeBinary(length=8 * 1024 * 1024))
    status: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    lease_until: Mapped[int] = mapped_column(BigInteger, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(32))
    attempts: Mapped[int] = mapped_column(default=0)
    preview_id: Mapped[str | None] = mapped_column(String(36))
    error_code: Mapped[str | None] = mapped_column(String(32))


class StatementReceipt(Base):
    __tablename__ = "statement_receipts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    line_index: Mapped[int] = mapped_column(primary_key=True)


class ImportLease(Base):
    __tablename__ = "import_leases"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[int] = mapped_column(BigInteger)


class PluggyReceipt(Base):
    """Opaque transaction deduplication survives edits/deletion of ledger entries."""
    __tablename__ = "pluggy_receipts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)


class AdvisorSettings(Base):
    __tablename__ = "advisor_settings"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "preferences", self.user_id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "preferences", self.user_id)


class Advice(Base):
    __tablename__ = "advisor_history"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[int] = mapped_column(BigInteger, index=True)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary(length=1024 * 1024))

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "advice", self.id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "advice", self.id)


class PushDevice(Base):
    __tablename__ = "advisor_devices"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("login_sessions.id", ondelete="CASCADE"), index=True)
    protected_token: Mapped[bytes] = mapped_column(LargeBinary)


class Notification(Base):
    __tablename__ = "advisor_notifications"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    due_at: Mapped[int] = mapped_column(BigInteger, index=True)
    sent_at: Mapped[int | None] = mapped_column(BigInteger, index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending")
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "notification", self.id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "notification", self.id)


class PlannedItem(Base):
    """A bill or an expected income. Name, amount and dates stay encrypted."""

    __tablename__ = "planned_items"
    __table_args__ = (UniqueConstraint("user_id", "request_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "planned", self.request_id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "planned", self.request_id)


class PlannedSettlement(Base):
    """What the owner said about one due date. Without a row, the ledger decides."""

    __tablename__ = "planned_settlements"
    __table_args__ = (UniqueConstraint("item_id", "due_on"),
                      CheckConstraint("status IN ('paid', 'skipped', 'open')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("planned_items.id", ondelete="CASCADE"))
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10))
    # Deleting the movement reopens the bill.
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("finance_entries.id", ondelete="CASCADE"), index=True)


class ClientError(Base):
    """App failures grouped by place in the code. Never linked to a person, a device or a value."""

    __tablename__ = "client_errors"
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    first_at: Mapped[int] = mapped_column(BigInteger)
    last_at: Mapped[int] = mapped_column(BigInteger, index=True)
    times: Mapped[int] = mapped_column(BigInteger)
    notified: Mapped[bool] = mapped_column(default=False)
    app_version: Mapped[str] = mapped_column(String(20))
    platform: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(60))
    screen: Mapped[str] = mapped_column(String(20))
    stack: Mapped[str] = mapped_column(String(2000))


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (UniqueConstraint("user_id", "request_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    protected_label: Mapped[bytes] = mapped_column(LargeBinary)
    opening_cents: Mapped[int] = mapped_column(BigInteger)
    opening_date: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(default=0, server_default="0")
    archived: Mapped[bool] = mapped_column(default=False, server_default="0")


class AccountRevision(Base):
    __tablename__ = "account_revisions"
    __table_args__ = (UniqueConstraint("account_id", "version"), UniqueConstraint("user_id", "request_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("financial_accounts.id", ondelete="CASCADE"))
    version: Mapped[int]
    request_id: Mapped[str] = mapped_column(String(36))
    changed_at: Mapped[int] = mapped_column(BigInteger)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)


class AccountTransfer(Base):
    __tablename__ = "account_transfers"
    __table_args__ = (UniqueConstraint("user_id", "request_id"), CheckConstraint("amount_cents > 0"),
                      CheckConstraint("source_id IS NOT NULL OR destination_id IS NOT NULL"),
                      CheckConstraint("source_id <> destination_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"), index=True)
    destination_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"), index=True)
    on_date: Mapped[date] = mapped_column(Date)
    amount_cents: Mapped[int] = mapped_column(BigInteger)


class TransferImportLink(Base):
    __tablename__ = "transfer_import_links"
    __table_args__ = (UniqueConstraint("transfer_id", "side"),
                      UniqueConstraint("user_id", "fingerprint", "line_index"),
                      CheckConstraint("side IN ('source', 'destination')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("account_transfers.id", ondelete="CASCADE"))
    side: Mapped[str] = mapped_column(String(12))
    fingerprint: Mapped[str] = mapped_column(String(64))
    line_index: Mapped[int]


class PurchaseRefund(Base):
    __tablename__ = "purchase_refunds"
    __table_args__ = (UniqueConstraint("user_id", "request_id"), CheckConstraint("amount_cents > 0"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("finance_entries.id"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    on_date: Mapped[date] = mapped_column(Date)


class ExternalStatementReceipt(Base):
    __tablename__ = "external_statement_receipts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    identity: Mapped[str] = mapped_column(String(64), primary_key=True)
    evidence: Mapped[str] = mapped_column(String(64))

for movement in (Entry, Contribution, AccountTransfer, PurchaseRefund, GoalWithdrawal):
    Index(f"ix_{movement.__tablename__}_tenant_date", movement.user_id, movement.on_date, movement.id)
Index("ix_contribution_goal_day", Contribution.user_id, Contribution.goal_id, Contribution.on_date, Contribution.id)


class Reversal(Base):
    __tablename__ = "financial_reversals"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id"),
        UniqueConstraint("refund_id"), UniqueConstraint("transfer_id"),
        CheckConstraint("(refund_id IS NULL) <> (transfer_id IS NULL)"),
        CheckConstraint("amount_cents > 0"),
        Index("ix_reversals_day", "user_id","on_date","id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id",ondelete="CASCADE"))
    request_id: Mapped[str] = mapped_column(String(36))
    refund_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_refunds.id"))
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("account_transfers.id"))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    on_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[bytes] = mapped_column(LargeBinary)


class PrivacyChallenge(Base):
    __tablename__ = "privacy_challenges"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id",ondelete="CASCADE"),primary_key=True)
    id: Mapped[str] = mapped_column(String(64),unique=True)
    session_id: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(12))
    target: Mapped[bytes] = mapped_column(LargeBinary)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[int] = mapped_column(BigInteger)


class Erasure(Base):
    __tablename__ = "erasure_log"
    marker: Mapped[str] = mapped_column(String(64),primary_key=True)
    occurred_at: Mapped[int] = mapped_column(BigInteger)


class WorkerPulse(Base):
    __tablename__ = "worker_pulse"
    instance: Mapped[str] = mapped_column(String(32),primary_key=True)
    seen_at: Mapped[int] = mapped_column(BigInteger,index=True)


class Revision(Base):
    __tablename__ = "wallet_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id",ondelete="CASCADE"),index=True)
    entity: Mapped[str] = mapped_column(String(40))
    record_id: Mapped[int]
    occurred_at: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(12))
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)


class PluggyItem(Base):
    """One bank connection. The primary key prevents two owners for the same item."""

    __tablename__ = "pluggy_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="UPDATING")
    created_at: Mapped[int] = mapped_column(BigInteger)
    synced_at: Mapped[int] = mapped_column(BigInteger, default=0)
    requested_at: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    lease_until: Mapped[int] = mapped_column(BigInteger, default=0)
    failures: Mapped[int] = mapped_column(default=0)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary(length=1024 * 1024))

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "pluggy_item", self.id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "pluggy_item", self.id)


class PluggyAccount(Base):
    __tablename__ = "pluggy_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("pluggy_items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(10))
    created: Mapped[bool] = mapped_column(default=False)
    balance_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"), index=True)
    savings_id: Mapped[int | None] = mapped_column(ForeignKey("financial_accounts.id"))


class PluggyTransaction(Base):
    """State of every provider movement. Deleting the diary entry never brings it back."""

    __tablename__ = "pluggy_transactions"
    __table_args__ = (Index("ix_pluggy_tx_review", "user_id", "status"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    pluggy_account_id: Mapped[str] = mapped_column(ForeignKey("pluggy_accounts.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12))
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("finance_entries.id", ondelete="SET NULL"), index=True)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("account_transfers.id", ondelete="SET NULL"), index=True)
    protected_data: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def data(self):
        return unseal(self.protected_data, self.user_id, "pluggy_tx", self.id)

    @data.setter
    def data(self, value):
        self.protected_data = seal(value, self.user_id, "pluggy_tx", self.id)


class PluggyEvent(Base):
    """Webhook deduplication. Only identifiers are stored."""

    __tablename__ = "pluggy_events"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    received_at: Mapped[int] = mapped_column(BigInteger, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    ids: Mapped[list] = mapped_column(JSON, default=list)
    done: Mapped[bool] = mapped_column(default=False)


class PluggyRevocation(Base):
    """Survives account erasure until the provider confirms the consent was removed."""

    __tablename__ = "pluggy_revocations"
    item_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0)
