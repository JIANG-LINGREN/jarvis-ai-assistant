"""scripts/seed.py 的 demo 账号门控测试（L2-3 回归）。

不触真实 DB：monkeypatch scripts.seed.async_session_factory 为两段调用的内存
session（seed 内 `async_session_factory()()` 等价 maker() -> session），
execute 按 FROM 表名返回预设行，销售/KB 分支短路、不触 ingest_document。
"""

import scripts.seed as seed
from app.core.config import Settings
from app.modules.auth.models import Tenant, User


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)

    def all(self):
        return self._rows


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return _Scalars(self._rows)

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else 0

    def scalar_one(self):
        return self._rows[0]

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


class FakeSeedSession:
    """内存会话：按 FROM 表名分发查询结果。默认：无租户、无用户、
    销售/KB 文档计数 1（已存在）→ 销售与 KB 分支短路。"""

    def __init__(self, tenants=(), user_rows=(), sales_count=1, docs_count=1):
        self.added: list = []
        self.commits = 0
        self._tenants = tenants
        self._user_rows = user_rows
        self._sales_count = sales_count
        self._docs_count = docs_count

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1

    async def execute(self, stmt):
        names = {f.name for f in stmt.get_final_froms()}
        if "tenants" in names:
            return _Res(self._tenants)
        if "users" in names:
            return _Res(self._user_rows)
        if "demo_sales" in names:
            return _Res([self._sales_count])
        if "documents" in names:
            return _Res([self._docs_count])
        return _Res([])


def _fake_factory(session):
    """seed 内 `async_session_factory()()` 两段调用 → 返回内存 session。"""
    return lambda: lambda: session


async def test_seed_demo_enabled_creates_three_demo_users(monkeypatch):
    """默认（seed_demo=true）：新租户创建时落 3 个 demo 账号，密码哈希落库。"""
    session = FakeSeedSession()
    monkeypatch.setattr(seed, "async_session_factory", _fake_factory(session))
    monkeypatch.setattr(seed, "get_settings", lambda: Settings(_env_file=None))

    await seed.main()

    assert any(isinstance(o, Tenant) for o in session.added)
    users = [o for o in session.added if isinstance(o, User)]
    assert {u.email for u in users} == {
        "admin@acme.com", "analyst@acme.com", "user@acme.com",
    }
    assert session.commits >= 1
    # 密码不得明文落库
    admin = next(u for u in users if u.email == "admin@acme.com")
    assert admin.password_hash != "Admin@123"
    assert admin.password_hash.startswith("$2")  # bcrypt


async def test_seed_demo_disabled_skips_demo_users(monkeypatch):
    """JARVIS_SEED_DEMO=false（生产）：租户照常创建，但绝不落 demo 账号。"""
    session = FakeSeedSession()
    monkeypatch.setattr(seed, "async_session_factory", _fake_factory(session))
    monkeypatch.setattr(
        seed, "get_settings",
        lambda: Settings(_env_file=None, seed_demo=False),
    )

    await seed.main()

    assert any(isinstance(o, Tenant) for o in session.added)
    assert all(not isinstance(o, User) for o in session.added)
    assert session.commits >= 1


async def test_seed_no_users_skips_kb_without_crash(monkeypatch):
    """demo 关闭且租户内无用户（生产首启）：KB 文档分支跳过，不抛 NoResultFound。"""
    session = FakeSeedSession()
    monkeypatch.setattr(seed, "async_session_factory", _fake_factory(session))
    monkeypatch.setattr(
        seed, "get_settings",
        lambda: Settings(_env_file=None, seed_demo=False),
    )

    await seed.main()  # 不抛异常即通过
    assert session.commits >= 1
