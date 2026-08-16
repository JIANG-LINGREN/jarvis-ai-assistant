import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import async_session_factory, get_db_session
from app.core.deps import TenantDep
from app.core.logging import get_logger
from app.core.metrics import ERRORS
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.chat.providers import LLMNotConfiguredError
from app.modules.chat.schemas import MessageOut, SendMessageRequest, SessionOut
from app.modules.chat.service import ChatService

log = get_logger(__name__)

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
    # M5-5：对话限流（Redis 固定窗口，按租户+用户）；在 SSE 流启动前拦截，
    # 生成器结构不受影响。Redis 不可用时 allow 抛错 → 500，拒绝服务优于放开。
    from app.core.limiter import get_chat_limiter
    from app.core.redis import get_redis

    limiter = get_chat_limiter(get_redis())
    if not await limiter.allow(f"{ctx.tenant_id}:{ctx.user_id}:chat"):
        log.warning("chat.rate_limited", user_id=ctx.user_id, tenant_id=ctx.tenant_id)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "对话过于频繁，请稍后再试",
            headers={"Retry-After": str(limiter.window_seconds)},
        )

    # I-1 归属校验前置（spec 契约：越权/不存在 → HTTP 404）：必须放在
    # StreamingResponse 之外、provider 构造之前。若放在生成器内，未配置 LLM 时
    # ChatService() 构造抛 RuntimeError 会先于归属校验，跨租户消息退化成 SSE
    # error 事件，丢失 404 契约。service.stream_reply 内保留同一校验作纵深防御。
    chat_session = await session.get(ChatSession, session_id)
    if chat_session is None or chat_session.tenant_id != ctx.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "session not found")

    async def event_stream():
        # 流专用 session：yield-dependency 的 teardown 发生在 SSE 生成器启动之前，
        # request-scoped session 只服务 pre-stream 的 auth；生成器自行持有 session，
        # 断连时经 GeneratorExit 的 async with 正确关闭连接。
        async with async_session_factory()() as stream_session:
            try:
                # 惰性构造：LLM 未配置时在此抛 LLMNotConfiguredError，转为 SSE error 事件而非 500
                service = ChatService()
                async for event in service.stream_reply(
                    stream_session, ctx, session_id, body.content
                ):
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            except HTTPException as exc:
                msg = json.dumps({"type": "error", "message": exc.detail}, ensure_ascii=False)
                yield f"data: {msg}\n\n"
            except Exception as exc:  # noqa: BLE001
                # 完整异常只进日志，SSE 下发分类消息：已知「LLM 未配置」→ 可行动
                # 文案；其余 → 通用文案（绝不泄漏异常内部细节，只按类型二分类）。
                # SSE 错误以 200 发出，HTTP 中间件不感知，必须在此计入手动错误
                # 指标，否则默认部署（无 LLM）下 jarvis_errors_total 恒为 0。
                ERRORS.labels("chat").inc()
                log.error("chat.stream_error", exc_info=exc)
                if isinstance(exc, LLMNotConfiguredError):
                    message = "LLM 未配置：请设置 JARVIS_LLM_BASE_URL 与 JARVIS_LLM_API_KEY"
                else:
                    message = "服务异常，请稍后重试"
                msg = json.dumps({"type": "error", "message": message}, ensure_ascii=False)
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
