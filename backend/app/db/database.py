"""SQLAlchemy engine/session setup supporting PostgreSQL (production) and SQLite WAL (local dev)."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.models import Base


def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Enforce foreign keys and WAL concurrency on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    is_sqlite = settings.database_url.startswith("sqlite")
    if is_sqlite:
        engine = create_engine(
            settings.database_url,
            future=True,
            pool_pre_ping=True,
            connect_args={"check_same_thread": False},
        )
        event.listen(engine, "connect", _configure_sqlite_connection)
        return engine

    # PostgreSQL / production pooled engine
    return create_engine(
        settings.database_url,
        future=True,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        pool_recycle=1800,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_session() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def database_is_reachable() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _ensure_sqlite_users_columns(engine: Engine) -> None:
    """Safely upgrade a pre-existing dev SQLite `users` stub table in place."""
    if not engine.url.drivername.startswith("sqlite"):
        return
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("users")}
    additions: list[tuple[str, str]] = [
        ("email", "VARCHAR(255)"),
        ("full_name", "VARCHAR(160) NOT NULL DEFAULT 'EV Pal User'"),
        ("phone", "VARCHAR(40)"),
        ("city", "VARCHAR(100)"),
        ("password_hash", "VARCHAR(512)"),
        ("role", "VARCHAR(20) NOT NULL DEFAULT 'user'"),
        ("is_active", "BOOLEAN NOT NULL DEFAULT 1"),
        ("email_verified", "BOOLEAN NOT NULL DEFAULT 0"),
        ("failed_login_attempts", "INTEGER NOT NULL DEFAULT 0"),
        ("locked_until", "DATETIME"),
        ("last_login_at", "DATETIME"),
        ("updated_at", "DATETIME"),
    ]
    with engine.begin() as conn:
        for col_name, col_ddl in additions:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_ddl}"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))


def init_database(engine: Engine | None = None) -> None:
    """Bootstrap the local dev database. Production should run Alembic first."""
    target = engine or get_engine()
    Base.metadata.create_all(target)
    _ensure_sqlite_users_columns(target)
