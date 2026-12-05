from datetime import datetime, timezone
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.models import AppSettingsModel, ChatMessage, ChatSession, CodeExecution, Exercise, ExerciseAttempt
from app.schemas import ChatRequest, CodeRequest, ExerciseCheckRequest, PythonRunRequest, SettingsUpdateRequest
from app.services.ollama_service import OllamaChunk, OllamaService, OllamaServiceError
from app.services.progress_service import get_progress_summary
from app.services.settings_service import get_settings_read
from app.services.tutor_service import (
    activate_chat_session, prepare_stream_chat, reset_chat, save_chat_reply, _save_stream_reply,
)
from app.validation import normalize_ollama_url


def seed_exercise(database):
    with database() as db:
        exercise = Exercise(title="Сумма", description="Сложи числа", hint="+", topic="Числа", difficulty="Легко")
        db.add(exercise)
        db.commit()
        return exercise.id


def fake_answer(monkeypatch, value):
    class Fake:
        def chat(self, **kwargs):
            assert kwargs["format"]["type"] == "object"
            return value
    monkeypatch.setattr("app.services.exercise_service.get_ollama_service", lambda db: Fake())


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None, [], {}])
def test_non_boolean_grade_never_creates_attempt(client, database, monkeypatch, value):
    exercise_id = seed_exercise(database)
    fake_answer(monkeypatch, json.dumps({"is_correct": value, "feedback_markdown": "Разбор"}))
    response = client.post("/api/exercises/check", json={"exercise_id": exercise_id, "solution": "print(1)"})
    assert response.status_code == 502
    with database() as db:
        assert db.scalar(select(func.count(ExerciseAttempt.id))) == 0


@pytest.mark.parametrize("raw", ["[]", "null", "3", "{}", "", "not json", '{"is_correct":false,"feedback_markdown":" "}'])
def test_invalid_grade_is_not_a_student_failure(client, database, monkeypatch, raw):
    exercise_id = seed_exercise(database)
    fake_answer(monkeypatch, raw)
    assert client.post("/api/exercises/check", json={"exercise_id": exercise_id, "solution": "pass"}).status_code == 502
    with database() as db:
        assert get_progress_summary(db).solution_attempts_count == 0


@pytest.mark.parametrize("correct", [True, False])
def test_boolean_grade_and_exact_source_are_saved(client, database, monkeypatch, correct):
    exercise_id = seed_exercise(database)
    fake_answer(monkeypatch, json.dumps({"is_correct": correct, "feedback_markdown": "Разбор"}))
    source = "\n    print(1)  \n"
    response = client.post("/api/exercises/check", json={"exercise_id": exercise_id, "solution": source})
    assert response.status_code == 200
    assert response.json()["attempt"]["is_correct"] is correct
    assert response.json()["attempt"]["solution"] == source


@pytest.mark.parametrize("raw", ["[]", "null", "4", "{}", '{"title":null,"description":[],"hint":"x"}', '{"title":" ","description":"x","hint":"x"}'])
def test_bad_generated_exercise_is_not_saved(client, database, monkeypatch, raw):
    fake_answer(monkeypatch, raw)
    assert client.post("/api/exercises/generate", json={}).status_code == 502
    with database() as db:
        assert db.scalar(select(func.count(Exercise.id))) == 0


def test_generated_metadata_belongs_to_request(client, monkeypatch):
    fake_answer(monkeypatch, '{"title":"Сумма","description":"Сложи","hint":"+"}')
    response = client.post("/api/exercises/generate", json={"topic": "Числа", "difficulty": "Легко"})
    assert response.status_code == 200
    assert response.json()["exercise"]["topic"] == "Числа"


def test_unique_solved_and_correct_attempts_have_separate_denominators(client, database, monkeypatch):
    exercise_id = seed_exercise(database)
    fake_answer(monkeypatch, '{"is_correct":true,"feedback_markdown":"Верно"}')
    for _ in range(2):
        assert client.post("/api/exercises/check", json={"exercise_id": exercise_id, "solution": "pass"}).status_code == 200
    with database() as db:
        summary = get_progress_summary(db)
        assert summary.completed_exercises_count == 1
        assert summary.correct_attempts_count == 2
        assert summary.solution_attempts_count == 2
    assert "100%" in client.get("/progress").text


@pytest.mark.parametrize("schema,field,extra", [(CodeRequest, "code", {}), (PythonRunRequest, "code", {}), (ExerciseCheckRequest, "solution", {"exercise_id": 1})])
def test_code_is_not_trimmed(schema, field, extra):
    value = "\n    print('🐍')  \n\n"
    assert getattr(schema(**{field: value, **extra}), field) == value
    with pytest.raises(ValidationError):
        schema(**{field: " \n ", **extra})


@pytest.mark.parametrize("endpoint", ["/api/chat", "/api/chat/stream"])
def test_two_tabs_select_their_own_history(client, database, monkeypatch, endpoint):
    with database() as db:
        first = reset_chat(db).id
        save_chat_reply(db, first, "История A", "Ответ A")
        second = reset_chat(db).id
        save_chat_reply(db, second, "История B", "Ответ B")
    class Fake:
        def chat(self, **kwargs):
            assert kwargs["messages"][0]["content"] == "История A"
            return "Новый ответ A"
        async def stream_chat(self, system, messages, *args):
            assert messages[0]["content"] == "История A"
            yield OllamaChunk(content="Новый ответ A")
            yield OllamaChunk(done=True)
    monkeypatch.setattr("app.services.tutor_service.get_ollama_service", lambda db: Fake())
    response = client.post(endpoint, json={"session_id": first, "message": "\n  Вопрос A\n"})
    assert response.status_code == 200
    data = json.loads(response.text.splitlines()[-1])["data"] if endpoint.endswith("stream") else response.json()
    assert data["session_id"] == first
    assert data["user_message"]["content"] == "\n  Вопрос A\n"
    assert data["user_message"]["created_at"].endswith(("Z", "+00:00"))
    with database() as db:
        assert len(db.get(ChatSession, first).messages) == 4
        assert len(db.get(ChatSession, second).messages) == 2


