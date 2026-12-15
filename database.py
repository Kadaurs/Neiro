# database.py — Подключение к базе данных.
# Создаёт движок SQLAlchemy (SQLite-файл app.db), базовый класс Base для моделей
# и функцию get_db(), которая выдаёт сессию БД каждому запросу и закрывает её после.
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from config import settings

class Base(DeclarativeBase):
    pass

# Добавляем timeout=15, чтобы SQLite ждал освобождения блокировки, а не падал сразу
connect_args = {"check_same_thread": False, "timeout": 15} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, future=True)

# Включаем WAL режим для SQLite (позволяет читать базу, пока в нее пишут)
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def run_simple_migrations() -> None:
    """
    Небольшие миграции для SQLite без Alembic.
    create_all не добавляет новые колонки в уже существующую таблицу users,
    поэтому здесь безопасно добавляем их через ALTER TABLE.
    """
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    with engine.begin() as conn:
        tables = {
            row[0]
            for row in conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "users" not in tables:
            return

        columns = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
        if "is_blocked" not in columns:
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN is_blocked BOOLEAN NOT NULL DEFAULT 0"
            )
        if "last_login_at" not in columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN last_login_at DATETIME")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()