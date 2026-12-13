#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f ".env" ]; then
  echo "[!] Файл .env не найден. Создаю из .env.example..."
  cp .env.example .env
  echo "Заполните TG_BOT_TOKEN, ADMIN_TG_IDS и VK_TOKEN в .env и запустите снова."
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "[*] Создаю виртуальное окружение .venv..."
  python3 -m venv .venv
  .venv/bin/pip install -e .
fi

echo "[*] Запускаю ApriPoster..."
exec .venv/bin/python -m apriposter
