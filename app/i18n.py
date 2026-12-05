"""Shared source-keyed UI catalog. User/model content and runtime output are opaque."""
from contextvars import ContextVar
from functools import lru_cache
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from fastapi import Depends, Header, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import LanguageCode

current_language: ContextVar[str | None] = ContextVar("language", default=None)
CATALOG_PATH = Path(__file__).parent / "static/locales/messages.json"


@lru_cache
def catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


@lru_cache
def patterns():
    result = []
    for source, entry in catalog().items():
        keys = re.findall(r"\{(\w+)\}", source)
        if keys:
            chunks = re.split(r"\{\w+\}", source)
            regex = "^" + "(.+?)".join(re.escape(part) for part in chunks) + "$"
            result.append((re.compile(regex), source, keys, entry))
    result.sort(key=lambda item: len(re.sub(r"\{\w+\}", "", item[1])), reverse=True)
    return result


def t(source: str, language: str | None = None, **params) -> str:
    language = language or current_language.get() or "ru"
    key = normalize(source)
    entry = catalog().get(key)
    if entry is None:
        for regex, pattern, names, candidate in patterns():
            match = regex.fullmatch(key)
            if match:
                entry = candidate
                params = {**dict(zip(names, match.groups())), **params}
                key = pattern
                break
    if entry is None:
        return source
    value = entry.get(language, entry.get("ru", key))
    for name, replacement in params.items():
        value = value.replace("{" + name + "}", str(replacement))
    return value


async def request_language(request: Request, db: Session = Depends(get_db),
                           x_app_language: LanguageCode | None = Header(default=None)):
    from app.services.settings_service import get_app_settings
    language = x_app_language or get_app_settings(db).language
    request.state.language = language
    token = current_language.set(language)
    try:
        yield language
    finally:
        current_language.reset(token)


class UITranslator(HTMLParser):
    """Translate only owned UI; explicit boundaries protect database/model values."""
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    opaque = {"script", "style", "pre", "code", "textarea"}

    def __init__(self, language):
        super().__init__(convert_charrefs=False)
        self.language, self.stack, self.parts = language, [], []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        skip = (self.stack[-1][1] if self.stack else False) or tag in self.opaque or "data-i18n-skip" in values
        new_attrs = []
        for name, value in attrs:
            if value is not None and not (self.stack and self.stack[-1][1]) and name in {"placeholder", "title", "aria-label", "data-suggestion", "data-tool-label"}:
                value = t(value, self.language)
            if tag == "meta" and values.get("name") == "description" and name == "content":
                value = t(value, self.language)
            new_attrs.append(name if value is None else f'{name}="{escape(value, quote=True)}"')
        self.parts.append("<" + tag + (" " if new_attrs else "") + " ".join(new_attrs) + ">")
        if tag not in self.void:
            self.stack.append((tag, skip))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.stack.pop()
            self.parts.append(f"</{tag}>")

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if not (self.stack and self.stack[-1][1]):
            translated = t(unescape(data), self.language)
            if translated != unescape(data):
                prefix = re.match(r"^\s*", data)[0]
                suffix = re.search(r"\s*$", data)[0]
                data = prefix + escape(translated, quote=False) + suffix
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")


class LocalizedTemplates(Jinja2Templates):
    def TemplateResponse(self, *args, **kwargs):
        context = kwargs.setdefault("context", {})
        language = current_language.get() or "ru"
        context.update(ui_language=language, ui_catalog=catalog())
        response = super().TemplateResponse(*args, **kwargs)
        parser = UITranslator(language)
        parser.feed(response.body.decode("utf-8"))
        response.body = "".join(parser.parts).encode("utf-8")
        response.headers["content-length"] = str(len(response.body))
        return response


def translate_service_fields(value, language):
    """These keys contain application-owned status text, never saved conversations."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"message", "detail", "msg", "current_level"} and isinstance(item, str):
                value[key] = t(item.removeprefix("Value error, "), language)
            elif key == "issues" and isinstance(item, list):
                value[key] = [t(text, language) if isinstance(text, str) else text for text in item]
            elif isinstance(item, (dict, list)):
                translate_service_fields(item, language)
    elif isinstance(value, list):
        for item in value:
            translate_service_fields(item, language)
    return value


class LocalizedJSONMiddleware:
    """Translate small JSON API envelopes; leave NDJSON streaming completely intact."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start, chunks, translate = None, [], False

        async def localized_send(event):
            nonlocal start, translate
            if event["type"] == "http.response.start":
                headers = dict(event["headers"])
                translate = headers.get(b"content-type", b"").startswith(b"application/json")
                if translate:
                    start = event
                    return
            if event["type"] == "http.response.body" and translate:
                chunks.append(event.get("body", b""))
                if event.get("more_body"):
                    return
                language = scope.get("state", {}).get("language", "ru")
                body = json.dumps(translate_service_fields(json.loads(b"".join(chunks)), language), ensure_ascii=False).encode()
                start["headers"] = [(k, v) for k, v in start["headers"] if k != b"content-length"] + [(b"content-length", str(len(body)).encode())]
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return
            await send(event)
        await self.app(scope, receive, localized_send)
