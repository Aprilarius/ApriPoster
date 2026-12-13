@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".env" (
    echo [!] Файл .env не найден. Создаю из .env.example...
    copy ".env.example" ".env" >nul
    echo Заполните TG_BOT_TOKEN, ADMIN_TG_IDS и VK_TOKEN в .env и запустите снова.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [*] Создаю виртуальное окружение .venv...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -e .
)

echo [*] Запускаю ApriPoster (Web UI: http://127.0.0.1:8000)...
".venv\Scripts\python.exe" -m apriposter
pause
