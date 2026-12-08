@echo off
cd /d %~dp0backend
if not exist .venv ( python -m venv .venv && .venv\Scripts\pip install -q -r requirements.txt )
echo http://localhost:8000  (journaux : ..\storage\logs\app.log)
.venv\Scripts\python -m uvicorn app.main:app --port 8000
