from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


connect_args: dict[str, object] = {}
if settings.database_ssl_ca:
    import ssl

    context = ssl.create_default_context(cafile=settings.database_ssl_ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    connect_args["ssl"] = context
if settings.database_url.startswith("mysql+pymysql://"):
    connect_args.update(
        connect_timeout=settings.db_connect_timeout,
        read_timeout=settings.db_read_timeout,
        write_timeout=settings.db_write_timeout,
    )
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_recycle=settings.pool_recycle,
    pool_size=settings.pool_size,
    max_overflow=settings.pool_overflow,
    pool_timeout=settings.pool_timeout,
    connect_args=connect_args,
    hide_parameters=True,
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db
