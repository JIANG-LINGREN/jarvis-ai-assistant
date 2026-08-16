import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class AuditLog(Base):
    """审计日志（M5-1；write_audit 落点，与迁移 0005 逐列一致）。"""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_tenant_time", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    # 迁移中 resource_type 无 nullable=False（允许 NULL）——模型侧保持一致
    resource_type: Mapped[str | None] = mapped_column(String(64), default="")
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserPreference(Base):
    """用户偏好（M5-1 计划缺陷修正：迁移 0005 建 user_preferences，需有对应模型维持零漂移）。

    迁移中各列均无 nullable=False（允许 NULL），模型侧保持一致。
    """

    __tablename__ = "user_preferences"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    wake_word: Mapped[str | None] = mapped_column(String(32), server_default="贾维斯")
    language: Mapped[str | None] = mapped_column(String(16), server_default="zh-CN")
    tone: Mapped[str | None] = mapped_column(String(16), server_default="neutral")
    theme: Mapped[str | None] = mapped_column(String(16), server_default="neon")
    data: Mapped[dict | None] = mapped_column(JSON, server_default="{}", nullable=True)
