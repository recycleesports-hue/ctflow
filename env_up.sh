#!/bin/bash
# поднимает PostgreSQL и сервер приложения, если они не запущены
pg_lsclusters | grep -q online || { pg_ctlcluster 16 main start; sleep 4; }
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR/backend" || exit 1
curl -s -o /dev/null localhost:8000/ || { (setsid nohup python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/uvicorn.log 2>&1 &); sleep 4; }
