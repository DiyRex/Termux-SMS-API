#!/data/data/com.termux/files/usr/bin/env bash
# Start the SMS server with a wake-lock so Android doesn't kill it.
set -euo pipefail

cd "$(dirname "$0")"

if [[ -z "${SMS_TOKEN:-}" ]]; then
  if [[ -f .env ]]; then
    # shellcheck disable=SC1091
    set -a; source .env; set +a
  fi
fi

if [[ -z "${SMS_TOKEN:-}" ]]; then
  echo "SMS_TOKEN not set. Create .env from .env.example or export it." >&2
  exit 1
fi

termux-wake-lock || true
trap 'termux-wake-unlock || true' EXIT

exec python sms_server.py
