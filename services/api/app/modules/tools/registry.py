from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.modules.tools import tools as _tools


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Awaitable[dict[str, Any]]]
    permission: str = "user"

    @staticmethod
    def schema(spec: "ToolSpec") -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            },
        }


TOOLS: dict[str, ToolSpec] = {
    "get_time": ToolSpec(
        name="get_time",
        description="获取当前服务器时间（UTC ISO8601）。无参数。",
        parameters={"type": "object", "properties": {}},
        handler=_tools.get_time,
    ),
    "calculator": ToolSpec(
        name="calculator",
        description="计算数学表达式。参数：expression 字符串。",
        parameters={
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
        },
        handler=_tools.calculator,
    ),
    "send_email": ToolSpec(
        name="send_email",
        description="发送邮件（演示模式，进入企业邮件队列）。参数：to_email、subject、body。",
        parameters={
            "type": "object",
            "properties": {
                "to_email": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["to_email", "subject"],
        },
        handler=_tools.send_email,
    ),
    "demo_sales_query": ToolSpec(
        name="demo_sales_query",
        description="查询演示销售数据。参数：month(1-6)、product（产品名）、region（华东/华南/华北）均可选。返回聚合汇总。",
        parameters={
            "type": "object",
            "properties": {
                "month": {"type": "integer"},
                "product": {"type": "string"},
                "region": {"type": "string"},
            },
        },
        handler=_tools.demo_sales_query,
    ),
}
