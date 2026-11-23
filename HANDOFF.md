# HANDOFF — 2026-11-23 — WEB-18 live transport acceptance

Owner authorizes complete WEB-18 under issue #113, including access/setup/deploy
inside AI Agent Engine; no paid inference or new paid resources. Remain on WEB-18.

## Confirmed deployed runtime
- PR #115 source `27fade1999fb2fd7591df6e307f40a6aee3f8932`, 0.3.52a0.
- LIVE Actions [45148181004](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45148181004):
  authenticated HTTP MCP, 22 tools, status call PASS; systemd
  `ae-web18-browser.service` enabled, bound to 127.0.0.1:9381.
- Addon current: /opt/ai-agent-engine/web18-mcp/releases/27fade1999fb2fd7591df6e307f40a6aee3f8932.
  Persistent owner TaskInbox/SQLite is /var/lib/ai-agent-engine/web18-mcp, one
  writer. Fixed owner/project/worker authority, grants expiry, durable operation
  intent/receipt, UNKNOWN/restart HOLD, verified page-text completion.
- Existing core remains `0e04af007375d82daf8f7d3b36c71abb0c784e0b` (0.3.11a0).
  Controller/backup remain active; original two browser pages untouched by install.
- Runtime rollback: `systemctl disable --now ae-web18-browser.service`.
  Preserve state; restart produces HOLD for interrupted tasks, never replay.

## Current transport work
- PR #116 merged `562ea60b03c014c2dbf1b35de10bb696e51fe12e`.
  CI 45151841284: Ubuntu 3.11/3.12/3.13 and package PASS; Windows known POSIX FAIL.
- Owner created private Platform tunnel `tunnel_6b040df11c508191936117f9eac0d6d2`
  and runtime key restricted to Tunnels Read+Use (expires 23 December 2026).
  Actual key encrypted into repository Actions secret AE_WEB18_TUNNEL_RUNTIME_KEY;
  local one-use form confirmed success. No plaintext key in source, logs or chat.
- Live browser acceptance 45152450081 stopped BEFORE any browser MCP call:
  cleaned PATH could not locate runuser. Fix uses /usr/sbin/runuser.
  No task/action was admitted by that attempt.
- Tunnel client archive v0.0.21 verified against official SHA-256
  9e91a539e3ae1c436d499f216a1d7514b3c86cc7779032f41b2a05821d74b03a.
  Actions 45154529063 extracted binaries but failed CLI inspection because the
  official Cobra CLI uses --version, not a version subcommand. No daemon/key
  installed by this job. The installer now accepts existing binaries only after
  byte-for-byte comparison against the freshly verified official archive.
- Prepared connect installer: fixed private tunnel, file-referenced runtime
  key and upstream bearer, non-root isolated systemd, loopback health, doctor,
  readiness, rollback `systemctl disable --now ae-web18-tunnel.service`.
  Key delivery is isolated from build steps; staging copies removed after secure
  install. This installer is NOT yet live verified.
- Prepared private plugin package plugins/ai-agent-engine-browser (0.1.0);
  not yet created/installed or verified from ChatGPT.
- New portable local tests confirm invalid input cannot access GitHub auth and
  GitHub receives sealed ciphertext only (2 PASS, real synthetic PyNaCl decrypt).

WEB-18 remains [ ] PARTIAL: real browser HTTP E2E and real ChatGPT invocation
still pending. Consumer ChatGPT Web auto-Send remains POLICY_HOLD.
Do not call source-only/HTTP smoke a ChatGPT acceptance.

Next: publish checked fixes, inspect/reuse official client, run live browser
acceptance, connect tunnel with readiness evidence, create/install private
plugin and confirm a real ChatGPT browser task. Update this handoff and the
single IMPLEMENTATION_ROADMAP with actual commits/results before closure.
