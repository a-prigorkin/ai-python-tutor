"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.db import init_db
from app.i18n import LocalizedJSONMiddleware, request_language
from app.routers import chat, code_tools, exercises, pages, progress, python_tools, settings
from app.schemas import HealthResponse
from app.services.settings_service import ensure_defaults
from app.services.ollama_service import OllamaServiceError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database and seed default rows."""

    init_db()
    ensure_defaults()
    yield


app = FastAPI(
    title="Python Teacher",
    dependencies=[Depends(request_language)],
    description="Local Python tutor powered by FastAPI, SQLite, and Ollama.",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(LocalizedJSONMiddleware)


@app.exception_handler(OllamaServiceError)
async def ollama_error_handler(request, exc: OllamaServiceError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")

app.include_router(pages.router)
app.include_router(chat.router)
app.include_router(code_tools.router)
app.include_router(exercises.router)
app.include_router(progress.router)
app.include_router(python_tools.router)
app.include_router(settings.router)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Health check endpoint."""

    return HealthResponse(status="ok", app="python-teacher")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> RedirectResponse:
    return RedirectResponse(url="/static/icons/favicon.svg")


@app.get("/apple-touch-icon.png", include_in_schema=False)
def apple_touch_icon() -> RedirectResponse:
    return RedirectResponse(url="/static/icons/apple-touch-icon.svg")


@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
def apple_touch_icon_precomposed() -> RedirectResponse:
    return RedirectResponse(url="/static/icons/apple-touch-icon.svg")
