#!/usr/bin/env bash
# Start and verify the migrated AI Agent Engine stack on Oracle.
#
# Run as root AFTER infra/deploy/oracle/oracle_restore_from_package.py.
# It starts only what is already installed and verified; it never downloads
# anything and never touches the source host. Tunnels are started only with
# --with-tunnels, because the OpenAI tunnel ids are also active on the source
# host until the owner accepts the cutover.
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

WITH_TUNNELS=0
if [[ "${1:-}" == "--with-tunnels" ]]; then
  WITH_TUNNELS=1
fi

UNIT_DIR=/etc/systemd/system
RELEASE=/opt/ai-agent-engine/current
STATE=/var/lib/ai-agent-engine/web18-mcp

unit_exists() {
  systemctl list-unit-files "$1" --no-legend 2>/dev/null | grep -q "^$1" && \
    systemctl cat "$1" >/dev/null 2>&1
}

echo "== preflight =="
test -x "${RELEASE}/venv/bin/python" || { echo "RELEASE_MISSING"; exit 1; }
test -f "${STATE}/config.json" || { echo "WEB18_STATE_MISSING"; exit 1; }
test -f "${STATE}/owner-token" || { echo "WEB18_TOKEN_MISSING"; exit 1; }
test -x /opt/ai-agent-engine/web18-mcp/current/venv/bin/python || { echo "ADDON_MISSING"; exit 1; }
echo "preflight PASS"

systemctl daemon-reload

echo "== controller =="
systemctl enable --now ae-controller.service
sleep 3
runuser -u ae-runtime -- "${RELEASE}/venv/bin/python" -I -m ai_agent_engine.controller check --max-age 15

if unit_exists ae-web18-browser.service; then
  echo "== browser MCP =="
  systemctl enable --now ae-web18-browser.service
  for _ in $(seq 1 30); do
    if curl -s -o /dev/null -m 2 http://127.0.0.1:9381/mcp; then
      echo "browser MCP reachable"
      break
    fi
    sleep 1
  done
  systemctl is-active ae-web18-browser.service
fi

for unit in aeweb18-unlimited-48d59141-chromium.service ae-web18-chromium.service; do
  if unit_exists "${unit}"; then
    echo "== chromium ${unit} =="
    systemctl enable --now "${unit}"
    sleep 5
    systemctl is-active "${unit}"
    curl -s -m 5 http://127.0.0.1:9222/json/version | head -c 200
    echo
    break
  fi
done

if [[ "${WITH_TUNNELS}" == "1" ]]; then
  for unit in ae-web18-tunnel.service ae-web18-tunnel-gpt1.service ae-web18-tunnel-gpt2.service; do
    if unit_exists "${unit}"; then
      echo "== tunnel ${unit} =="
      systemctl enable --now "${unit}"
    fi
  done
fi

echo "== timers =="
systemctl enable --now ae-host-check.timer ae-backup.timer
systemctl list-timers ae-backup.timer ae-host-check.timer --no-pager

echo "== backup check =="
systemctl start ae-backup.service
runuser -u ae-runtime -- /usr/bin/python3 /usr/local/libexec/ae-backup.py verify

echo "== state =="
systemctl is-active ae-controller.service
systemctl --failed --no-pager | head -5
echo "ORACLE_STACK_STARTED"
