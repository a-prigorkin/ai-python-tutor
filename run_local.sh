#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ ! -f ".env" ]]; then
  echo "Файл .env не найден."
  echo "Скопируйте .env.example в .env:"
  echo "  cp .env.example .env"
  exit 1
fi

if [[ ! -f "app/static/css/output.css" ]]; then
  echo "Файл app/static/css/output.css не найден."
  echo "Сначала выполните:"
  echo "  npm install"
  echo "  npm run build:css"
  exit 1
fi

echo "Подсказка: если вы меняли стили, пересоберите Tailwind через npm run build:css"

set -a
source ".env"
set +a

if ! python - <<'PY' >/dev/null 2>&1
import fastapi
import sqlalchemy
import httpx
import jinja2
import uvicorn
PY
then
  echo "Не найдены Python-зависимости для проекта."
  echo "Сделайте так:"
  echo "  python -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -r requirements.txt"
  exit 1
fi

exec python -m uvicorn app.main:app --reload --host "${APP_HOST:-127.0.0.1}" --port "${APP_PORT:-8000}"
