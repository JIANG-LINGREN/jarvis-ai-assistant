"""write_audit：审计模型缺失时优雅降级为 no-op（不击穿业务路径）。"""

import pytest

from app.core.audit import write_audit
from app.core.tenant import TenantContext

CTX = TenantContext(tenant_id="t1", user_id="u1", role="admin")


class _TrapSession:
    """审计路径一旦触碰 add/flush 立即失败——no-op 语义下绝不写入。"""

    def add(self, obj):
        raise AssertionError("ImportError 降级路径不应调用 session.add")

    async def flush(self):
        raise AssertionError("ImportError 降级路径不应调用 session.flush")


async def test_write_audit_noop_when_audit_model_unimportable(monkeypatch):
    """app.modules.admin.models 不可导入（模块裁剪/依赖缺失）→ write_audit 静默返回。"""

    real_import = __import__

    def blocking_import(name, *args, **kwargs):
        if name == "app.modules.admin.models" or name.startswith("app.modules.admin"):
            raise ImportError("module disabled")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", blocking_import)
    # 不抛异常即断言成功；同时 session 陷阱证明没有任何写入调用
    result = await write_audit(
        _TrapSession(), CTX, "admin.patch_user", "user", "u1", {"role": "analyst"}
    )
    assert result is None


async def test_write_audit_imports_model_without_touching_session():
    """正常路径：AuditLog 可导入 → 必须 add 并 flush（一次性审计对象）。"""

    class _RecordingSession:
        def __init__(self):
            self.added = []
            self.flushes = 0

        def add(self, obj):
            self.added.append(obj)

        async def flush(self):
            self.flushes += 1

    session = _RecordingSession()
    result = await write_audit(
        session, CTX, "admin.patch_user", "user", "u1", {"role": "analyst"},
        ip="127.0.0.1",
    )
    assert result is None
    assert session.flushes == 1
    assert len(session.added) == 1
    entry = session.added[0]
    from app.modules.admin.models import AuditLog

    assert isinstance(entry, AuditLog)
    assert entry.action == "admin.patch_user"
    assert entry.tenant_id == "t1"
    assert entry.actor_id == "u1"
    assert entry.resource_id == "u1"
    assert entry.detail == {"role": "analyst"}
    assert entry.ip == "127.0.0.1"
