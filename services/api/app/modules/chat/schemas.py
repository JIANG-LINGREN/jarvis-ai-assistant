from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    sentiment: str | None = None
    citations: list[dict[str, Any]] | None = None
    created_at: datetime


class SessionOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class SSEEvent(BaseModel):
    type: Literal["delta", "citations", "tool", "done", "error"]
    content: str | None = None
    items: list[dict[str, Any]] | None = None
    tool: dict[str, Any] | None = None
    usage: dict[str, int] | None = None
    message: str | None = None
