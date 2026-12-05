#!/bin/sh
set -eu

# The add-on stores its SQLite database in /data (persistent HA add-on data).
export DATA_DIR="${DATA_DIR:-/data}"
export PORT="${PORT:-8000}"
export FRONTEND_DIR="${FRONTEND_DIR:-/app/frontend/dist}"

mkdir -p "$DATA_DIR"

cd /app/backend
exec python -m solarsicht
