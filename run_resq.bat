@echo off
cd /d "%~dp0"
if not exist .venv py -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --default-timeout=300 -r requirements.txt
python -m uvicorn web_api:app --host 127.0.0.1 --port 8501
pause
