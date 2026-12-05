"""Shared validation at API and runtime boundaries."""

from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx


def normalize_ollama_url(value: str) -> str:
    """Allow HTTP(S), including local hosts and a reverse-proxy path prefix."""
    value = value.strip()
    message = "Адрес Ollama должен быть http(s)://host[:port][/prefix], без логина, query и fragment."
    try:
        if not value or any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
            raise ValueError(message)
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"} or not parts.hostname
            or parts.username is not None or parts.password is not None
            or "?" in value or "#" in value or parts.netloc.endswith(":")
            or (parts.port is not None and not 1 <= parts.port <= 65535)
        ):
            raise ValueError(message)
        url = httpx.URL(value)
        if not url.host or "%" in parts.netloc:
            raise ValueError(message)
    except (ValueError, httpx.InvalidURL) as exc:
        raise ValueError(message) from exc
    return str(url).rstrip("/")


def as_utc(value: datetime) -> datetime:
    # Historical SQLite values were written by datetime.utcnow().
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
