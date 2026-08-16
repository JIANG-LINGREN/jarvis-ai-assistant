from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.deps import TenantDep
from app.modules.tools.registry import TOOLS, ToolSpec

router = APIRouter(prefix="/tools", tags=["tools"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("")
async def list_tools(ctx: TenantDep) -> list[dict]:
    return [ToolSpec.schema(t) for t in TOOLS.values()]


@router.post("/{name}/run")
async def run_tool(name: str, args: dict, ctx: TenantDep, session: SessionDep) -> dict:
    spec = TOOLS.get(name)
    if spec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown tool")
    try:
        result = await spec.handler(session, ctx, args)
        return {"name": name, "result": result}
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
