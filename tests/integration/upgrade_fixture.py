"""Exercise upgrades with a legacy encrypted label on an empty disposable database."""
from datetime import date
from uuid import uuid4

from alembic import command
from alembic.config import Config
import sqlalchemy as sa

from app.crypto import seal
from app.db import SessionLocal, engine
from app.models import Entry
from app.learning_keys import evidence_key

if not engine.url.database.endswith("_test") or sa.inspect(engine).get_table_names():
    raise RuntimeError("An empty disposable database ending in _test is required.")
config = Config("alembic.ini")
command.upgrade(config, "004_advisor")
key = str(uuid4())
context = {"source": "manual", "merchant": "Mercado Sintético"}
with engine.begin() as conn:
    meta = sa.MetaData()
    users = sa.Table("users", meta, autoload_with=conn)
    entries = sa.Table("finance_entries", meta, autoload_with=conn)
    uid = conn.execute(users.insert().values(name="Fixture", email="fixture@example.invalid",
                                             password_hash="disabled")).inserted_primary_key[0]
    conn.execute(entries.insert().values(user_id=uid, request_id=key, kind="expense", category="mercado",
                 amount_cents=1234, on_date=date(2025, 1, 1), description="", essential=False, payment_method="pix",
                 protected_context=seal(context, uid, "entry", key)))
command.upgrade(config, "head")
with SessionLocal() as db:
    row = db.scalar(sa.select(Entry).where(Entry.request_id == key))
    assert row.context == context and row.amount_cents == 1234
    assert row.account_id is None and not row.essential_reviewed
    assert row.merchant_evidence == evidence_key(uid, context)
