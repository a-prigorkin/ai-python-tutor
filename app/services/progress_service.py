"""Progress calculations."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ChatMessage, ChatSession, CodeExecution, Exercise, ExerciseAttempt
from app.schemas import ProgressResponse


def calculate_level(messages_count: int, completed_count: int, successful_runs_count: int) -> str:
    """Map simple stats to a friendly progress label."""

    score = messages_count + completed_count * 6 + successful_runs_count * 3
    if score >= 70:
        return "Уже решаю сам"
    if score >= 35:
        return "Двигаюсь вперед"
    return "Первые шаги"


def get_progress_summary(db: Session) -> ProgressResponse:
    """Return summary progress stats for the dashboard."""

    messages_count = db.scalar(select(func.count(ChatMessage.id))) or 0
    dialogs_count = db.scalar(select(func.count(ChatSession.id))) or 0
    exercises_count = db.scalar(select(func.count(Exercise.id))) or 0
    solution_attempts_count = db.scalar(select(func.count(ExerciseAttempt.id))) or 0
    completed_exercises_count = (
        db.scalar(select(func.count(func.distinct(ExerciseAttempt.exercise_id))).where(ExerciseAttempt.is_correct.is_(True))) or 0
    )
    correct_attempts_count = db.scalar(
        select(func.count(ExerciseAttempt.id)).where(ExerciseAttempt.is_correct.is_(True))
    ) or 0
    code_runs_count = db.scalar(select(func.count(CodeExecution.id))) or 0
    successful_code_runs_count = (
        db.scalar(select(func.count(CodeExecution.id)).where(CodeExecution.success.is_(True))) or 0
    )

    exercise_topics = list(db.scalars(select(Exercise.topic).order_by(Exercise.created_at.desc()).limit(5)))
    session_titles = list(
        db.scalars(
            select(ChatSession.title)
            .where(ChatSession.title != "Новый диалог")
            .order_by(func.coalesce(ChatSession.last_message_at, ChatSession.created_at).desc())
            .limit(3)
        )
    )

    recent_topics: list[str] = []
    for item in [*exercise_topics, *session_titles]:
        if item and item not in recent_topics:
            recent_topics.append(item)

    return ProgressResponse(
        messages_count=messages_count,
        dialogs_count=dialogs_count,
        exercises_count=exercises_count,
        completed_exercises_count=completed_exercises_count,
        correct_attempts_count=correct_attempts_count,
        solution_attempts_count=solution_attempts_count,
        code_runs_count=code_runs_count,
        successful_code_runs_count=successful_code_runs_count,
        current_level=calculate_level(messages_count, completed_exercises_count, successful_code_runs_count),
        recent_topics=recent_topics[:6],
    )
