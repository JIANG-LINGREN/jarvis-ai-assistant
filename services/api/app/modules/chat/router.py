import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.deps import TenantDep
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.chat.schemas import MessageOut, SendMessageRequest, SessionOut
from app.modules.chat.service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.post("/sessions", response_model=SessionOut)
async def create_session(ctx: TenantDep, session: SessionDep) -> SessionOut:
    chat_session = ChatSession(tenant_id=ctx.tenant_id, user_id=ctx.user_id)
    session.add(chat_session)
    await session.commit()
    await session.refresh(chat_session)
    return SessionOut(
        id=chat_session.id,
        title=chat_session.title,
        created_at=chat_session.created_at,
        updated_at=chat_session.updated_at,
    )


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(ctx: TenantDep, session: SessionDep) -> list[SessionOut]:
    result = await session.execute(
        select(ChatSession)
        .where(ChatSession.tenant_id == ctx.tenant_id, ChatSession.user_id == ctx.user_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(50)
    )
    return [
        SessionOut(id=s.id, title=s.title, created_at=s.created_at, updated_at=s.updated_at)
        for s in result.scalars().all()
    ]


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
async def list_messages(
    session_id: str, ctx: TenantDep, session: SessionDep
) -> list[MessageOut]:
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id, ChatMessage.tenant_id == ctx.tenant_id)
        .order_by(ChatMessage.created_at)
    )
    return [
        MessageOut(
            id=m.id, role=m.role, content=m.content, sentiment=m.sentiment,
            citations=m.citations, created_at=m.created_at,
        )
        for m in result.scalars().all()
    ]


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: str, body: SendMessageRequest, ctx: TenantDep, session: SessionDep
) -> StreamingResponse:
    """SSE 流式对话。事件：delta / citations / tool / done / error"""

    async def event_stream():
        try:
            # 惰性构造：LLM 未配置时在此抛 RuntimeError，转为 SSE error 事件而非 500
            service = ChatService()
            async for event in service.stream_reply(session, ctx, session_id, body.content):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except HTTPException as exc:
            msg = json.dumps({"type": "error", "message": exc.detail}, ensure_ascii=False)
            yield f"data: {msg}\n\n"
        except Exception as exc:  # noqa: BLE001
            msg = json.dumps({"type": "error", "message": f"服务异常: {exc}"}, ensure_ascii=False)
            yield f"data: {msg}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
