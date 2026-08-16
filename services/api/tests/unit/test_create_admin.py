"""scripts/create_admin.py 首管理员 bootstrap 测试（不触 DB）。

仿 test_seed.py 的内存 session 模式：monkeypatch async_session_factory
两段调用，execute 按 FROM 表名返回预设行。
"""

import pytest

import scripts.create_admin as ca
from app.modules.auth.models import Tenant, User


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    """内存会话：tenants / users 查询按表名返回预设行。"""

    def __init__(self, tenants=(), users=()):
        self.added: list = []
        self.commits = 0
        self._tenants = tenants
        self._users = users

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def execute(self, stmt):
        names = {f.name for f in stmt.get_final_froms()}
        if "tenants" in names:
            return _Res(self._tenants)
        if "users" in names:
            return _Res(self._users)
        return _Res([])


def _tenant() -> Tenant:
    return Tenant(id="t1", name="北极星科技", slug="acme", plan="enterprise")


# ---------- upsert_admin ----------


async def test_create_admin_creates_new_user(monkeypatch):
    """租户存在、用户不存在 → 新建 role=admin 用户，bcrypt 哈希落库。"""
    session = FakeSession(tenants=[_tenant()], users=[])
    monkeypatch.setattr(ca, "async_session_factory", lambda: lambda: session)

    action = await ca.upsert_admin(session, "boss@acme.com", "Sup3rSecret!")

    assert action == "created"
    users = [o for o in session.added if isinstance(o, User)]
    assert len(users) == 1
    u = users[0]
    assert u.email == "boss@acme.com"
    assert u.role == "admin"
    assert u.tenant_id == "t1"
    assert u.password_hash.startswith("$2")  # bcrypt
    assert u.password_hash != "Sup3rSecret!"  # 绝不落明文
    assert session.commits == 1


async def test_create_admin_updates_existing_password(monkeypatch):
    """用户已存在 → 原地更新密码（bcrypt），不新增对象、不动其他字段。"""
    existing = User(tenant_id="t1", email="boss@acme.com", password_hash="old-hash",
                    display_name="管理员", role="admin")
    session = FakeSession(tenants=[_tenant()], users=[existing])
    monkeypatch.setattr(ca, "async_session_factory", lambda: lambda: session)

    action = await ca.upsert_admin(session, "boss@acme.com", "NewPassw0rd!")

    assert action == "updated"
    assert existing.password_hash != "old-hash"
    assert existing.password_hash.startswith("$2")
    assert existing.email == "boss@acme.com"
    assert existing.display_name == "管理员"
    assert session.added == []
    assert session.commits == 1


async def test_create_admin_missing_tenant_errors(monkeypatch):
    """默认租户不存在 → 报错提示先运行 seed，不产生任何写入。"""
    session = FakeSession(tenants=[], users=[])
    monkeypatch.setattr(ca, "async_session_factory", lambda: lambda: session)

    with pytest.raises(RuntimeError, match="请先运行 seed"):
        await ca.upsert_admin(session, "boss@acme.com", "Sup3rSecret!")
    assert session.added == []
    assert session.commits == 0


# ---------- resolve_credentials / 校验 ----------


def test_resolve_credentials_requires_both(monkeypatch):
    monkeypatch.delenv("JARVIS_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("JARVIS_ADMIN_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="缺少邮箱或密码"):
        ca.resolve_credentials([])
    with pytest.raises(ValueError, match="缺少邮箱或密码"):
        ca.resolve_credentials(["--email", "boss@acme.com"])
    with pytest.raises(ValueError, match="缺少邮箱或密码"):
        ca.resolve_credentials(["--password", "Sup3rSecret!"])


def test_resolve_credentials_args_take_precedence(monkeypatch):
    monkeypatch.setenv("JARVIS_ADMIN_EMAIL", "env@acme.com")
    monkeypatch.setenv("JARVIS_ADMIN_PASSWORD", "envpass1234")
    assert ca.resolve_credentials(
        ["--email", "cli@acme.com", "--password", "clipass1234"]
    ) == ("cli@acme.com", "clipass1234")


def test_resolve_credentials_env_fallback(monkeypatch):
    monkeypatch.setenv("JARVIS_ADMIN_EMAIL", "boss@acme.com")
    monkeypatch.setenv("JARVIS_ADMIN_PASSWORD", "Sup3rSecret!")
    assert ca.resolve_credentials([]) == ("boss@acme.com", "Sup3rSecret!")


def test_password_validation_rejects_short_or_empty():
    with pytest.raises(ValueError, match=">= 8"):
        ca.validate_password("")
    with pytest.raises(ValueError, match=">= 8"):
        ca.validate_password("short1")
    with pytest.raises(ValueError, match=">= 8"):
        ca.resolve_credentials(["--email", "a@b.com", "--password", "short1"])
    ca.validate_password("12345678")  # 不抛


async def test_main_missing_credentials_exits_2(monkeypatch):
    monkeypatch.delenv("JARVIS_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("JARVIS_ADMIN_PASSWORD", raising=False)
    with pytest.raises(SystemExit) as exc_info:
        await ca.main([])
    assert exc_info.value.code == 2
