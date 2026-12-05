"""Page routes."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from app.i18n import LocalizedTemplates
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.exercise_service import list_recent_exercises
from app.services.progress_service import get_progress_summary
from app.services.settings_service import get_settings_read
from app.services.tutor_service import (
    get_active_session,
    list_recent_sessions,
    serialize_chat_message,
    serialize_chat_session_summary,
)

router = APIRouter()
templates = LocalizedTemplates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def asset_version(path: str) -> int:
    """Refresh browser caches when an interface asset changes."""
    return (Path(__file__).resolve().parent.parent / "static" / path).stat().st_mtime_ns


templates.env.globals["asset_version"] = asset_version


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "request": request,
            "active_page": "home",
            "page_title": "Python Teacher",
        },
    )


@router.get("/chat", response_class=HTMLResponse)
def chat_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    session = get_active_session(db)
    settings = get_settings_read(db)
    messages = [serialize_chat_message(message) for message in session.messages]
    recent_sessions = [serialize_chat_session_summary(item) for item in list_recent_sessions(db, limit=14)]
    max_recent_session_messages = max((item.message_count for item in recent_sessions), default=1)
    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={
            "request": request,
            "active_page": "chat",
            "page_title": "Чат с учителем",
            "messages": messages,
            "active_session": serialize_chat_session_summary(session),
            "recent_sessions": recent_sessions,
            "max_recent_session_messages": max_recent_session_messages,
            "settings_data": settings.model_dump(),
        },
    )


@router.get("/code", response_class=HTMLResponse)
def code_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="code.html",
        context={
            "request": request,
            "active_page": "code",
            "page_title": "Работа с кодом",
        },
    )


@router.get("/exercises", response_class=HTMLResponse)
def exercises_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="exercises.html",
        context={
            "request": request,
            "active_page": "exercises",
            "page_title": "Упражнения",
            "recent_exercises": list_recent_exercises(db),
        },
    )


@router.get("/progress", response_class=HTMLResponse)
def progress_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    progress = get_progress_summary(db)
    return templates.TemplateResponse(
        request=request,
        name="progress.html",
        context={
            "request": request,
            "active_page": "progress",
            "page_title": "Прогресс",
            "progress": progress,
        },
    )


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    settings = get_settings_read(db)
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "request": request,
            "active_page": "settings",
            "page_title": "Настройки",
            "settings_data": settings,
        },
    )
