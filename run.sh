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

# Stop the previous run by recorded pid, never by `pkill -f`. This script's own
# command line contains the uvicorn and cloudflared invocations below, so any
# pattern broad enough to match them also matches the shell running this file,
# and the restart kills itself before it can start anything. Bracketing the
# first character does not save you: the unbracketed text is still right there
# in the same command line.
stop() {
  local pidfile=".run/$1.pid"
  [ -f "$pidfile" ] || return 0
  local pid; pid=$(cat "$pidfile")
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
  fi
  rm -f "$pidfile"
}
stop service
stop tunnel

nohup "$VENV/bin/uvicorn" app.api:app --host 0.0.0.0 --port "$PORT" \
  > .run/service.log 2>&1 &
echo $! > .run/service.pid

# --protocol http2 is mandatory here: QUIC/UDP is blocked on this network and the
# default transport registers then dies without ever serving.
nohup cloudflared tunnel --protocol http2 --url "http://localhost:${PORT}" \
  > .run/tunnel.log 2>&1 &
echo $! > .run/tunnel.pid

for _ in $(seq 1 40); do
  # -a because cloudflared writes control characters into its log, and without
  # it grep calls the file binary and prints "binary file matches" instead of the
  # URL — the bring-up then reports no tunnel while the tunnel is up and serving.
  URL=$(grep -aoE 'https://[a-z0-9-]+\.trycloudflare\.com' .run/tunnel.log | head -1)
  [ -n "${URL:-}" ] && break
  read -rt 1 <> <(:) || true
done

# /acc/health, not /health: every route in this app is under /acc, and probing
# the bare path 404s and reports a healthy service as dead.
curl -sf -o /dev/null "http://localhost:${PORT}/acc/health" \
  && echo "service healthy on :${PORT}" \
  || echo "service NOT healthy — see .run/service.log"

if [ -n "${URL:-}" ]; then
  printf '\n  ROOT MAPPING TARGET ->  %s\n\n' "${URL#https://}"
  echo "  Paste the bare host (no https://) into Activities -> URL Mappings, root '/'."
else
  echo "no tunnel URL yet; check .run/tunnel.log"
fi

echo "logs: .run/{service,tunnel}.log"
echo "stop: kill \$(cat .run/service.pid) \$(cat .run/tunnel.pid)"
