"""模型 Python 侧默认值与 models_registry 完整注册。

SQLAlchemy mapped_column(default=...) 的 callable 只在 flush 时求值，
单元测试（无 DB flush）永远不触达——通过 ColumnDefault.scalar() 显式求值，
锁定：所有主键默认生成合法 UUID、所有 created_at 默认生成 UTC 时间。
同时 import app.core.models_registry（Alembic autogenerate 的集中注册点），
断言 Base.metadata 收录全部业务表。
"""

import types
import uuid
from datetime import UTC, datetime

import pytest

from app.modules.admin.models import AuditLog, UserPreference
from app.modules.auth.models import RefreshToken, Tenant, User
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.kb.models import Document, DocumentChunk
from app.modules.tools.models import DemoSale, OutboxEmail

ALL_MODELS = [
    AuditLog, UserPreference, Tenant, User, RefreshToken,
    ChatSession, ChatMessage, Document, DocumentChunk,
    OutboxEmail, DemoSale,
]

# 各模型的 id 列均有 Python 侧默认（UserPreference 以 user_id 为 PK 且无默认）
ID_MODELS = [m for m in ALL_MODELS if m is not UserPreference]
# 有 created_at 列的模型（DemoSale 无时间列）
CREATED_AT_MODELS = [m for m in ALL_MODELS if m is not DemoSale and m is not UserPreference]


def _python_default(model, col):
    default = model.__table__.c[col].default
    assert default is not None, f"{model.__name__}.{col} 缺少 Python 侧默认值"
    # ColumnDefault.arg：scalar 默认直接取值；callable 默认求值。
    # SQLAlchemy 2.0.52 会把 Python 函数默认包装成 f(ctx)（ctx 可为 None），
    # 而 dict/lambda 原样保留——按签名区分，避免把 dict 当 ctx 传参。
    fn = default.arg
    if default.is_callable:
        if isinstance(fn, types.FunctionType) and fn.__code__.co_argcount >= 1:
            return fn(None)
        return fn()
    return fn


def test_models_registry_registers_all_tables():
    """models_registry 集中 import 后，Base.metadata 必须含全部业务表。"""
    from app.core.db import Base
    import app.core.models_registry  # noqa: F401  (registration side effect)

    names = set(Base.metadata.tables)
    for expected in (
        "tenants", "users", "refresh_tokens",
        "chat_sessions", "chat_messages",
        "documents", "document_chunks",
        "demo_sales", "outbox_emails",
        "audit_logs", "user_preferences",
    ):
        assert expected in names, f"Base.metadata 缺少 {expected}"


@pytest.mark.parametrize("model", ID_MODELS, ids=lambda m: m.__name__)
def test_id_default_generates_uuid(model):
    value = _python_default(model, "id")
    assert isinstance(value, str)
    assert len(value) == 36
    # 合法 UUID v4 格式（8-4-4-4-12，hex）——库用 str(uuid.uuid4()) 生成
    parsed = uuid.UUID(value)
    assert parsed.version == 4


@pytest.mark.parametrize("model", CREATED_AT_MODELS, ids=lambda m: m.__name__)
def test_created_at_default_is_utc_datetime(model):
    value = _python_default(model, "created_at")
    assert isinstance(value, datetime)
    assert value.tzinfo is not None
    assert value.utcoffset().total_seconds() == 0  # UTC，非本地时区


def test_outbox_email_status_default_queued():
    assert _python_default(OutboxEmail, "status") == "queued"


def test_chat_session_provider_config_default_callable_dict():
    """provider_config 默认必须是 callable（dict 字面量会被所有实例共享）。"""
    default = ChatSession.__table__.c.provider_config.default
    assert default.is_callable
    assert isinstance(default.arg, types.FunctionType)  # dict 的 ctx 包装
    value = _python_default(ChatSession, "provider_config")
    assert value == {}
    assert _python_default(ChatSession, "provider_config") is not value  # 每次求值新对象
