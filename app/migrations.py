"""Versioned SQLite migrations with an online backup before changes."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

SCHEMA_VERSION = 2


def migrate_database(engine: Engine) -> None:
    tables = inspect(engine).get_table_names()
    if not tables:
        return  # create_all builds the current schema; init_db stamps it afterwards.
    if engine.dialect.name != "sqlite":
        raise RuntimeError("Автоматические миграции поддерживают только SQLite.")
    with engine.connect() as connection:
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
    if version >= SCHEMA_VERSION:
        return

    path = engine.url.database
    if path and path != ":memory:":
        source = Path(path).resolve()
        backup_dir = source.parent / f"{source.name}.backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        with sqlite3.connect(source) as src, sqlite3.connect(backup_dir / f"before-v{SCHEMA_VERSION}-{stamp}.db") as dst:
            src.backup(dst)

    inspector = inspect(engine)
    with engine.begin() as connection:
        if version < 1 and "chat_sessions" in tables:
            columns = {column["name"] for column in inspector.get_columns("chat_sessions")}
            if "last_message_at" not in columns:
                connection.exec_driver_sql("ALTER TABLE chat_sessions ADD COLUMN last_message_at DATETIME")
            connection.exec_driver_sql("""
                UPDATE chat_sessions SET last_message_at = (
                    SELECT MAX(created_at) FROM chat_messages WHERE session_id = chat_sessions.id
                )
            """)
            connection.exec_driver_sql("UPDATE chat_sessions SET updated_at = COALESCE(last_message_at, created_at)")
        if version < 2 and "app_settings" in tables:
            columns = {column["name"] for column in inspector.get_columns("app_settings")}
            if "language" not in columns:
                connection.exec_driver_sql("ALTER TABLE app_settings ADD COLUMN language VARCHAR(2) NOT NULL DEFAULT 'ru'")
        connection.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
