import httpx
import pytest

from app.services.ollama_service import OllamaService, OllamaServiceError


class DummySuccessClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, json):
        request = httpx.Request("POST", url)
        return httpx.Response(
            200,
            json={} if url.endswith("/show") else {"done": True, "done_reason": "stop", "message": {"role": "assistant", "content": "Привет! Это тестовый ответ."}},
            request=request,
        )


class DummyFailClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, json):
        request = httpx.Request("POST", url)
        raise httpx.ConnectError("Connection refused", request=request)


def test_ollama_chat_success(monkeypatch):
    monkeypatch.setattr("app.services.ollama_service.httpx.Client", DummySuccessClient)
    service = OllamaService(base_url="http://localhost:11434", model="qwen3-coder:30b", timeout=30)

    result = service.chat(
        system_prompt="Ты помощник",
        messages=[{"role": "user", "content": "Привет"}],
        temperature=0.2,
        max_tokens=500,
    )

    assert result == "Привет! Это тестовый ответ."


def test_ollama_chat_connection_error(monkeypatch):
    monkeypatch.setattr("app.services.ollama_service.httpx.Client", DummyFailClient)
    service = OllamaService(base_url="http://localhost:11434", model="qwen3-coder:30b", timeout=30)

    with pytest.raises(OllamaServiceError) as error:
        service.chat(
            system_prompt="Ты помощник",
            messages=[{"role": "user", "content": "Привет"}],
            temperature=0.2,
            max_tokens=500,
        )

    assert "ollama serve" in error.value.message.lower()


def test_list_models_reads_tags_without_loading_models(monkeypatch):
    def handle(request):
        assert request.method == "GET"
        assert str(request.url) == "http://localhost:11434/api/tags"
        return httpx.Response(200, json={"models": [
            {"name": "qwen3-coder:30b"}, {"name": "gemma4:26b-mlx"}, {"name": "qwen3-coder:30b"},
            {"name": None}, {"name": " "}, {"name": []}, None,
            {"name": "embeddinggemma:latest", "capabilities": ["embedding"]},
            {"name": "gemma4:26b-mlx", "capabilities": ["completion", "vision"]},
        ]})

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    service = OllamaService("http://localhost:11434/", "qwen3-coder:30b", 30)
    assert service.list_models() == ["gemma4:26b-mlx", "qwen3-coder:30b"]
    assert service.status()["model_exists"] is True


@pytest.mark.parametrize("payload", [{}, {"models": None}, {"models": {}}, []])
def test_list_models_rejects_malformed_list(monkeypatch, payload):
    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
    ))
    with pytest.raises(OllamaServiceError) as error:
        OllamaService("http://localhost:11434", "qwen3-coder:30b", 30).list_models()
    assert error.value.status_code == 502


@pytest.mark.parametrize("error_class, expected_status", [(httpx.ConnectError, 503), (httpx.ReadTimeout, 504)])
def test_list_models_connection_errors_are_actionable(monkeypatch, error_class, expected_status):
    def handle(request):
        raise error_class("private upstream details", request=request)

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    with pytest.raises(OllamaServiceError) as error:
        OllamaService("http://localhost:11434", "qwen3-coder:30b", 30).list_models()
    assert error.value.status_code == expected_status
    assert "private upstream details" not in error.value.message


def test_memory_uses_matching_running_allocation_without_loading_any_model(monkeypatch):
    requests = []

    def handle(request):
        assert request.method == "GET"
        requests.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "loaded:latest", "digest": "same", "size": 10_000_000_000},
                {"name": "unloaded:latest", "digest": "other", "size": 8_000_000_000},
            ]})
        assert request.url.path == "/api/ps"
        return httpx.Response(200, json={"models": [
            {"name": "loaded:latest", "digest": "same", "size": 12_000_000_000, "context_length": 8192},
        ]})

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    memory = OllamaService("http://localhost:11434", "loaded:latest", 30).list_models_with_memory()
    assert requests == ["/api/tags", "/api/ps"]
    assert memory["loaded:latest"] == {"memory_bytes": 12_000_000_000, "source": "loaded", "context_length": 8192}
    assert memory["unloaded:latest"]["source"] == "estimate"
    assert memory["unloaded:latest"]["memory_bytes"] > 8_000_000_000


@pytest.mark.parametrize("digest, context", [("outdated", 8192), ("same", 4096)])
def test_memory_does_not_reuse_measurements_for_other_weights_or_context(monkeypatch, digest, context):
    def handle(request):
        entry = {"name": "model", "digest": "same", "size": 8_000_000_000}
        if request.url.path == "/api/ps":
            entry.update(digest=digest, context_length=context, size=9_000_000_000)
        return httpx.Response(200, json={"models": [entry]})

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    memory = OllamaService("http://localhost:11434", "model", 30).list_models_with_memory()["model"]
    assert memory["source"] == "estimate"
    assert memory["context_length"] == 8192


@pytest.mark.parametrize("size", [None, 0, -1, True, "10000000000"])
def test_unknown_model_size_is_not_presented_as_a_memory_requirement(monkeypatch, size):
    def handle(request):
        if request.url.path == "/api/ps":
            raise httpx.ConnectError("unavailable", request=request)
        return httpx.Response(200, json={"models": [{"name": "model", "size": size}]})

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    assert OllamaService("http://localhost:11434", "model", 30).list_models_with_memory() == {
        "model": {"memory_bytes": None, "source": "unknown", "context_length": 8192},
    }


def test_memory_fallback_keeps_models_selectable_and_scales_context_reserve(monkeypatch):
    def handle(request):
        if request.url.path == "/api/ps":
            return httpx.Response(500, text="unavailable")
        return httpx.Response(200, json={"models": [{"name": "model", "size": 10_000_000_000}]})

    monkeypatch.setattr(OllamaService, "_client", lambda self: httpx.Client(transport=httpx.MockTransport(handle)))
    normal = OllamaService("http://localhost:11434", "model", 30).list_models_with_memory()["model"]
    longer = OllamaService("http://localhost:11434", "model", 30, num_ctx=32768).list_models_with_memory()["model"]
    assert normal["source"] == longer["source"] == "estimate"
    assert longer["memory_bytes"] > normal["memory_bytes"] > 10_000_000_000

