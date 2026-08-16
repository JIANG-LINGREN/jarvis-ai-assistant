@echo off
rem 一键启动（开发模式）：数据库 + 后端 + 前端
cd /d %~dp0..
docker compose -f infra\compose\docker-compose.yml up -d postgres redis
start "" cmd /k "title JARVIS-API && set JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis && cd /d %~dp0..\services\api && ..\..\.venv\Scripts\python -m alembic upgrade head && ..\..\.venv\Scripts\python scripts\seed.py && ..\..\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000"
start "" cmd /k "title JARVIS-WEB && cd /d %~dp0..\apps\web && npm run dev"
echo JARVIS 前端: http://localhost:5173   API: http://localhost:8000/docs
