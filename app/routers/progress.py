"""Progress API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import ProgressResponse
from app.services.progress_service import get_progress_summary

router = APIRouter(prefix="/api", tags=["progress"])


@router.get("/progress", response_model=ProgressResponse)
def progress_endpoint(db: Session = Depends(get_db)) -> ProgressResponse:
    return get_progress_summary(db)

