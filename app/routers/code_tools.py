"""Code tool API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import CodeRequest, CodeResponse
from app.services.ollama_service import OllamaServiceError
from app.services.tutor_service import run_code_task

router = APIRouter(prefix="/api/code", tags=["code"])


@router.post("/explain", response_model=CodeResponse)
def explain_code(payload: CodeRequest, db: Session = Depends(get_db)) -> CodeResponse:
    try:
        return run_code_task(db, payload.code, "explain")
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/debug", response_model=CodeResponse)
def debug_code(payload: CodeRequest, db: Session = Depends(get_db)) -> CodeResponse:
    try:
        return run_code_task(db, payload.code, "debug")
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/simplify", response_model=CodeResponse)
def simplify_code(payload: CodeRequest, db: Session = Depends(get_db)) -> CodeResponse:
    try:
        return run_code_task(db, payload.code, "simplify")
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/line-by-line", response_model=CodeResponse)
def line_by_line(payload: CodeRequest, db: Session = Depends(get_db)) -> CodeResponse:
    try:
        return run_code_task(db, payload.code, "line-by-line")
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

