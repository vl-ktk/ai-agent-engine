# HANDOFF — 2026-11-23 — WEB-18 live integration in progress

Owner authorizes full WEB-18 completion under issue #113, including technical
setup and production deployment, without paid inference or new paid resources.
Remain on WEB-18; do not start another roadmap item.

- Candidate source 0.3.52a0, PR #115; tested code
  4fe29630918d9cd10b49599fe74aad059a73aa24.
- CI 45147334020: Linux 3.11/3.12/3.13 and isolated wheel PASS;
  1781 core tests on 3.12 (31 optional skips); 32 mandatory MCP/runtime/HTTP
  checks plus stdio and disposable Chromium PASS. Windows still fails the
  prior POSIX-specific suite; see WEB18_OWNER_RUNTIME.md.
- Long-lived authenticated loopback MCP runtime now implemented:
  one SQLite writer, fixed host authority, durable task admission/grants expiry,
  operation-id journal, UNKNOWN/restart HOLD, no automatic repeat, verified
  page-text completion and scoped persistent result. Guarded systemd installer
  prepared, not yet executed.
- Live baseline confirmed by Actions 45144905563:
  existing core release 0e04af007375d82daf8f7d3b36c71abb0c784e0b,
  controller/backup active; CDP has two pages. No browser MCP/Tunnel active.
  That core release is the rollback baseline and is not replaced by the addon.
- OpenAI Platform personal organization login succeeded using alternate MFA.
  No existing tunnels or runtime keys were found. Tunnel creation form and
  key form (Restricted: Tunnels Read+Use only, 30 days) are prepared in Chrome.
  A browser security-policy confirmation for creating the tunnel is pending.
  No key was generated or exported.
- Existing personal plugins were inspected by metadata only; no AI Agent Engine
  plugin found. Do not touch Qwen or social MCP plugins.
- WEB-18 remains [ ] PARTIAL. No real ChatGPT MCP tool call or live browser
  acceptance yet; no deployment result may be inferred from source tests.
  Consumer ChatGPT Web Send/ACK remains POLICY_HOLD.

Next: deploy the checked owner MCP service with its rollback; real authorized
HTTP/browser E2E on allowed pages; configure Tunnel/runtime key securely;
create/install the private plugin and verify a real ChatGPT call. Then update
this handoff and the single IMPLEMENTATION_ROADMAP with actual evidence.

[Runbook](./infra/orchestrator/WEB18_OWNER_RUNTIME.md).
