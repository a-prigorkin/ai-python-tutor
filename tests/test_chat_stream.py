import asyncio
import json

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.main import app
from app.models import ChatMessage, ChatSession
from app.services.ollama_service import OllamaChunk, OllamaServiceError
from app.services.tutor_service import reset_chat


def messages(database):
    with database() as db:
        return list(db.scalars(select(ChatMessage).order_by(ChatMessage.id)))


def install_fake(monkeypatch, generate):
    class FakeService:
        stream_chat = staticmethod(generate)
    monkeypatch.setattr("app.services.tutor_service.get_ollama_service", lambda db: FakeService())


def test_stream_persists_complete_pair_and_renders_code(client, database, monkeypatch):
    async def generate(*args):
        assert not messages(database)
        yield OllamaChunk(content="Пример:\n```python\n")
        assert not messages(database)
        yield OllamaChunk(content="print(42)\n```\n<script>bad()</script>")
        yield OllamaChunk(done=True)
    install_fake(monkeypatch, generate)
    response = client.post("/api/chat/stream", json={"message": "Покажи пример"})
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.iter_lines()]
    assert [event["type"] for event in events] == ["delta", "delta", "done"]
    final = events[-1]["data"]
    assert final["assistant_message"]["code_blocks"] == [{"language": "python", "code": "print(42)\n"}]
    assert "<script>" not in final["assistant_message"]["rendered_html"]
    assert final["session"]["message_count"] == 2
    assert len(messages(database)) == 2


def test_midstream_error_saves_nothing(client, database, monkeypatch):
    async def generate(*args):
        yield OllamaChunk(content="Незавершённый ответ")
        raise OllamaServiceError("Истекло время ожидания", 504)
    install_fake(monkeypatch, generate)
    events = [json.loads(line) for line in client.post("/api/chat/stream", json={"message": "Вопрос"}).iter_lines()]
    assert events[-1] == {"type": "error", "message": "Истекло время ожидания", "status_code": 504}
    assert not messages(database)


def test_session_is_fixed_before_generation(client, database, monkeypatch):
    async def generate(*args):
        yield OllamaChunk(content="Ответ")
        with database() as db:
            reset_chat(db)
        yield OllamaChunk(done=True)
    install_fake(monkeypatch, generate)
    events = [json.loads(line) for line in client.post("/api/chat/stream", json={"message": "Вопрос"}).iter_lines()]
    original_id = events[-1]["data"]["session_id"]
    with database() as db:
        active = db.scalar(select(ChatSession).where(ChatSession.is_active.is_(True)))
        assert active.id != original_id
        assert not active.messages
    assert all(message.session_id == original_id for message in messages(database))


@pytest.mark.parametrize("spec_version, send_failure", [("2.3", False), ("2.4", False), ("2.4", True)])
def test_actual_asgi_disconnect_cancels_upstream_and_does_not_save(client, database, monkeypatch, spec_version, send_failure):
    async def run():
        closed = asyncio.Event()
        async def generate(*args):
            try:
                yield OllamaChunk(content="Первый фрагмент")
                await asyncio.Event().wait()
            finally:
                closed.set()
        install_fake(monkeypatch, generate)
        queue = asyncio.Queue()
        await queue.put({"type": "http.request", "body": b'{"message":"test"}', "more_body": False})
        frames = []
        async def send(frame):
            if frame["type"] == "http.response.body" and frame.get("body"):
                frames.append(json.loads(frame["body"]))
                assert not messages(database)
                if send_failure:
                    raise OSError("client socket closed")
                await queue.put({"type": "http.disconnect"})
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": spec_version},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": "/api/chat/stream", "raw_path": b"/api/chat/stream", "query_string": b"",
            "root_path": "", "server": ("testserver", 80), "client": ("test", 123),
            "headers": [(b"content-type", b"application/json")],
        }
        await asyncio.wait_for(app(scope, queue.get, send), 3)
        assert frames == [{"type": "delta", "text": "Первый фрагмент"}]
        assert closed.is_set()
        assert not messages(database)
    asyncio.run(run())


def test_existing_json_chat_contract(client, monkeypatch):
    class FakeService:
        def chat(self, **kwargs):
            return "Готовый ответ"
    monkeypatch.setattr("app.services.tutor_service.get_ollama_service", lambda db: FakeService())
    response = client.post("/api/chat", json={"message": "Вопрос"})
    assert response.status_code == 200
    assert response.json()["assistant_message"]["content"] == "Готовый ответ"


def test_invalid_request_is_http_error(client, database):
    assert client.post("/api/chat/stream", json={"message": " "}).status_code == 422
    assert not messages(database)


def test_commit_failure_rolls_back_pair_without_logging_text(client, database, monkeypatch, caplog):
    async def generate(*args):
        yield OllamaChunk(content="private assistant text")
        yield OllamaChunk(done=True)
    install_fake(monkeypatch, generate)
    def fail_commit(db):
        if any(isinstance(item, ChatMessage) for item in db.new):
            raise RuntimeError("private SQL parameters")
    event.listen(Session, "before_commit", fail_commit)
    try:
        events = [json.loads(line) for line in client.post("/api/chat/stream", json={"message": "private user text"}).iter_lines()]
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert events[-1]["type"] == "error"
    assert not messages(database)
    assert "private" not in caplog.text
