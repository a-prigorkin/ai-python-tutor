"""Exercise API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import (
    ExerciseCheckRequest,
    ExerciseCheckResponse,
    ExerciseGenerateRequest,
    ExerciseGenerateResponse,
)
from app.services.exercise_service import check_exercise, generate_exercise
from app.services.ollama_service import OllamaServiceError

router = APIRouter(prefix="/api/exercises", tags=["exercises"])


@router.post("/generate", response_model=ExerciseGenerateResponse)
def generate_exercise_endpoint(
    payload: ExerciseGenerateRequest,
    db: Session = Depends(get_db),
) -> ExerciseGenerateResponse:
    try:
        return generate_exercise(db, payload)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/check", response_model=ExerciseCheckResponse)
def check_exercise_endpoint(
    payload: ExerciseCheckRequest,
    db: Session = Depends(get_db),
) -> ExerciseCheckResponse:
    try:
        return check_exercise(db, payload.exercise_id, payload.solution)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

