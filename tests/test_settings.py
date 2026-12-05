import json

import pytest

from app.services.ollama_service import OllamaChunk, OllamaService, OllamaServiceError


def test_get_settings_returns_defaults(client):
    response = client.get("/api/settings")

    assert response.status_code == 200
    payload = response.json()
    assert payload["student_name"] == "Друг"
    assert payload["ollama_model"] == "qwen3-coder:30b"
    assert payload["very_simple_mode"] is True


def test_post_settings_updates_values(client):
    payload = {
        "student_name": "Ира",
        "student_level": "Совсем новичок",
        "learning_goal": "Научиться писать простые скрипты",
        "ollama_model": "qwen3-coder:30b",
        "ollama_base_url": "http://localhost:11434",
        "temperature": 0.3,
        "max_tokens": 900,
        "very_simple_mode": False,
    }

    response = client.post("/api/settings", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "Настройки сохранены."
    assert body["settings"]["student_name"] == "Ира"
    assert body["settings"]["temperature"] == 0.3
    assert body["settings"]["very_simple_mode"] is False


def test_models_use_saved_server_and_allow_preview_without_saving(client, monkeypatch):
    servers = []

    def list_models(service):
        servers.append(service.base_url)
        return {
            name: {"memory_bytes": 20_000_000_000, "source": "estimate", "context_length": 8192}
            for name in ["gemma4:26b-mlx", "qwen3-coder:30b"]
        }

    monkeypatch.setattr(OllamaService, "list_models_with_memory", list_models)
    settings = client.get("/api/settings").json()
    response = client.get("/api/ollama/models")
    assert response.status_code == 200
    assert response.json() == {
        "available": True,
        "models": ["gemma4:26b-mlx", "qwen3-coder:30b"],
        "memory": {
            name: {"memory_bytes": 20_000_000_000, "source": "estimate", "context_length": 8192}
            for name in ["gemma4:26b-mlx", "qwen3-coder:30b"]
        },
        "current_model": settings["ollama_model"],
        "message": "",
    }
    assert client.get("/api/ollama/models", params={"base_url": "http://another-server:11434/"}).status_code == 200
    assert servers == [settings["ollama_base_url"].rstrip("/"), "http://another-server:11434"]
    assert client.get("/api/settings").json() == settings


def test_empty_model_list_keeps_current_selection(client, monkeypatch):
    monkeypatch.setattr(OllamaService, "list_models_with_memory", lambda self: {})
    data = client.get("/api/ollama/models").json()
    assert data["available"] is True
    assert data["models"] == []
    assert data["current_model"] == "qwen3-coder:30b"
    assert "Скачанных моделей пока нет" in data["message"]


def test_model_selection_persists_without_changing_other_settings_and_reaches_chat(client, monkeypatch):
    monkeypatch.setattr(OllamaService, "list_models", lambda self: ["gemma4:26b-mlx", "qwen3-coder:30b"])
    before = client.get("/api/settings").json()
    response = client.patch("/api/settings/model", json={"ollama_model": "gemma4:26b-mlx"})
    assert response.status_code == 200
    expected = {**before, "ollama_model": "gemma4:26b-mlx"}
    assert response.json()["settings"] == expected
    assert client.get("/api/settings").json() == expected

    async def generate(service, *args):
        assert service.model == "gemma4:26b-mlx"
        yield OllamaChunk(content="Ответ выбранной модели")
        yield OllamaChunk(done=True)

    monkeypatch.setattr(OllamaService, "stream_chat", generate)
    events = [json.loads(line) for line in client.post("/api/chat/stream", json={"message": "Привет"}).iter_lines()]
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize("name, status", [("not-installed:1b", 404), ("", 422), ("   ", 422)])
def test_invalid_selection_does_not_change_settings(client, monkeypatch, name, status):
    monkeypatch.setattr(OllamaService, "list_models", lambda self: ["qwen3-coder:30b"])
    before = client.get("/api/settings").json()
    assert client.patch("/api/settings/model", json={"ollama_model": name}).status_code == status
    assert client.get("/api/settings").json() == before


def test_model_selection_resolves_latest_alias(client, monkeypatch):
    monkeypatch.setattr(OllamaService, "list_models", lambda self: ["example:latest"])
    response = client.patch("/api/settings/model", json={"ollama_model": " example "})
    assert response.status_code == 200
    assert response.json()["settings"]["ollama_model"] == "example:latest"


def test_unavailable_ollama_does_not_erase_settings(client, monkeypatch):
    def unavailable(service):
        raise OllamaServiceError("Ollama недоступен", 503)

    monkeypatch.setattr(OllamaService, "list_models", unavailable)
    monkeypatch.setattr(OllamaService, "list_models_with_memory", unavailable)
    before = client.get("/api/settings").json()
    assert client.get("/api/ollama/models").json() == {
        "available": False, "models": [], "memory": {}, "current_model": before["ollama_model"], "message": "Ollama недоступен",
    }
    assert client.patch("/api/settings/model", json={"ollama_model": "gemma4:26b-mlx"}).status_code == 503
    assert client.get("/api/settings").json() == before
    assert client.post("/api/settings", json={**before, "student_name": "Ира"}).status_code == 200

