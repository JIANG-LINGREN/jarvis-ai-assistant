import pytest

from app.core.tenant import TenantContext
from app.modules.tools.registry import TOOLS
from app.modules.tools.tools import calculator, get_time

CTX = TenantContext("t1", "u1", "admin")


async def test_get_time():
    result = await get_time(None, CTX, {})  # type: ignore[arg-type]
    assert "datetime" in result


async def test_calculator_ok():
    assert (await calculator(None, CTX, {"expression": "1+2*3"}))["result"] == 7  # type: ignore[arg-type]


async def test_calculator_rejects_injection():
    with pytest.raises(ValueError):
        await calculator(None, CTX, {"expression": "__import__('os').system('ls')"})  # type: ignore[arg-type]


async def test_registry_has_four_tools():
    assert set(TOOLS) == {"get_time", "calculator", "send_email", "demo_sales_query"}
