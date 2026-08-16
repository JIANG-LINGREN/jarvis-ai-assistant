import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.repository import get_refresh_token, get_user_by_email, get_user_by_id
from app.modules.auth.schemas import TokenPair


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# bcrypt work for the unknown/inactive branch so login timing does not leak user existence
_DUMMY_HASH = hash_password("dummy-password")


class AuthService:
    async def async_login(
        self, session: AsyncSession, tenant_id: str, email: str, password: str
    ) -> TokenPair:
        user = await get_user_by_email(session, tenant_id, email)
        if user is None or not user.is_active:
            verify_password(password, _DUMMY_HASH)  # pay bcrypt cost: equalize timing
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
        if not verify_password(password, user.password_hash):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
        return await self._issue_tokens(session, user)

    async def _issue_tokens(self, session: AsyncSession, user: User) -> TokenPair:
        settings = get_settings()
        raw_refresh = secrets.token_urlsafe(48)
        expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_days)
        session.add(
            RefreshToken(
                user_id=user.id,
                token_hash=_hash_token(raw_refresh),
                expires_at=expires_at,
            )
        )
        await session.flush()
        return TokenPair(
            access_token=create_access_token(user.tenant_id, user.id, user.role),
            refresh_token=raw_refresh,
        )

    async def refresh(self, session: AsyncSession, refresh_token: str) -> TokenPair:
        record = await get_refresh_token(session, _hash_token(refresh_token))
        now = datetime.now(UTC)
        if record is None or record.revoked_at is not None or record.expires_at < now:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid refresh token")
        user = await get_user_by_id(session, record.user_id)
        if user is None or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid refresh token")
        record.revoked_at = now  # rotation: revoke old
        await session.flush()
        return await self._issue_tokens(session, user)

    async def logout(self, session: AsyncSession, refresh_token: str) -> None:
        record = await get_refresh_token(session, _hash_token(refresh_token))
        if record is not None:
            record.revoked_at = datetime.now(UTC)
            await session.flush()
