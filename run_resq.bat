@echo off
cd /d "%~dp0"
if not exist .venv py -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --default-timeout=300 -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
pause
