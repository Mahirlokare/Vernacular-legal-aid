@echo off
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found at backend\.venv. Create it and install requirements first.
    pause
    exit /b 1
)
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
echo Starting NyayaSetu Local Neural FastAPI Backend at http://127.0.0.1:8000 ...
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