@pytest.mark.parametrize("endpoint", ["/api/chat", "/api/chat/stream"])
def test_missing_session_is_404(client, endpoint):
    assert client.post(endpoint, json={"session_id": 12345, "message": "Привет"}).status_code == 404


def test_concurrent_replies_cannot_commit_against_old_history(database, monkeypatch):
    monkeypatch.setattr("app.services.tutor_service.get_ollama_service", lambda db: None)
    with database() as db:
        session_id = reset_chat(db).id
    payload = ChatRequest(message="A", session_id=session_id)
    first = prepare_stream_chat(database, payload)
    second = prepare_stream_chat(database, payload)
    _save_stream_reply(database, first, "Ответ A")
    with pytest.raises(OllamaServiceError) as caught:
        _save_stream_reply(database, second, "Устаревший ответ")
    assert caught.value.status_code == 409
    with database() as db:
        assert len(db.get(ChatSession, session_id).messages) == 2


def test_activity_changes_only_on_messages(database):
    with database() as db:
        first = reset_chat(db).id
        save_chat_reply(db, first, "A", "B")
        old = db.get(ChatSession, first).last_message_at
        second = reset_chat(db).id
        activate_chat_session(db, first)
        db.expire_all()
        assert db.get(ChatSession, first).last_message_at == old
        assert db.get(ChatSession, second).last_message_at is None
        save_chat_reply(db, first, "C", "D")
        db.expire_all()
        assert db.get(ChatSession, first).last_message_at > old


def test_settings_read_does_not_commit_unrelated_changes(database):
    with database() as db:
        db.add(Exercise(title="Pending", description="x", hint="x", topic="x", difficulty="x"))
        get_settings_read(db)
        db.rollback()
    with database() as db:
        assert db.scalar(select(func.count(Exercise.id))) == 0


@pytest.mark.parametrize("url", ["http://localhost:not-a-port", "file:///tmp/x", "ftp://host", "http:///missing", "http://host:65536", "http://host:0", "http://host:", "http://user:pass@host", "http://host?a=1", "http://host#x", "http://ho st", "http://host\\x"])
def test_invalid_ollama_urls_are_rejected_everywhere(client, url):
    with pytest.raises(ValueError):
        normalize_ollama_url(url)
    with pytest.raises(OllamaServiceError):
        OllamaService(url, "model", 10)
    assert client.get("/api/ollama/models", params={"base_url": url}).status_code == 422
    settings = client.get("/api/settings").json()
    settings["ollama_base_url"] = url
    assert client.post("/api/settings", json=settings).status_code == 422


@pytest.mark.parametrize("url", ["http://localhost:11434", "http://127.0.0.1:11434", "http://[::1]:11434", "https://example.org/ollama", "http://192.168.1.2:11434/"])
def test_local_and_prefixed_urls_work(url):
    assert normalize_ollama_url(url) == url.rstrip("/")


def test_execution_explanation_has_its_own_budget(client, database, monkeypatch):
    code = "#" + "a" * 6000 + "\n1/0"
    with database() as db:
        session_id = reset_chat(db).id
        execution = CodeExecution(session_id=session_id, code=code, stdout="x" * 12000, stderr='File "<student_code>", line 2\nZeroDivisionError', exit_code=1)
        db.add(execution)
        db.commit()
        execution_id = execution.id
    class Fake:
        async def stream_chat(self, system, messages, *args):
            content = messages[-1]["content"]
            assert "1/0" in content and "ZeroDivisionError" in content
            assert "пропущена" in content
            assert len(content) < 10000
            yield OllamaChunk(content="Объяснение")
            yield OllamaChunk(done=True)
    monkeypatch.setattr("app.services.tutor_service.get_ollama_service", lambda db: Fake())
    response = client.post("/api/chat/stream", json={"execution_id": execution_id, "session_id": session_id})
    assert response.status_code == 200
    assert json.loads(response.text.splitlines()[-1])["type"] == "done"
    with database() as db:
        other = reset_chat(db).id
    assert client.post("/api/chat/stream", json={"execution_id": execution_id, "session_id": other}).status_code == 409


def test_legacy_invalid_ollama_config_has_a_domain_error(client, database):
    with database() as db:
        db.get(AppSettingsModel, 1).ollama_base_url = "http://localhost:bad"
        db.commit()
    response = client.get("/api/ollama/status")
    assert response.status_code == 422
    assert "Адрес Ollama" in response.json()["detail"]


def test_initial_chat_page_preserves_python_blocks_and_explicit_timezone(client, database):
    import re
    source = "\n    print(42)  \n\n"
    with database() as db:
        session_id = reset_chat(db).id
        save_chat_reply(db, session_id, "\n  вопрос\n", f"```python\n{source}```\n```bash\necho hi\n```")
    page = client.get("/chat")
    assert page.status_code == 200
    blocks = re.findall(r'<script type="application/json" data-chat-code>(.*?)</script>', page.text, re.DOTALL)
    assert [json.loads(block) for block in blocks] == [source]
    assert re.search(r'data-utc-time="[^"]+\+00:00"', page.text)
    assert '<p style="white-space: pre-wrap">\n  вопрос\n</p>' in page.text
