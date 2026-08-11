#!/usr/bin/env bash
# Brings up the service and a public tunnel, then prints the value to paste into
# Developer Portal -> Activities -> URL Mappings -> root "/".
set -uo pipefail
cd "$(dirname "$0")"

VENV=/home/deathstar/.venvs/accelerator
PORT=${ACC_PORT:-8151}

set -a
[ -f ~/.config/hivemind/voyage.env ] && . ~/.config/hivemind/voyage.env
[ -f .env ] && . .env
set +a

if [ -z "${DISCORD_CLIENT_ID:-}" ]; then
  echo "warning: DISCORD_CLIENT_ID unset — the UI will load but cannot authenticate."
  echo "         put it in .env (see .env.example) once the app exists in the portal."
fi

mkdir -p .run
pkill -f 'uvicorn app.api:app' 2>/dev/null || true
pkill -f "cloudflared tunnel --protocol http2 --url http://localhost:${PORT}" 2>/dev/null || true

nohup "$VENV/bin/uvicorn" app.api:app --host 0.0.0.0 --port "$PORT" \
  > .run/service.log 2>&1 &

# --protocol http2 is mandatory here: QUIC/UDP is blocked on this network and the
# default transport registers then dies without ever serving.
nohup cloudflared tunnel --protocol http2 --url "http://localhost:${PORT}" \
  > .run/tunnel.log 2>&1 &

for _ in $(seq 1 40); do
  URL=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' .run/tunnel.log | head -1)
  [ -n "${URL:-}" ] && break
  read -rt 1 <> <(:) || true
done

curl -sf -o /dev/null "http://localhost:${PORT}/health" \
  && echo "service healthy on :${PORT}" \
  || echo "service NOT healthy — see .run/service.log"

if [ -n "${URL:-}" ]; then
  printf '\n  ROOT MAPPING TARGET ->  %s\n\n' "${URL#https://}"
  echo "  Paste the bare host (no https://) into Activities -> URL Mappings, root '/'."
else
  echo "no tunnel URL yet; check .run/tunnel.log"
fi

echo "logs: .run/{service,tunnel}.log"
echo "stop: pkill -f 'uvicorn app.api:app'; pkill -f 'url http://localhost:${PORT}'"
