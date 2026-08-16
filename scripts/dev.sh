#!/usr/bin/env bash
# 本地开发：迁移 + 种子 + 启动 API（需已运行: docker compose -f infra/compose/docker-compose.yml up -d postgres redis）
set -euo pipefail
cd "$(dirname "$0")/.."
export JARVIS_DATABASE_URL="postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis"
cd services/api
../../.venv/Scripts/python -m alembic upgrade head
../../.venv/Scripts/python scripts/seed.py
../../.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
