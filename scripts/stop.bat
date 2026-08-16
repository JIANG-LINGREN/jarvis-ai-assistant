@echo off
docker compose -f infra\compose\docker-compose.yml stop
taskkill /F /FI "WINDOWTITLE eq *uvicorn*" >nul 2>&1
echo JARVIS stopped
