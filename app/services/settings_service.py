"""Settings and profile management."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import AppSettingsModel, StudentProfile
from app.schemas import SettingsRead, SettingsUpdateRequest


def ensure_defaults(db: Session | None = None) -> None:
    """Ensure the database has one settings row and one profile row."""

    owns_session = db is None
    session = db or SessionLocal()
    env_settings = get_settings()

    try:
        profile = session.scalar(select(StudentProfile).limit(1))
        if profile is None:
            session.add(
                StudentProfile(
                    name="Друг",
                    level="Новичок",
                    goal="Научиться писать простые программы на Python",
                )
            )

        app_settings = session.scalar(select(AppSettingsModel).limit(1))
        if app_settings is None:
            session.add(
                AppSettingsModel(
                    ollama_base_url=env_settings.ollama_base_url,
                    ollama_model=env_settings.ollama_model,
                    temperature=env_settings.default_temperature,
                    max_tokens=env_settings.default_max_tokens,
                    very_simple_mode=env_settings.very_simple_mode,
                )
            )

        session.commit()
    finally:
        if owns_session:
            session.close()


def get_profile(db: Session) -> StudentProfile:
    """Return the stored student profile."""

    profile = db.scalar(select(StudentProfile).limit(1))
    assert profile is not None
    return profile


def get_app_settings(db: Session) -> AppSettingsModel:
    """Return app settings row."""

    app_settings = db.scalar(select(AppSettingsModel).limit(1))
    assert app_settings is not None
    return app_settings


def get_settings_read(db: Session) -> SettingsRead:
    """Return combined profile and app settings."""

    profile = get_profile(db)
    app_settings = get_app_settings(db)
    return SettingsRead(
        language=app_settings.language,
        student_name=profile.name,
        student_level=profile.level,
        learning_goal=profile.goal,
        ollama_model=app_settings.ollama_model,
        ollama_base_url=app_settings.ollama_base_url,
        temperature=app_settings.temperature,
        max_tokens=app_settings.max_tokens,
        very_simple_mode=app_settings.very_simple_mode,
    )


def update_settings(db: Session, payload: SettingsUpdateRequest) -> SettingsRead:
    """Update profile and app settings from request payload."""

    profile = get_profile(db)
    app_settings = get_app_settings(db)

    profile.name = payload.student_name
    profile.level = payload.student_level
    profile.goal = payload.learning_goal

    app_settings.ollama_model = payload.ollama_model
    app_settings.ollama_base_url = payload.ollama_base_url
    app_settings.temperature = payload.temperature
    app_settings.max_tokens = payload.max_tokens
    app_settings.very_simple_mode = payload.very_simple_mode
    if payload.language is not None:
        app_settings.language = payload.language

    db.add(profile)
    db.add(app_settings)
    db.commit()
    db.refresh(profile)
    db.refresh(app_settings)
    return get_settings_read(db)

