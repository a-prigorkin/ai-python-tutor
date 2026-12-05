"""Utility helpers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import escape

import bleach
from markdown_it import MarkdownIt

ALLOWED_TAGS = [
    "a",
    "blockquote",
    "br",
    "code",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "hr",
    "li",
    "ol",
    "p",
    "pre",
    "strong",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
]
ALLOWED_ATTRIBUTES = {"a": ["href", "title", "rel", "target"], "code": ["class"], "pre": ["class"]}

markdown = MarkdownIt("commonmark", {"breaks": True, "html": False, "linkify": True}).enable("table")

PYTHON_MARKDOWN_LANGUAGES = {"python", "py"}


@dataclass(frozen=True)
class MarkdownCodeBlock:
    language: str
    code: str


def render_markdown(text: str) -> str:
    """Render Markdown to safe HTML."""

    raw_html = markdown.render(text)
    return bleach.clean(raw_html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, strip=True)


def extract_markdown_code_blocks(text: str, languages: set[str] | None = None) -> list[MarkdownCodeBlock]:
    """Extract fenced or indented code blocks from markdown text."""

    normalized_languages = {item.lower() for item in languages} if languages else None
    result: list[MarkdownCodeBlock] = []

    for token in markdown.parse(text):
        if token.type not in {"fence", "code_block"}:
            continue

        language = ""
        if token.info:
            language = token.info.strip().split()[0].lower()

        if normalized_languages and language not in normalized_languages:
            continue

        result.append(MarkdownCodeBlock(language=language, code=token.content))

    return result


def extract_python_code_blocks(text: str) -> list[MarkdownCodeBlock]:
    """Return Python fenced code blocks from markdown."""

    return extract_markdown_code_blocks(text, PYTHON_MARKDOWN_LANGUAGES)


def friendly_ollama_error(message: str, model: str) -> str:
    """Return user-friendly Ollama error message."""

    lowered = message.lower()
    if "not found" in lowered or "model" in lowered and "pull" in lowered:
        return (
            f"Не удалось найти модель `{model}`. "
            f"Сначала выполните команду `ollama pull {model}`, затем попробуйте снова."
        )
    if "connect" in lowered or "refused" in lowered or "timed out" in lowered:
        return (
            "Не удалось подключиться к Ollama. "
            "Проверьте, что сервис запущен командой `ollama serve`."
        )
    return f"Ollama временно недоступен: {message}"


def make_session_title(message: str, max_length: int = 48) -> str:
    """Create short chat title from the first user message."""

    cleaned = re.sub(r"\s+", " ", message).strip()
    if len(cleaned) <= max_length:
        return cleaned
    return cleaned[: max_length - 1].rstrip() + "…"


def extract_json_object(text: str) -> dict:
    """Extract a JSON object from a text response."""

    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", text, re.DOTALL)
        if not match:
            raise ValueError("JSON object not found in model response.")
        data = json.loads(match.group(1))
    if not isinstance(data, dict):
        raise ValueError("Model response must be a JSON object.")
    return data


def text_to_html(text: str) -> str:
    """Convert plain text to simple HTML paragraphs."""

    return f'<p style="white-space: pre-wrap">{escape(text)}</p>'
