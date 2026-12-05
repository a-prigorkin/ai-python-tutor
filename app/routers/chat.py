"""Chat API routes."""

from contextlib import aclosing
import json

import anyio
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.db import get_db
from app.schemas import ChatRequest, ChatResponse, ChatSessionDetailResponse, ChatSessionSummaryRead
from app.services.ollama_service import OllamaServiceError
from app.services.tutor_service import (
    activate_chat_session,
    list_recent_sessions,
    prepare_stream_chat,
    reset_chat,
    send_chat_message,
    serialize_chat_session_detail,
    serialize_chat_session_summary,
    stream_chat_message,
)

router = APIRouter(prefix="/api", tags=["chat"])


class ChatStreamingResponse(StreamingResponse):
    """Monitor disconnects even when upstream has not produced another token.

    Always close the iterator in the task that opened it, including when the
    ASGI send fails. This also supports servers advertising ASGI HTTP 2.4.
    """

    async def __call__(self, scope, receive, send):
        async with anyio.create_task_group() as group:
            async def produce():
                try:
                    await self.stream_response(send)
                except OSError:
                    pass  # ASGI HTTP 2.4 reports a closed socket through send.
                finally:
                    with anyio.CancelScope(shield=True):
                        await self.body_iterator.aclose()
                    group.cancel_scope.cancel()

            group.start_soon(produce)
            await self.listen_for_disconnect(receive)
            group.cancel_scope.cancel()
        if self.background is not None:
            await self.background()


def get_stream_session_factory(db: Session = Depends(get_db)) -> sessionmaker:
    # FastAPI 0.115 closes yield-dependencies before streaming. Retain only the
    # engine, not the request Session; each DB operation gets its own lifetime.
    return sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)


@router.post("/chat/stream", response_class=StreamingResponse, responses={
    200: {"content": {"application/x-ndjson": {}}, "description": "delta/text, done/data (ChatResponse), or error/message/status_code"},
})
async def stream_chat_endpoint(
    payload: ChatRequest, factory: sessionmaker = Depends(get_stream_session_factory),
) -> StreamingResponse:
    try:
        prepared = await run_in_threadpool(prepare_stream_chat, factory, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def events():
        async with aclosing(stream_chat_message(prepared, factory)) as stream:
            async for event in stream:
                yield json.dumps(event, ensure_ascii=False) + "\n"

    return ChatStreamingResponse(events(), media_type="application/x-ndjson", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    try:
        return send_chat_message(db, payload)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/chat/sessions", response_model=list[ChatSessionSummaryRead])
def list_chat_sessions_endpoint(db: Session = Depends(get_db)) -> list[ChatSessionSummaryRead]:
    return [serialize_chat_session_summary(session) for session in list_recent_sessions(db, limit=14)]


@router.post("/chat/sessions/{session_id}/activate", response_model=ChatSessionDetailResponse)
def activate_chat_session_endpoint(session_id: int, db: Session = Depends(get_db)) -> ChatSessionDetailResponse:
    try:
        session = activate_chat_session(db, session_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return serialize_chat_session_detail(session)


@router.post("/reset-chat")
def reset_chat_endpoint(db: Session = Depends(get_db)) -> dict[str, str | ChatSessionSummaryRead]:
    session = reset_chat(db)
    return {
        "message": "Новый диалог создан.",
        "session": serialize_chat_session_summary(session),
    }
