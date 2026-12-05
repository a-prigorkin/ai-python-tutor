from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from sqlalchemy import create_engine, inspect

from app.migrations import migrate_database
from app.schemas import ChatMessageRead


def test_existing_sqlite_is_backed_up_backfilled_and_not_shifted(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE chat_sessions (id INTEGER PRIMARY KEY, created_at DATETIME, updated_at DATETIME);
            CREATE TABLE chat_messages (id INTEGER PRIMARY KEY, session_id INTEGER, created_at DATETIME, content TEXT);
            INSERT INTO chat_sessions VALUES (1, '2026-11-06 10:00:00', '2026-11-06 14:00:00');
            INSERT INTO chat_messages VALUES (1, 1, '2026-11-06 12:00:00', '  exact source  ');
        """)
    engine = create_engine(f"sqlite:///{path}")
    migrate_database(engine)
    migrate_database(engine)
    backups = list(tmp_path.glob("old.db.backups/*.db"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as connection:
        assert "last_message_at" not in [row[1] for row in connection.execute("PRAGMA table_info(chat_sessions)")]
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT last_message_at, updated_at FROM chat_sessions").one() == ("2026-11-06 12:00:00", "2026-11-06 12:00:00")
        assert connection.exec_driver_sql("SELECT content FROM chat_messages").scalar_one() == "  exact source  "
    engine.dispose()


def test_legacy_naive_datetime_is_serialized_as_utc():
    value = datetime(2026, 11, 6, 12, 0)
    message = ChatMessageRead(id=1, role="user", content="x", rendered_html="x", created_at=value)
    assert message.created_at == value.replace(tzinfo=timezone.utc)
    assert message.model_dump(mode="json")["created_at"] == "2026-11-06T12:00:00Z"
