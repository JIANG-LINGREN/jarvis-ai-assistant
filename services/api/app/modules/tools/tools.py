import math
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.tools.models import OutboxEmail

# 演示数据：M1-7 种子脚本写入 demo_sales（M4-4 改查库）——先内嵌常量，M4-4 替换
DEMO_SALES_DATA: list[dict] = []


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
    """查询种子销售数据（按月/产品/区域聚合）。M4-4 起查 demo_sales 表。"""
    month = args.get("month")
    product = args.get("product")
    region = args.get("region")
    rows = DEMO_SALES_DATA
    if month is not None:
        rows = [r for r in rows if r["month"] == int(month)]
    if product:
        rows = [r for r in rows if r["product"] == product]
    if region:
        rows = [r for r in rows if r["region"] == region]
    total_revenue = sum(r["revenue"] for r in rows)
    total_units = sum(r["units"] for r in rows)
    return {
        "rows": rows[:50],
        "summary": {"total_revenue": total_revenue, "total_units": total_units, "count": len(rows)},
    }
