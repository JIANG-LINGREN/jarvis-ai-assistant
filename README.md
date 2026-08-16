# J.A.R.V.I.S · 企业级智能助手（核心垂直切片）

面向企业的贾维斯式智能助手：全息 3D 界面 + LLM 对话 + 语音 + RAG 知识库 + 多租户安全。
本仓库为规格书（docs/superpowers/specs/）中「核心垂直切片」的实现。

## 快速开始

前置：Docker Desktop（运行中）、Node 24、Python 3.11。

```bash
# 1. 配置（复制并填写 LLM Key，可选）
#    .env 必须位于 services/api（本地进程按当前目录读取）；docker compose
#    容器模式例外——compose 经 env_file 读取根目录 .env
cd services/api && cp ../../.env.example .env

# 2. 首次使用：在仓库根创建虚拟环境并安装依赖（venv 位于根目录 .venv）
cd .. && python -m venv .venv
cd services/api && ../../.venv/Scripts/python -m pip install -e ".[dev]"
cd ../apps/web && npm install

# 3. 一键启动（数据库 + 后端 + 前端）——回到仓库根目录执行
cd ..
scripts/start.bat        # Windows
# Git Bash（均在仓库根目录）：先起数据库
#           docker compose -f infra/compose/docker-compose.yml up -d postgres redis
#           再 bash scripts/dev.sh（dev.sh 仅启动后端），
#           另开终端 cd apps/web && npm run dev 启动前端

# 4. 打开 http://localhost:5173
#    演示账号：admin@acme.com / Admin@123（仅开发/演示默认创建；生产见
#    docs/deployment.md §5.1「首管理员 bootstrap」——生产关闭 demo 种子，
#    首启需用 scripts/create_admin.py 建号；翻转 seed_demo 不会清除既有用户）
```

## 核心能力

| 能力 | 说明 |
|---|---|
| 全息界面 | Three.js 变形核心（地球→能量环→数据流→进度环）+ 混合 HUD |
| 对话 | SSE 流式输出、打字机、情感分析、工具调用（Function Calling） |
| 语音 | Web Speech API（Chrome/Edge），语音输入/播报 + 波形 |
| RAG | 文档上传→切片→嵌入→pgvector 检索→带引用回答（无嵌入 API 自动降级关键词） |
| 安全 | JWT+Refresh 轮换、RBAC、多租户行级隔离、审计日志、限流 |
| 可观测 | Prometheus 指标 + Grafana（profile monitoring）、结构化日志 |

## 技术栈

前端 Vite + React 19 + TS strict + React Three Fiber + Tailwind + zustand + ECharts
后端 FastAPI + SQLAlchemy async + PostgreSQL 16 (pgvector) + Redis + Alembic
基础设施 docker-compose / K8s 参考清单 / GitHub Actions

## 文档

- [架构设计](docs/architecture.md)
- [部署手册](docs/deployment.md)
- [用户手册](docs/user-guide.md)
- API 文档：http://localhost:8000/docs（Swagger）

## 目录结构

见 docs/architecture.md §项目结构。

## 测试

```bash
cd services/api && ../../.venv/Scripts/python -m pytest tests/unit      # 单元
../../.venv/Scripts/python -m pytest tests/integration -m integration --no-cov   # 集成
cd ../apps/web && npm test                                              # 前端
```

集成测试前置条件：
- 本地 Postgres 需运行于 5433 端口：`docker compose -f infra/compose/docker-compose.yml up -d postgres`
- Redis 必须运行于 6379（限流器与 refresh token 吊销依赖真实 Redis）：`docker compose -f infra/compose/docker-compose.yml up -d redis`
- 首次运行前创建测试库 jarvis_test：`docker exec jarvis-postgres psql -U jarvis -c "CREATE DATABASE jarvis_test"`
- 在将运行迁移与测试的终端中先导出环境变量：`export JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis_test`（Windows cmd 用 `set JARVIS_DATABASE_URL=...`，PowerShell 用 `$env:JARVIS_DATABASE_URL="..."`）
- 首次运行前对 jarvis_test 执行迁移（已导出上述环境变量）：`cd services/api && ../../.venv/Scripts/python -m alembic upgrade head`
- 集成测试绝不允许跑在开发库 jarvis 上（测试会 TRUNCATE 全部表）

## 路线图（后续切片）

阶段 3：连接器框架、工作流引擎、定时任务 · 阶段 4：手势控制、AR、管理后台完整版 · 阶段 5：生产部署 K8s

## 当前状态（2026-08-17）

✅ 核心垂直切片已交付：M1 基础设施与认证 / M2 全息界面与流式对话 / M3 语音闭环 / M4 RAG 与工具调用 / M5 管理 API 与可观测性 / M6 测试与文档。
⏳ 下一切片：连接器框架与工作流引擎（阶段 3）。
