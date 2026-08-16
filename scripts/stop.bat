@echo off
cd /d %~dp0..
docker compose -f infra\compose\docker-compose.yml stop
taskkill /F /FI "WINDOWTITLE eq JARVIS-API" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq JARVIS-WEB" >nul 2>&1
echo JARVIS stopped
