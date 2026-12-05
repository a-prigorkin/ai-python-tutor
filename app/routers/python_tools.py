"""Python runner API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ChatSession
from app.schemas import PythonCheckResponse, PythonRunRequest, PythonRunResponse
from app.services.python_runner import check_python_code, run_python_code, store_code_execution

router = APIRouter(prefix="/api/python", tags=["python"])


@router.post("/check", response_model=PythonCheckResponse)
def check_python_endpoint(payload: PythonRunRequest) -> PythonCheckResponse:
    result = check_python_code(payload.code)
    if result.status in {"unavailable", "cleanup_failed", "invalid_check"}:
        raise HTTPException(status_code=503, detail=result.message)
    return result


@router.post("/run", response_model=PythonRunResponse)
def run_python_endpoint(payload: PythonRunRequest, db: Session = Depends(get_db)) -> PythonRunResponse:
    if payload.session_id is not None and db.get(ChatSession, payload.session_id) is None:
        raise HTTPException(status_code=404, detail="Диалог не найден.")
    result = run_python_code(payload.code)
    if result.status in {"unavailable", "cleanup_failed", "invalid_check"}:
        raise HTTPException(status_code=503, detail=result.message)
    execution = store_code_execution(
        db,
        code=payload.code,
        result=result,
        source=payload.source,
        session_id=payload.session_id,
    )
    result.execution_id = execution.id
    return result
