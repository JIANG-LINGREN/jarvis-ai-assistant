import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.tools.models import OutboxEmail

# rows 只返回前 50 行作为预览；summary 聚合基于全量行。
# 超出上限时 truncated=True，避免「count 与可见行数不可调和」的歧义。
_MAX_ROWS = 50


async def get_time(session: AsyncSession, ctx: TenantContext, args: dict) -> dict:
    return {"datetime": datetime.now(UTC).isoformat()}


async def calculator(session: AsyncSession, ctx: TenantContext, args: dict) -> dict:
    expr = str(args.get("expression", ""))
    if not expr.strip():
        raise ValueError("expression required")
    if len(expr) > 100:
        raise ValueError("expression too long")
    # 白名单：仅允许数字与基本运算符
    if not all(ch in "0123456789+-*/(). %" for ch in expr):
        raise ValueError("invalid expression")
    try:
        value = eval(expr, {"__builtins__": {}}, {"math": math})  # noqa: B307, S307
        return {"result": value}
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"evaluation failed: {exc}") from exc


async def send_email(session: AsyncSession, ctx: TenantContext, args: dict) -> dict:
    """演示模式：写入 outbox_emails 表，不真实外发。"""
    to_email = args.get("to_email") or ""
    subject = args.get("subject") or ""
    body = args.get("body") or ""
    if not isinstance(to_email, str) or not isinstance(subject, str) or not isinstance(body, str):
        raise ValueError("invalid email args")
    if "@" not in to_email:
        raise ValueError("invalid email")
    if len(to_email) > 255:
        raise ValueError("email too long")
    if len(subject) > 255:
        raise ValueError("subject too long")
    session.add(OutboxEmail(
        tenant_id=ctx.tenant_id, to_email=to_email, subject=subject, body=body, status="queued",
    ))
    await session.flush()
    await session.commit()
    return {"status": "queued", "to_email": to_email, "subject": subject}


async def demo_sales_query(session: AsyncSession, ctx: TenantContext, args: dict) -> dict:
    """查询演示销售数据（demo_sales 表）：按月/产品/区域过滤。

    summary 聚合基于全量匹配行（不受 _MAX_ROWS 影响）；rows 是前 50 行预览，
    truncated 标记是否截断。同月内多行无稳定排序，预览行序仅供展示。
    """
    from app.modules.tools.models import DemoSale

    stmt = select(DemoSale).where(DemoSale.tenant_id == ctx.tenant_id)
    if args.get("month") is not None:
        try:
            month = int(args["month"])
        except (TypeError, ValueError):
            raise ValueError("invalid month") from None
        if not 1 <= month <= 6:
            raise ValueError("month must be 1-6")
        stmt = stmt.where(DemoSale.month == month)
    if args.get("product"):
        stmt = stmt.where(DemoSale.product == str(args["product"]))
    if args.get("region"):
        stmt = stmt.where(DemoSale.region == str(args["region"]))
    stmt = stmt.order_by(DemoSale.month)
    result = await session.execute(stmt)
    rows = [
        {
            "month": r.month, "product": r.product, "region": r.region,
            "units": r.units, "revenue": r.revenue,
        }
        for r in result.scalars().all()
    ]
    return {
        "rows": rows[:_MAX_ROWS],
        "summary": {
            "total_revenue": sum(r["revenue"] for r in rows),
            "total_units": sum(r["units"] for r in rows),
            "count": len(rows),
        },
        "truncated": len(rows) > _MAX_ROWS,
    }
