#!/bin/sh
set -e

DB_PATH="/app/db/library.db"

if [ ! -f "$DB_PATH" ]; then
  echo "[Init] Chua co library.db -> dang chay seed.py..."
  python seed.py
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1