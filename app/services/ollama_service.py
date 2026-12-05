"""Ollama HTTP clients, streaming and content-free performance measurements."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
import logging
from threading import RLock
from time import monotonic

import httpx

from app.utils import friendly_ollama_error
from app.validation import normalize_ollama_url

logger = logging.getLogger(__name__)


class OllamaServiceError(Exception):
    """Raised when Ollama returns an unusable response."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class OllamaChunk:
    content: str = ""
    done: bool = False
    metrics: dict | None = None


class OllamaService:
    """Use the same generation options for chat, code tasks and exercises."""

    _thinking_cache: OrderedDict[tuple[str, str], tuple[float, tuple[bool, ...]]] = OrderedDict()
    _cache_lock = RLock()

    def __init__(
        self, base_url: str, model: str, timeout: int,
        num_ctx: int = 8192, keep_alive: str = "30m", think: bool = False,
    ):
        try:
            self.base_url = normalize_ollama_url(base_url)
        except ValueError as exc:
            raise OllamaServiceError(str(exc), 422) from exc
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.keep_alive = keep_alive
        self.think = think

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(self.timeout, connect=min(self.timeout, 5)))

    def _async_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=min(self.timeout, 5)))

    def _cached_thinking(self) -> tuple[bool, ...] | None:
        key = (self.base_url, self.model)
        with self._cache_lock:
            entry = self._thinking_cache.get(key)
            if entry and entry[0] > monotonic():
                self._thinking_cache.move_to_end(key)
                return entry[1]
            self._thinking_cache.pop(key, None)
        return None

    def _remember_thinking(self, response: httpx.Response) -> tuple[bool, ...]:
        self._check_http_response(response)
        data = self._json_object(response.text)
        thinking = data.get("thinking")
        values = thinking.get("values", []) if isinstance(thinking, dict) else []
        supported = tuple(value for value in values if type(value) is bool) if isinstance(values, list) else ()
        with self._cache_lock:
            self._thinking_cache[(self.base_url, self.model)] = (monotonic() + 300, supported)
            if len(self._thinking_cache) > 64:
                self._thinking_cache.popitem(last=False)
        return supported

    def _payload(self, system_prompt, messages, temperature, max_tokens, *, stream, thinking, format=None):
        payload = {
            "model": self.model,
            "stream": stream,
            "keep_alive": self.keep_alive,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": self.num_ctx},
        }
        if self.think in thinking:
            payload["think"] = self.think
        if format is not None:
            payload["format"] = format
        return payload

    @staticmethod
    def _json_object(raw: str) -> dict:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise OllamaServiceError("Ollama вернул непонятный ответ.", 502) from exc
        if not isinstance(data, dict):
            raise OllamaServiceError("Ollama вернул непонятный ответ.", 502)
        return data

    def _check_http_response(self, response: httpx.Response) -> None:
        if response.status_code == 404:
            raise OllamaServiceError(friendly_ollama_error("model not found", self.model), 404)
        if response.status_code >= 400:
            # Upstream bodies may echo prompts; never log or return them verbatim.
            raise OllamaServiceError(f"Ollama вернул ошибку (HTTP {response.status_code}).", 502)

    @staticmethod
    def _content(data: dict) -> str:
        if data.get("error"):
            raise OllamaServiceError("Ollama прервал генерацию ответа. Попробуйте ещё раз.", 502)
        message = data.get("message", {})
        if not isinstance(message, dict) or not isinstance(message.get("content", ""), str):
            raise OllamaServiceError("Ollama вернул непонятный ответ.", 502)
        return message.get("content", "")

    @staticmethod
    def _validate_completion(data: dict, content: str) -> None:
        if data.get("done") is not True:
            raise OllamaServiceError("Соединение с Ollama оборвалось до завершения ответа.", 502)
        if data.get("done_reason") == "length":
            raise OllamaServiceError(
                "Ответ не завершён: достигнут лимит токенов. Увеличьте «Макс. токенов» в настройках или уточните вопрос.",
                502,
            )
        if not content.strip():
            raise OllamaServiceError("Ollama не вернул текст ответа.", 502)

    def _metrics(self, data: dict, started: float, first_text: float | None) -> dict:
        def number(key):
            value = data.get(key)
            return value if type(value) in (int, float) and value >= 0 else 0

        eval_seconds = number("eval_duration") / 1e9
        return {
            "model": self.model,
            "wall_seconds": round(monotonic() - started, 6),
            "ttft_seconds": round(first_text - started, 6) if first_text is not None else None,
            "total_seconds": number("total_duration") / 1e9,
            "load_seconds": number("load_duration") / 1e9,
            "prompt_eval_seconds": number("prompt_eval_duration") / 1e9,
            "prompt_eval_count": number("prompt_eval_count"),
            "prompt_eval_cached_count": number("prompt_eval_cached_count"),
            "eval_seconds": eval_seconds,
            "eval_count": number("eval_count"),
            "tokens_per_second": number("eval_count") / eval_seconds if eval_seconds else None,
            "done_reason": data.get("done_reason") if data.get("done_reason") in ("stop", "length", "unload") else None,
        }

    def chat(self, system_prompt: str, messages: list[dict[str, str]], temperature: float, max_tokens: int, *, format: dict | None = None) -> str:
        """Keep the existing string-returning API for non-streaming callers."""
        started, data, outcome = monotonic(), {}, "error"
        try:
            with self._client() as client:
                thinking = self._cached_thinking()
                if thinking is None:
                    thinking = self._remember_thinking(client.post(f"{self.base_url}/api/show", json={"model": self.model}))
                response = client.post(f"{self.base_url}/api/chat", json=self._payload(
                    system_prompt, messages, temperature, max_tokens, stream=False, thinking=thinking, format=format,
                ))
            self._check_http_response(response)
            data = self._json_object(response.text)
            content = self._content(data)
            self._validate_completion(data, content)
            outcome = "completed"
            return content.strip()
        except httpx.TimeoutException as exc:
            raise OllamaServiceError("Ollama не ответил вовремя. Попробуйте ещё раз.", 504) from exc
        except httpx.RequestError as exc:
            raise OllamaServiceError(friendly_ollama_error("connect", self.model), 503) from exc
        finally:
            # TTFT cannot be observed in a non-streaming HTTP response.
            logger.info("ollama_metrics %s", json.dumps({"stream": False, "status": outcome, **self._metrics(data, started, None)}))

    async def stream_chat(
        self, system_prompt: str, messages: list[dict[str, str]], temperature: float, max_tokens: int,
    ) -> AsyncIterator[OllamaChunk]:
        """Yield visible text immediately, then a validated completion and metrics."""
        started, first_text, data, outcome = monotonic(), None, {}, "error"
        parts: list[str] = []
        try:
            async with asyncio.timeout(self.timeout), self._async_client() as client:
                thinking = self._cached_thinking()
                if thinking is None:
                    thinking = self._remember_thinking(await client.post(f"{self.base_url}/api/show", json={"model": self.model}))
                async with client.stream("POST", f"{self.base_url}/api/chat", json=self._payload(
                    system_prompt, messages, temperature, max_tokens, stream=True, thinking=thinking,
                )) as response:
                    self._check_http_response(response)
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        data = self._json_object(line)
                        content = self._content(data)
                        if content:
                            if first_text is None and content.strip():
                                first_text = monotonic()
                            parts.append(content)
                            yield OllamaChunk(content=content)
                        if data.get("done") is True:
                            break
                    self._validate_completion(data, "".join(parts))
            outcome = "completed"
            yield OllamaChunk(done=True, metrics=self._metrics(data, started, first_text))
        except (asyncio.CancelledError, GeneratorExit):
            outcome = "cancelled"
            raise
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise OllamaServiceError("Ollama не ответил вовремя. Попробуйте ещё раз.", 504) from exc
        except httpx.RequestError as exc:
            raise OllamaServiceError(friendly_ollama_error("connect", self.model), 503) from exc
        finally:
            logger.info("ollama_metrics %s", json.dumps({"stream": True, "status": outcome, **self._metrics(data, started, first_text)}))

    def _installed_models(self) -> dict[str, dict]:
        """Read installed chat models without loading one or starting inference."""
        try:
            with self._client() as client:
                response = client.get(f"{self.base_url}/api/tags", timeout=min(self.timeout, 5))
        except httpx.TimeoutException as exc:
            raise OllamaServiceError("Ollama не ответил вовремя. Обновите список моделей ещё раз.", 504) from exc
        except httpx.RequestError as exc:
            raise OllamaServiceError(
                "Не удалось подключиться к Ollama. Проверьте base URL и запустите `ollama serve`.",
            ) from exc

        if response.status_code >= 400:
            raise OllamaServiceError(f"Не удалось получить модели Ollama (HTTP {response.status_code}).", 502)
        data = self._json_object(response.text)
        models = data.get("models")
        if not isinstance(models, list):
            raise OllamaServiceError("Ollama вернул непонятный список моделей.", 502)
        entries = {
            item["name"].strip(): item for item in models
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()
            # Recent Ollama versions include capabilities in /api/tags.
            # Older versions omit them; keep those models selectable.
            and (not isinstance(item.get("capabilities"), list) or "completion" in item["capabilities"])
        }
        return dict(sorted(entries.items(), key=lambda item: item[0].casefold()))

    def list_models(self) -> list[str]:
        return list(self._installed_models())

    def list_models_with_memory(self) -> dict[str, dict]:
        """Prefer current allocations; otherwise give an explicit sizing heuristic."""
        installed = self._installed_models()
        if not installed:
            return {}
        try:
            with self._client() as client:
                response = client.get(f"{self.base_url}/api/ps", timeout=min(self.timeout, 2))
            running = self._json_object(response.text).get("models", []) if response.is_success else []
        except (httpx.RequestError, OllamaServiceError):
            running = []
        if not isinstance(running, list):
            running = []

        result = {}
        for name, model in installed.items():
            size = model.get("size")
            size = size if type(size) is int and size > 0 else None
            # Deliberately approximate: weight size + 25%, plus a context reserve.
            # This is not a guarantee or a measurement of total process memory.
            estimate = int(size * 1.25 + 2 * 1024**3 * max(1, self.num_ctx / 8192)) if size else None
            memory = {
                "memory_bytes": estimate,
                "source": "estimate" if estimate else "unknown",
                "context_length": self.num_ctx,
            }
            for loaded in running:
                if (
                    isinstance(loaded, dict)
                    and loaded.get("name") == name
                    and model.get("digest")
                    and loaded.get("digest") == model["digest"]
                    and loaded.get("context_length") == self.num_ctx
                    and type(loaded.get("size")) is int
                    and loaded["size"] > 0
                ):
                    memory = {"memory_bytes": loaded["size"], "source": "loaded", "context_length": self.num_ctx}
                    break
            result[name] = memory
        return result

    def status(self) -> dict[str, object]:
        """Check availability without loading a model or starting inference."""
        try:
            names = self.list_models()
        except OllamaServiceError as exc:
            return {"available": False, "model_exists": False, "message": exc.message}
        model_exists = self.model in names or (":" not in self.model and f"{self.model}:latest" in names)
        return {
            "available": True,
            "model_exists": model_exists,
            "message": f"Ollama доступен. Модель `{self.model}` найдена." if model_exists else (
                f"Ollama доступен, но модель `{self.model}` не найдена. Выполните `ollama pull {self.model}`."
            ),
        }
