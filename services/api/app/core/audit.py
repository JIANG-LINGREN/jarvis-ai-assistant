from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext


async def write_audit(
    session: AsyncSession, ctx: TenantContext, action: str,
    resource_type: str, resource_id: str | None = None,
    detail: dict[str, Any] | None = None, ip: str | None = None, user_agent: str | None = None,
) -> None:
    """追加写审计日志。模型由 M5-1 任务创建，此函数在 M5-1 后启用；在此之前为 no-op 占位。"""
    try:
        from app.modules.admin.models import AuditLog
    except ImportError:
        return
    entry = AuditLog(
        tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action,
        resource_type=resource_type, resource_id=resource_id,
        detail=detail, ip=ip, user_agent=user_agent,
    )
    session.add(entry)
    await session.flush()
