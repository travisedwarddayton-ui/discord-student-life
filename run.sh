#!/usr/bin/env bash
# Makes sure the Activity's origin is up, and prints the value that belongs in
# Developer Portal -> Activities -> URL Mappings, root "/".
#
# That value no longer changes. secplus.realtimedata.ai is a proxied CNAME onto
# the shared `apostles` named tunnel, published by ops/publish_hostname.py, and
# both halves of it live on Cloudflare rather than on this box. Paste it once.
#
# The old behaviour — a fresh cloudflared quick tunnel on every run — is still
# here behind --quick, because it is the fallback when the Cloudflare route
# itself is broken. It is a fallback and not the default for a reason: a quick
# tunnel expires, an Activity has no address bar to show an error in, and what
# an expired tunnel looks like from inside Discord is a white screen that is
# indistinguishable from a bug in the app.
set -uo pipefail
cd "$(dirname "$0")"

PORT=${ACC_PORT:-8151}
HOSTNAME_STABLE=secplus.realtimedata.ai
QUICK=false
[ "${1:-}" = "--quick" ] && QUICK=true

# A user unit, not a system one: `sudo systemctl daemon-reload` revokes --gpus
# from every running container on this box, and one of them is the Apostles
# hallucination gate. See ops/accelerator-rag.service.
if ! systemctl --user is-active --quiet accelerator-rag; then
  echo "starting accelerator-rag…"
  systemctl --user start accelerator-rag
fi

for _ in $(seq 1 30); do
  curl -sf -o /dev/null "http://localhost:${PORT}/acc/health" && break
  read -rt 1 <> <(:) || true
done

# /acc/health, not /health: every route in this app is under /acc, and probing
# the bare path 404s and reports a healthy service as dead.
if curl -sf -o /dev/null "http://localhost:${PORT}/acc/health"; then
  echo "service healthy on :${PORT}  ($(systemctl --user is-active accelerator-rag))"
else
  echo "service NOT healthy — systemctl --user status accelerator-rag"
  echo "                     journalctl --user -u accelerator-rag -n 50"
  exit 1
fi

if [ "$QUICK" = false ]; then
  CODE=$(curl -s -m 20 -o /dev/null -w '%{http_code}' "https://${HOSTNAME_STABLE}/acc/health")
  if [ "$CODE" = "200" ]; then
    printf '\n  ROOT MAPPING TARGET ->  %s\n\n' "$HOSTNAME_STABLE"
    echo "  Already correct in the portal if you have pasted it once before."
    exit 0
  fi
  echo "stable hostname answered ${CODE}, not 200."
  echo "  the route: ops/publish_hostname.py --dry-run"
  echo "  the tunnel: systemctl status cloudflared-apostles"
  echo "  or fall back to a throwaway tunnel: ./run.sh --quick"
  exit 1
fi

mkdir -p .run

# Stop the previous quick tunnel by recorded pid, never by `pkill -f`. This
# script's own command line contains the cloudflared invocation below, so any
# pattern broad enough to match it also matches the shell running this file,
# and the restart kills itself before it can start anything. Bracketing the
# first character does not save you: the unbracketed text is still right there
# in the same command line.
if [ -f .run/tunnel.pid ]; then
  pid=$(cat .run/tunnel.pid)
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && kill "$pid" 2>/dev/null
  rm -f .run/tunnel.pid
fi

# --protocol http2 is mandatory here: QUIC/UDP is blocked on this network and the
# default transport registers then dies without ever serving.
nohup cloudflared tunnel --protocol http2 --url "http://localhost:${PORT}" \
  > .run/tunnel.log 2>&1 &
echo $! > .run/tunnel.pid

for _ in $(seq 1 40); do
  # -a because cloudflared writes control characters into its log, and without
  # it grep calls the file binary and prints "binary file matches" instead of
  # the URL — the bring-up then reports no tunnel while the tunnel is serving.
  URL=$(grep -aoE 'https://[a-z0-9-]+\.trycloudflare\.com' .run/tunnel.log | head -1)
  [ -n "${URL:-}" ] && break
  read -rt 1 <> <(:) || true
done

if [ -n "${URL:-}" ]; then
  printf '\n  ROOT MAPPING TARGET ->  %s\n\n' "${URL#https://}"
  echo "  Throwaway. It expires, and an expired one is a white screen, not an"
  echo "  error. Repaste it now and use the stable hostname once it is back."
else
  echo "no tunnel URL yet; check .run/tunnel.log"
fi
