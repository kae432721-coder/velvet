#!/usr/bin/env bash
# ./start.sh         -> only this computer can use Velvet
# ./start.sh phone   -> phones on your Wi-Fi can use it too, after logging in with the password from Settings
cd "$(dirname "$0")"
source venv/bin/activate
if [ "${1:-}" = "phone" ]; then
  export VELVET_LAN=1
  exec uvicorn backend.main:app --host 0.0.0.0 --port 8000
fi
exec uvicorn backend.main:app --host 127.0.0.1 --port 8000
