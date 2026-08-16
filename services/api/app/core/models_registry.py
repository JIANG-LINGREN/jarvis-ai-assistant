"""集中 import 全部模型，保证 Base.metadata 完整（Alembic autogenerate 用）。"""
from app.core.db import Base  # noqa: F401
from app.modules.admin.models import AuditLog, UserPreference  # noqa: F401
from app.modules.auth.models import RefreshToken, Tenant, User  # noqa: F401
from app.modules.chat.models import ChatMessage, ChatSession  # noqa: F401
from app.modules.kb.models import Document, DocumentChunk  # noqa: F401
from app.modules.tools.models import DemoSale, OutboxEmail  # noqa: F401
