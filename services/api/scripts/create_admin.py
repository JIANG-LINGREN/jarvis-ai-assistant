"""首管理员 bootstrap：生产首启（JARVIS_SEED_DEMO=false）建号脚本。

生产参考清单默认关闭 demo 种子账号，seed 只创建默认租户、不创建任何用户；
系统无注册端点、管理控制台需要先登录——首启建号必须先执行本脚本，在默认
租户（acme）下 upsert 一个 role="admin" 账号：

- 邮箱/密码来自 --email/--password 参数，未传则回退环境变量
  JARVIS_ADMIN_EMAIL / JARVIS_ADMIN_PASSWORD；两者皆无时报错退出（exit 2）。
- 密码要求非空且长度 >= 8；哈希复用 auth 模块的 bcrypt 实现。
- 用户不存在则创建；已存在则原地更新密码（幂等，可重复执行）。
- 默认租户（acme）不存在时报错退出（exit 1），提示先运行 seed 创建默认租户。
- 输出绝不打印密码明文：成功消息只含邮箱与操作类型。
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.db import async_session_factory  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.modules.auth.models import Tenant, User  # noqa: E402


def validate_password(password: str) -> None:
    """密码强度校验：非空且长度 >= 8，不通过抛 ValueError。"""
    if not password or len(password) < 8:
        raise ValueError("密码不能为空且长度必须 >= 8")


def resolve_credentials(argv: list[str] | None = None) -> tuple[str, str]:
    """--email/--password 参数优先，回退 JARVIS_ADMIN_EMAIL / JARVIS_ADMIN_PASSWORD。

    两者皆无（或密码不合法）抛 ValueError（CLI 层转为 exit 2）。
    """
    parser = argparse.ArgumentParser(description="创建/重置默认租户（acme）下的管理员账号")
    parser.add_argument("--email", help="管理员邮箱（缺省回退环境变量 JARVIS_ADMIN_EMAIL）")
    parser.add_argument("--password", help="管理员密码（缺省回退环境变量 JARVIS_ADMIN_PASSWORD）")
    args = parser.parse_args(argv)

    email = args.email or os.environ.get("JARVIS_ADMIN_EMAIL")
    password = args.password or os.environ.get("JARVIS_ADMIN_PASSWORD")
    if not email or not password:
        raise ValueError(
            "缺少邮箱或密码：请用 --email/--password 参数，"
            "或设置环境变量 JARVIS_ADMIN_EMAIL / JARVIS_ADMIN_PASSWORD"
        )
    validate_password(password)
    return email, password


async def upsert_admin(session, email: str, password: str) -> str:
    """默认租户（acme）下 upsert 管理员：返回 'created'（新建）或 'updated'（更新密码）。

    租户不存在抛 RuntimeError（CLI 层转为 exit 1，提示先运行 seed）。
    """
    tenant = (
        await session.execute(select(Tenant).where(Tenant.slug == "acme"))
    ).scalar_one_or_none()
    if tenant is None:
        raise RuntimeError(
            "默认租户 acme 不存在：请先运行 seed（python scripts/seed.py）创建默认租户"
        )

    user = (
        await session.execute(
            select(User).where(User.tenant_id == tenant.id, User.email == email)
        )
    ).scalar_one_or_none()
    if user is None:
        session.add(User(
            tenant_id=tenant.id, email=email,
            password_hash=hash_password(password),
            display_name="管理员", role="admin",
        ))
        await session.commit()
        return "created"
    user.password_hash = hash_password(password)
    await session.commit()
    return "updated"


async def main(argv: list[str] | None = None) -> None:
    try:
        email, password = resolve_credentials(argv)
    except ValueError as exc:
        print(f"create_admin: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    async with async_session_factory()() as s:
        try:
            action = await upsert_admin(s, email, password)
        except RuntimeError as exc:
            print(f"create_admin: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
    # 成功消息只含邮箱与操作类型，绝不回显密码
    print(f"create_admin: {action} admin account for {email}")


if __name__ == "__main__":
    asyncio.run(main())
