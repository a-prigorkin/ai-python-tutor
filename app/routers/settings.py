"""Settings API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.schemas import (
    ModelSelectionRequest, OllamaModelsResponse, OllamaStatusResponse,
    SettingsRead, SettingsResponse, SettingsUpdateRequest,
    OllamaURL,
    LanguageSelectionRequest,
)
from app.services.ollama_service import OllamaService, OllamaServiceError
from app.services.settings_service import get_app_settings, get_settings_read, update_settings

router = APIRouter(prefix="/api", tags=["settings"])


@router.patch("/settings/language", response_model=SettingsResponse)
def select_language_endpoint(payload: LanguageSelectionRequest, db: Session = Depends(get_db)) -> SettingsResponse:
    settings = get_app_settings(db)
    settings.language = payload.language
    db.commit()
    return SettingsResponse(settings=get_settings_read(db), message="Язык сохранён.")


@router.get("/settings", response_model=SettingsRead)
def get_settings_endpoint(db: Session = Depends(get_db)) -> SettingsRead:
    return get_settings_read(db)


@router.post("/settings", response_model=SettingsResponse)
def update_settings_endpoint(
    payload: SettingsUpdateRequest,
    db: Session = Depends(get_db),
) -> SettingsResponse:
    settings = update_settings(db, payload)
    return SettingsResponse(settings=settings, message="Настройки сохранены.")


@router.get("/ollama/models", response_model=OllamaModelsResponse)
def ollama_models_endpoint(
    base_url: OllamaURL | None = Query(default=None, min_length=1, max_length=255),
    db: Session = Depends(get_db),
) -> OllamaModelsResponse:
    settings = get_settings_read(db)
    runtime = get_settings()
    service = OllamaService(
        base_url=base_url or settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=runtime.ollama_timeout,
        num_ctx=runtime.ollama_num_ctx,
    )
    try:
        memory = service.list_models_with_memory()
    except OllamaServiceError as exc:
        return OllamaModelsResponse(
            available=False, models=[], current_model=settings.ollama_model, message=exc.message,
        )
    return OllamaModelsResponse(
        available=True, models=list(memory), memory=memory, current_model=settings.ollama_model,
        message="" if memory else "Скачанных моделей пока нет. Скачайте модель в Ollama и обновите список.",
    )


@router.patch("/settings/model", response_model=SettingsResponse)
def select_model_endpoint(
    payload: ModelSelectionRequest,
    db: Session = Depends(get_db),
) -> SettingsResponse:
    app_settings = get_app_settings(db)
    model = payload.ollama_model.strip()
    service = OllamaService(
        base_url=app_settings.ollama_base_url, model=model, timeout=get_settings().ollama_timeout,
    )
    try:
        models = service.list_models()
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if model not in models and ":" not in model:
        model = f"{model}:latest"
    if model not in models:
        raise HTTPException(status_code=404, detail="Эта модель больше не доступна. Обновите список скачанных моделей.")
    app_settings.ollama_model = model
    db.commit()
    return SettingsResponse(settings=get_settings_read(db), message="Модель выбрана.")


@router.get("/ollama/status", response_model=OllamaStatusResponse)
def ollama_status_endpoint(db: Session = Depends(get_db)) -> OllamaStatusResponse:
    settings = get_settings_read(db)
    timeout = get_settings().ollama_timeout
    service = OllamaService(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=timeout,
    )
    status_data = service.status()
    return OllamaStatusResponse(**status_data)
