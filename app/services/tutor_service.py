"""Chat and code tutoring services."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
import logging

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.i18n import current_language, t
from app.models import ChatMessage, ChatSession, CodeExecution, utcnow
from app.prompts import (
    build_chat_user_prompt,
    build_code_debug_prompt,
    build_code_explain_prompt,
    build_code_simplify_prompt,
    build_line_by_line_prompt,
    build_tutor_system_prompt,
)
from app.schemas import (
    ChatCodeBlockRead,
    ChatMessageRead,
    ChatRequest,
    ChatResponse,
    ChatSessionDetailResponse,
    ChatSessionSummaryRead,
    CodeResponse,
)
from app.services.ollama_service import OllamaService, OllamaServiceError
from app.services.settings_service import get_app_settings, get_settings_read
from app.utils import extract_python_code_blocks, make_session_title, render_markdown, text_to_html

logger = logging.getLogger(__name__)


def get_ollama_service(db: Session) -> OllamaService:
    """Create Ollama service from saved settings."""

    app_settings = get_app_settings(db)
    runtime = get_settings()
    return OllamaService(
        base_url=app_settings.ollama_base_url,
        model=app_settings.ollama_model,
        timeout=runtime.ollama_timeout,
        num_ctx=runtime.ollama_num_ctx,
        keep_alive=runtime.ollama_keep_alive,
        think=runtime.ollama_think,
    )


def get_active_session(db: Session) -> ChatSession:
    """Return current active chat session, creating one if needed."""

    session = db.scalar(
        select(ChatSession).where(ChatSession.is_active.is_(True)).order_by(ChatSession.created_at.desc())
    )
    if session:
        return session

    session = ChatSession(title="Новый диалог", is_active=True)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def list_recent_sessions(db: Session, limit: int = 6) -> list[ChatSession]:
    """Return recent chat sessions."""

    return list(
        db.scalars(select(ChatSession).order_by(
            func.coalesce(ChatSession.last_message_at, ChatSession.created_at).desc(), ChatSession.id.desc(),
        ).limit(limit))
    )


def get_chat_session(db: Session, session_id: int) -> ChatSession:
    """Return a chat session by id."""

    session = db.get(ChatSession, session_id)
    if session is None:
        raise ValueError("Диалог не найден.")
    return session


def activate_chat_session(db: Session, session_id: int) -> ChatSession:
    """Mark one session as active and deactivate the rest."""

    session = get_chat_session(db, session_id)
    db.execute(update(ChatSession).where(ChatSession.is_active.is_(True)).values(is_active=False))
    session.is_active = True
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def reset_chat(db: Session) -> ChatSession:
    """Deactivate old chat sessions and create a fresh one."""

    db.execute(update(ChatSession).where(ChatSession.is_active.is_(True)).values(is_active=False))
    session = ChatSession(title="Новый диалог", is_active=True)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def serialize_chat_message(message: ChatMessage) -> ChatMessageRead:
    """Convert ORM message to API/UI schema with extracted Python code blocks."""

    code_blocks = [
        ChatCodeBlockRead(language=block.language or "python", code=block.code)
        for block in extract_python_code_blocks(message.content)
    ]
    return ChatMessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        rendered_html=text_to_html(message.content) if message.role == "user" else message.rendered_html,
        code_blocks=code_blocks,
        created_at=message.created_at,
    )


def serialize_chat_session_summary(session: ChatSession) -> ChatSessionSummaryRead:
    """Convert ORM session to lightweight summary."""

    return ChatSessionSummaryRead(
        id=session.id,
        title=session.title,
        is_active=session.is_active,
        created_at=session.created_at,
        updated_at=session.updated_at,
        last_message_at=session.last_message_at,
        message_count=session.message_count,
    )


def serialize_chat_session_detail(session: ChatSession) -> ChatSessionDetailResponse:
    """Return session detail with serialized messages."""

    return ChatSessionDetailResponse(
        session=serialize_chat_session_summary(session),
        messages=[serialize_chat_message(message) for message in session.messages],
    )


def send_chat_message(db: Session, payload: ChatRequest) -> ChatResponse:
    """Send a message to the tutor and store chat history."""

    factory = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    prepared = prepare_stream_chat(factory, payload)
    response_text = prepared.service.chat(
        system_prompt=prepared.system_prompt,
        messages=prepared.messages,
        temperature=prepared.temperature,
        max_tokens=prepared.max_tokens,
    )
    return _save_stream_reply(factory, prepared, response_text)


def save_chat_reply(db: Session, session_id: int, message: str, response_text: str, expected_message_id: int | None = None) -> ChatResponse:
    """Persist a complete pair in one transaction to the original conversation."""
    now = utcnow()
    if expected_message_id is not None:
        # The conditional UPDATE and both inserts share one write transaction.
        # Concurrent replies to the same snapshot cannot both be committed.
        changed = db.execute(update(ChatSession).where(
            ChatSession.id == session_id,
            ~exists().where(ChatMessage.session_id == session_id, ChatMessage.id > expected_message_id),
        ).values(last_message_at=now, updated_at=now).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            db.rollback()
            raise OllamaServiceError("Диалог изменился в другой вкладке. Откройте его заново и повторите сообщение.", 409)
    session = get_chat_session(db, session_id)
    session.last_message_at = now
    session.updated_at = now
    if not session.message_count:
        session.title = make_session_title(message)

    user_message = ChatMessage(
        session_id=session.id,
        role="user",
        content=message,
        rendered_html=text_to_html(message),
    )
    assistant_message = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=response_text,
        rendered_html=render_markdown(response_text),
    )

    db.add(session)
    db.add(user_message)
    db.add(assistant_message)
    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)
    db.refresh(session)

    return ChatResponse(
        session_id=session.id,
        session=serialize_chat_session_summary(session),
        user_message=serialize_chat_message(user_message),
        assistant_message=serialize_chat_message(assistant_message),
    )


@dataclass(frozen=True)
class PreparedChat:
    session_id: int
    message: str
    system_prompt: str
    messages: list[dict[str, str]]
    service: OllamaService
    temperature: float
    max_tokens: int
    expected_message_id: int
    language: str = "ru"


def resolve_chat_input(db: Session, payload: ChatRequest) -> tuple[ChatSession, str]:
    execution = None
    if payload.execution_id is not None:
        execution = db.get(CodeExecution, payload.execution_id)
        if execution is None:
            raise ValueError("Запуск кода не найден.")
    session_id = payload.session_id or (execution.session_id if execution else None)
    session = get_chat_session(db, session_id) if session_id else get_active_session(db)
    message = payload.message
    if execution is not None:
        if execution.session_id is not None and execution.session_id != session.id:
            raise OllamaServiceError("Этот запуск относится к другому диалогу. Откройте исходный диалог.", 409)
        from app.services.python_runner import build_error_explanation_message
        message = build_error_explanation_message(
            execution.code, execution.stderr, execution.stdout, execution.exit_code,
        )
    return session, message


def prepare_stream_chat(factory: sessionmaker, payload: ChatRequest) -> PreparedChat:
    """Snapshot inputs, then release the DB connection before inference."""
    with factory() as db:
        settings = get_settings_read(db)
        session, message = resolve_chat_input(db, payload)
        return PreparedChat(
            session_id=session.id,
            language=current_language.get() or settings.language,
            message=message,
            system_prompt=build_tutor_system_prompt(settings),
            messages=[
                *[{"role": item.role, "content": item.content} for item in session.messages],
                {"role": "user", "content": build_chat_user_prompt(message, payload.quick_action)},
            ],
            service=get_ollama_service(db),
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            expected_message_id=max((item.id for item in session.messages), default=0),
        )


def _save_stream_reply(factory: sessionmaker, prepared: PreparedChat, text: str) -> ChatResponse:
    with factory() as db:
        return save_chat_reply(db, prepared.session_id, prepared.message, text, prepared.expected_message_id)


async def stream_chat_message(prepared: PreparedChat, factory: sessionmaker) -> AsyncIterator[dict]:
    """Cancellation closes the upstream connection; incomplete pairs are never saved."""
    parts: list[str] = []
    completed = False
    try:
        async with aclosing(prepared.service.stream_chat(
            prepared.system_prompt, prepared.messages, prepared.temperature, prepared.max_tokens,
        )) as chunks:
            async for chunk in chunks:
                if chunk.content:
                    parts.append(chunk.content)
                    yield {"type": "delta", "text": chunk.content}
                if chunk.done:
                    completed = True
        if not completed or not "".join(parts).strip():
            raise OllamaServiceError("Ответ Ollama не завершён.", 502)
        result = await run_in_threadpool(_save_stream_reply, factory, prepared, "".join(parts).strip())
        yield {"type": "done", "data": result.model_dump(mode="json")}
    except OllamaServiceError as exc:
        yield {"type": "error", "message": t(exc.message, prepared.language), "status_code": exc.status_code}
    except Exception as exc:
        # SQL exceptions can contain bound message text; log only the class.
        logger.error("chat_stream_failed error_type=%s", type(exc).__name__)
        yield {"type": "error", "message": t("Не удалось завершить и сохранить ответ. Попробуйте ещё раз.", prepared.language), "status_code": 500}


def run_code_task(db: Session, code: str, task: str) -> CodeResponse:
    """Run one of the code explanation tasks."""

    settings = get_settings_read(db)
    service = get_ollama_service(db)

    prompt_builders = {
        "explain": build_code_explain_prompt,
        "debug": build_code_debug_prompt,
        "simplify": build_code_simplify_prompt,
        "line-by-line": build_line_by_line_prompt,
    }
    prompt_builder = prompt_builders[task]

    result_markdown = service.chat(
        system_prompt=build_tutor_system_prompt(settings),
        messages=[{"role": "user", "content": prompt_builder(code)}],
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
    )
    return CodeResponse(result_markdown=result_markdown, result_html=render_markdown(result_markdown))
