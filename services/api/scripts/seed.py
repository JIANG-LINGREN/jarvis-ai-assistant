"""种子数据：演示租户 + 三角色用户 + 销售数据 + 知识库文档。全部幂等。

- 租户/用户：acme 已存在则跳过；demo 账号（DEMO_USERS，含公开已知凭据）仅当
  settings.seed_demo 开启时创建（默认 true 供开发/演示；生产部署显式
  JARVIS_SEED_DEMO=false，不落公开凭据）。销售数据按行数判空；KB 文档按
  filename 逐篇判存（仅补缺失篇，避免「第 N 篇失败后整体跳过导致永久缺失」）。
- 销售数据由 sales_rows() 确定性展开（6 个月 × 4 产品 × 3 区域），KB 文档为 3 篇中文演示文档。
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import async_session_factory  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.modules.auth.models import Tenant, User  # noqa: E402

# 公开已知的 demo 演示账号：仅当 seed_demo 开启（开发/演示）时创建，
# 生产（JARVIS_SEED_DEMO=false）绝不落库。
DEMO_USERS = [
    ("admin@acme.com", "Admin@123", "系统管理员", "admin"),
    ("analyst@acme.com", "Analyst@123", "数据分析师", "analyst"),
    ("user@acme.com", "User@123456", "普通用户", "user"),
]

DEMO_DOCS = [
    ("公司员工手册.md",
     ("# 北极星科技员工手册\n\n"
      "## 请假制度\n员工请假需提前 1 天通过 OA 提交申请，"
      "年假按入职年限递增：满 1 年 5 天，满 3 年 10 天，满 5 年 15 天。\n\n"
      "## 报销制度\n差旅报销需在行程结束后 7 个工作日内提交，"
      "超过 30 天未报销的票据不予受理。单笔超过 5000 元的报销需部门总监审批。\n\n"
      "## 加班与调休\n工作日加班满 2 小时可申请调休，法定节假日加班按 3 倍工资结算。")),
    ("产品 FAQ.md",
     ("# 贾维斯助手产品 FAQ\n\n"
      "## 支持哪些大模型？\n支持 OpenAI 兼容协议的所有模型："
      "DeepSeek、OpenAI GPT、通义千问、本地 Ollama 等，可在管理后台切换。\n\n"
      "## 数据如何保障安全？\n多租户行级隔离、JWT 认证、全链路审计日志；"
      "对话数据支持导出与删除，符合 GDPR 要求。\n\n"
      "## 如何接入企业知识库？\n在知识库页面上传文档（支持 Markdown/PDF/TXT），"
      "系统自动切片并建立向量索引，之后提问即可获得带引用的回答。\n\n"
      "## 支持语音交互吗？\n支持。在 Chrome/Edge 浏览器中可开启语音对话"
      "（Web Speech API），中英文均可。")),
    ("IT 支持指南.md",
     ("# IT 支持指南\n\n"
      "## 密码重置\n联系 IT 服务台（分机 8888）或发送邮件至 it@polaris.example.com。"
      "密码必须至少 8 位，包含大小写字母和数字。\n\n"
      "## 网络问题\n办公网络故障请先检查网线/无线连接，重启无线路由器 10 秒后再试；"
      "持续故障请提交工单（工单系统：helpdesk.polaris.example.com）。\n\n"
      "## 软件安装\n企业软件统一通过自助服务门户安装，个人软件需 IT 审批后方可安装，"
      "禁止安装来路不明的破解软件。")),
]

DEMO_SALES = [
    # (month, product, region, units, revenue)
    (1, "贾维斯企业版", "华东", 120, 480000),
    (1, "贾维斯企业版", "华南", 95, 380000),
    (1, "贾维斯企业版", "华北", 80, 320000),
    (1, "数据管道", "华东", 200, 200000),
    (1, "数据管道", "华南", 150, 150000),
    (1, "数据管道", "华北", 130, 130000),
    (1, "AI 咨询", "华东", 40, 200000),
    (1, "AI 咨询", "华南", 30, 150000),
    (1, "AI 咨询", "华北", 25, 125000),
    (1, "运维服务", "华东", 60, 180000),
    (1, "运维服务", "华南", 45, 135000),
    (1, "运维服务", "华北", 40, 120000),
]


def sales_rows() -> list[tuple]:
    """确定性展开 6 个月：每月线性增长 8%-15% 的伪随机（固定种子）。"""
    import random

    rng = random.Random(42)
    rows = []
    for month in range(2, 7):
        for _m, prod, region, units, rev in DEMO_SALES:
            growth = 1.08 + rng.random() * 0.07
            rows.append((month, prod, region, int(units * growth), int(rev * growth)))
    return DEMO_SALES + rows


async def main() -> None:
    settings = get_settings()
    async with async_session_factory()() as s:
        existing = await s.execute(select(Tenant).where(Tenant.slug == "acme"))
        tenant = existing.scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(name="北极星科技", slug="acme", plan="enterprise")
            s.add(tenant)
            await s.flush()
            # demo 演示账号（含公开已知凭据）仅当 seed_demo 开启时创建
            # （默认 true：开发/演示环境）；生产部署显式 JARVIS_SEED_DEMO=false，
            # 不向库中落任何公开凭据。默认租户本身不受该开关影响。
            if settings.seed_demo:
                for email, pw, name, role in DEMO_USERS:
                    s.add(User(tenant_id=tenant.id, email=email, password_hash=hash_password(pw),
                               display_name=name, role=role))
                await s.commit()
                print("seed: done - tenant acme + 3 users")
            else:
                await s.commit()
                print("seed: done - tenant acme (demo users disabled)")

        from app.modules.kb.models import Document  # noqa: E402
        from app.modules.kb.service import ingest_document  # noqa: E402
        from app.modules.tools.models import DemoSale  # noqa: E402

        # 销售数据（幂等：该租户无行才插入）
        count = (await s.execute(
            select(func.count()).select_from(DemoSale).where(DemoSale.tenant_id == tenant.id)
        )).scalar()
        if count == 0:
            for month, product, region, units, revenue in sales_rows():
                s.add(DemoSale(tenant_id=tenant.id, month=month, product=product,
                               region=region, units=units, revenue=revenue))
            await s.commit()
            print(f"seed: {len(sales_rows())} demo_sales rows")

        # 知识库文档（幂等：按 filename 逐篇判存，只补缺失篇；ingest_document 内部已 commit）
        from app.core.tenant import TenantContext  # noqa: E402
        # 上传者归属：demo 开启时优先 admin@acme.com；无该用户则取租户内任一用户；
        # 完全无用户（生产 demo 关闭的首启场景）跳过 KB 文档——无归属不入库，也不崩溃。
        admin_id = (await s.execute(
            select(User.id).where(User.tenant_id == tenant.id, User.email == "admin@acme.com")
        )).scalar_one_or_none()
        if admin_id is None:
            admin_id = (await s.execute(
                select(User.id).where(User.tenant_id == tenant.id)
                .order_by(User.created_at).limit(1)
            )).scalar_one_or_none()
        if admin_id is None:
            print("seed: skip KB documents - no user in tenant to attribute upload")
        else:
            ctx = TenantContext(tenant_id=tenant.id, user_id=admin_id, role="admin")
            missing = []
            for filename, _content in DEMO_DOCS:
                doc_exists = (await s.execute(
                    select(func.count()).select_from(Document).where(
                        Document.tenant_id == tenant.id, Document.filename == filename
                    )
                )).scalar()
                if doc_exists == 0:
                    missing.append(filename)
            if missing:
                for filename, content in DEMO_DOCS:
                    if filename in missing:
                        await ingest_document(s, ctx, filename, content, "text/markdown")
                print(f"seed: {len(missing)} KB documents")
            else:
                print("seed: KB documents already present")
        print("seed: done")


if __name__ == "__main__":
    asyncio.run(main())
