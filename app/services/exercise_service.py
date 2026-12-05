"""Exercise generation and evaluation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Exercise, ExerciseAttempt
from app.i18n import t
from app.prompts import (
    build_exercise_check_prompt,
    build_exercise_generation_prompt,
    build_tutor_system_prompt,
)
from app.schemas import (
    ExerciseAttemptRead,
    ExerciseCheckResponse,
    ExerciseGenerateRequest,
    ExerciseGenerateResponse,
    ExerciseRead,
    GeneratedExercise,
    ExerciseGrade,
)
from app.services.ollama_service import OllamaServiceError
from app.services.tutor_service import get_ollama_service
from app.services.settings_service import get_settings_read
from app.utils import extract_json_object, render_markdown


def list_recent_exercises(db: Session, limit: int = 6) -> list[Exercise]:
    """Return recent exercises."""

    return list(db.scalars(select(Exercise).order_by(Exercise.created_at.desc()).limit(limit)))


def get_exercise(db: Session, exercise_id: int) -> Exercise | None:
    """Return exercise by id."""

    return db.get(Exercise, exercise_id)


def generate_exercise(db: Session, payload: ExerciseGenerateRequest) -> ExerciseGenerateResponse:
    """Generate a beginner-friendly exercise and save it."""

    settings = get_settings_read(db)
    service = get_ollama_service(db)
    result = service.chat(
        system_prompt=build_tutor_system_prompt(settings),
        messages=[
            {
                "role": "user",
                "content": build_exercise_generation_prompt(payload.topic, payload.difficulty, settings),
            }
        ],
        temperature=min(settings.temperature + 0.1, 0.8),
        max_tokens=settings.max_tokens,
        format=GeneratedExercise.model_json_schema(),
    )

    try:
        data = GeneratedExercise.model_validate(extract_json_object(result))
    except ValueError as exc:
        raise OllamaServiceError("Модель вернула некорректное задание. Попробуйте создать его ещё раз.", 502) from exc
    exercise = Exercise(
        **data.model_dump(), difficulty=payload.difficulty, topic=payload.topic,
    )
    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return ExerciseGenerateResponse(exercise=ExerciseRead.model_validate(exercise))


def check_exercise(db: Session, exercise_id: int, solution: str) -> ExerciseCheckResponse:
    """Check student solution and store feedback."""

    exercise = get_exercise(db, exercise_id)
    if exercise is None:
        raise ValueError("Упражнение не найдено.")

    settings = get_settings_read(db)
    service = get_ollama_service(db)
    result = service.chat(
        system_prompt=build_tutor_system_prompt(settings),
        messages=[
            {
                "role": "user",
                "content": build_exercise_check_prompt(
                    title=exercise.title,
                    description=exercise.description,
                    hint=exercise.hint,
                    solution=solution,
                ),
            }
        ],
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        format=ExerciseGrade.model_json_schema(),
    )

    try:
        data = ExerciseGrade.model_validate(extract_json_object(result))
    except ValueError as exc:
        raise OllamaServiceError(
            "Не удалось получить корректную оценку модели. Решение не оценено; попробуйте проверку ещё раз.", 502,
        ) from exc
    feedback_markdown = data.feedback_markdown
    if data.summary:
        feedback_markdown += f"\n\n**{t('Коротко')}:** {data.summary}"
    if data.next_step:
        feedback_markdown += f"\n\n**{t('Следующий шаг')}:** {data.next_step}"

    attempt = ExerciseAttempt(
        exercise_id=exercise.id,
        solution=solution,
        feedback_markdown=feedback_markdown,
        feedback_html=render_markdown(feedback_markdown),
        is_correct=data.is_correct,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return ExerciseCheckResponse(attempt=ExerciseAttemptRead.model_validate(attempt))
