from datetime import UTC, datetime, timedelta

from app.core.security import hash_password
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.service import _hash_token


def make_user(**overrides) -> User:
    """Build a User with test defaults; any field can be overridden via kwargs."""
    defaults = dict(
        id="u1",
        tenant_id="t1",
        email="admin@acme.com",
        password_hash=hash_password("password123"),
        display_name="Admin",
        role="admin",
        locale="zh-CN",
        is_active=True,
    )
    defaults.update(overrides)
    return User(**defaults)


def make_refresh_token(raw: str, user_id: str = "u1") -> RefreshToken:
    return RefreshToken(
        id="rt1",
        user_id=user_id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


class FakeResult:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalars(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    """Routes async execute() by table name so repository queries return preloaded rows."""

    def __init__(
        self,
        users: list | None = None,
        tokens: list | None = None,
        sessions: list | None = None,
        messages: list | None = None,
    ) -> None:
        self.users = list(users or [])
        self.tokens = list(tokens or [])
        # chat_sessions：供 chat router 的 pre-stream 归属校验（session.get）使用
        self.sessions = list(sessions or [])
        # chat_messages：供 chat router 的 list_messages（execute）使用
        self.messages = list(messages or [])
        self.added: list = []

    async def get(self, model, pk):
        if getattr(model, "__tablename__", None) == "chat_sessions":
            for s in self.sessions:
                if s.id == pk:
                    return s
        return None

    def add(self, obj) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        # 真实会话的 Python 侧默认值（id/title/时间戳）在 flush 时落——此处复刻，
        # 供 create_session 的 SessionOut 序列化使用（无真实 DB 时的等价物）
        for obj in self.added:
            if getattr(obj, "__tablename__", None) == "chat_sessions":
                if obj.id is None:
                    obj.id = "s-new"
                if obj.title is None:
                    obj.title = "新会话"
                if obj.created_at is None:
                    obj.created_at = datetime.now(UTC)
                if obj.updated_at is None:
                    obj.updated_at = datetime.now(UTC)

    async def refresh(self, obj):
        return obj

    async def commit(self) -> None:
        await self.flush()

    async def execute(self, stmt):
        text = str(stmt)
        if "chat_messages" in text:
            rows = self.messages
        elif "chat_sessions" in text:
            rows = self.sessions
        elif "users" in text:
            rows = self.users
        elif "refresh_tokens" in text:
            rows = self.tokens
        else:
            rows = []
        return FakeResult(rows)
