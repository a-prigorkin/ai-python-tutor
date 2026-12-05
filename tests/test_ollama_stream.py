import asyncio
from contextlib import aclosing
import json
import logging

import httpx
import pytest

from app.services.ollama_service import OllamaService, OllamaServiceError


def record(content="", **extra):
    return (json.dumps({"message": {"content": content}, **extra}, ensure_ascii=False) + "\n").encode()


class ByteStream(httpx.AsyncByteStream):
    def __init__(self, pieces, wait=None):
        self.pieces, self.wait, self.closed = pieces, wait, False

    async def __aiter__(self):
        for piece in self.pieces:
            yield piece
        if self.wait:
            await self.wait.wait()

    async def aclose(self):
        self.closed = True


def setup_transport(monkeypatch, stream, metadata=None, status=200, timeout=5):
    calls = []
    def handler(request):
        calls.append((request.url.path, json.loads(request.content)))
        if request.url.path == "/api/show":
            return httpx.Response(200, json=metadata or {})
        return httpx.Response(status, stream=stream)
    service = OllamaService("http://ollama.test", "test-model", timeout)
    monkeypatch.setattr(service, "_async_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return service, calls


def test_stream_utf8_thinking_settings_metrics_and_privacy(monkeypatch, caplog):
    raw = record("Привет, ") + record("мир!") + record(done=True, done_reason="stop", eval_count=8, eval_duration=2_000_000_000)
    stream = ByteStream([raw[i:i + 1] for i in range(len(raw))])
    service, calls = setup_transport(monkeypatch, stream, {"thinking": {"values": [False, True]}})
    async def run():
        return [chunk async for chunk in service.stream_chat("секретный профиль", [{"role": "user", "content": "секрет ученика"}], 0.2, 700)]
    with caplog.at_level(logging.INFO):
        chunks = asyncio.run(run())
    assert "".join(chunk.content for chunk in chunks) == "Привет, мир!"
    assert chunks[-1].done and chunks[-1].metrics["tokens_per_second"] == 4
    assert chunks[-1].metrics["ttft_seconds"] is not None
    assert stream.closed
    payload = calls[-1][1]
    assert payload["think"] is False
    assert payload["keep_alive"] == "30m"
    assert payload["options"] == {"num_ctx": 8192, "num_predict": 700, "temperature": 0.2}
    for secret in ("секретный профиль", "секрет ученика", "Привет", "мир!"):
        assert secret not in caplog.text


@pytest.mark.parametrize("metadata", [{}, {"capabilities": ["thinking"]}, {"thinking": {"values": ["low", "high"]}}, {"thinking": {"values": [0, 1]}}])
def test_think_omitted_without_explicit_boolean_support(monkeypatch, metadata):
    service, calls = setup_transport(monkeypatch, ByteStream([record("Ответ", done=True)]), metadata)
    async def run():
        return [chunk async for chunk in service.stream_chat("s", [], 0.2, 700)]
    asyncio.run(run())
    assert "think" not in calls[-1][1]


@pytest.mark.parametrize("pieces, message", [
    ([record("Часть ответа")], "оборвалось"),
    ([record("Часть", done=True, done_reason="length")], "лимит токенов"),
    ([record(done=True)], "не вернул текст"),
    ([b"not-json\n"], "непонятный"),
    ([b'{"message":null}\n'], "непонятный"),
    ([b'{"error":"private upstream prompt"}\n'], "прервал"),
])
def test_bad_streams_rejected(monkeypatch, pieces, message):
    stream = ByteStream(pieces)
    service, _ = setup_transport(monkeypatch, stream)
    async def run():
        return [chunk async for chunk in service.stream_chat("s", [], 0.2, 700)]
    with pytest.raises(OllamaServiceError, match=message):
        asyncio.run(run())
    assert stream.closed


def test_stream_delivers_before_completion_and_closes_on_cancel(monkeypatch):
    async def run():
        stream = ByteStream([record("Первый фрагмент")], wait=asyncio.Event())
        service, _ = setup_transport(monkeypatch, stream)
        chunks = service.stream_chat("s", [], 0.2, 700)
        async with aclosing(chunks):
            first = await asyncio.wait_for(anext(chunks), 1)
            assert first.content == "Первый фрагмент"
            task = asyncio.create_task(anext(chunks))
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert stream.closed
    asyncio.run(run())


def test_stalled_stream_times_out(monkeypatch):
    async def run():
        stream = ByteStream([], wait=asyncio.Event())
        service, _ = setup_transport(monkeypatch, stream, timeout=0.02)
        with pytest.raises(OllamaServiceError) as exc:
            async for _ in service.stream_chat("s", [], 0.2, 700):
                pass
        assert exc.value.status_code == 504
        assert stream.closed
    asyncio.run(run())


def test_http_error_does_not_leak_upstream_body(monkeypatch, caplog):
    service, _ = setup_transport(monkeypatch, ByteStream([b"private user text"]), status=500)
    async def run():
        return [chunk async for chunk in service.stream_chat("s", [], 0.2, 700)]
    with pytest.raises(OllamaServiceError, match="HTTP 500") as exc:
        asyncio.run(run())
    assert "private user text" not in str(exc.value) + caplog.text


def test_sync_path_uses_same_options_and_caches_metadata(monkeypatch):
    calls = []
    def handler(request):
        calls.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"thinking": {"values": [False, True]}} if request.url.path.endswith("show") else {
            "message": {"content": "Ответ"}, "done": True,
        })
    service = OllamaService("http://ollama.test", "test-model", 5)
    monkeypatch.setattr(service, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    for _ in range(2):
        assert service.chat("system", [], 0.2, 700) == "Ответ"
    assert [path for path, _ in calls] == ["/api/show", "/api/chat", "/api/chat"]
    assert calls[-1][1]["think"] is False
    assert calls[-1][1]["options"]["num_ctx"] == 8192
