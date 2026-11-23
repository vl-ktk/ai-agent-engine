# WEB-18 owner MCP runtime — 0.3.52a0

Status: source verified, host deployment and ChatGPT tunnel acceptance pending.
This runbook is technical evidence inside WEB-18, not a second project plan.

## Authority and process

One long-lived HTTP process owns one production WEB-18 TaskInbox/SQLite store.
It reuses that same SQLite connection for admission, state, permission audit,
absolute grant expiry, browser intents and result receipts. Tunnel channels do
not spawn another TaskInbox. A competing process fails on the POSIX flock.

The host fixes owner/project/worker, approved HTTPS paths, CDP endpoint and TTL
in an owner-only 0600 configuration. MCP arguments cannot change those fields.
A preauthorized owner can start another browser task with an admission key;
the trusted service supplies only EXECUTE_TOOL and EXTERNAL_REQUEST grants.
Permission revocations, emergency holds and task state remain enforced by core.

The service listens only on 127.0.0.1:9381 and requires a unique bearer token.
Systemd runs it as ae-runtime with a private writable state directory,
ProtectSystem, ProtectHome, NoNewPrivileges and control-group termination.
Browser pages and returned content remain untrusted. This is trusted owner
automation, not execution of arbitrary downloaded code.

## Tools and workflow

The 17 browser tools are complemented by browser_task_start, browser_task_status,
browser_task_finish, browser_task_result and browser_task_end (22 total).
Start with a stable request_id, title and prompt. Read tabs and observe an actual
PNG. Every mutating browser call requires a distinct operation_id; reuse an ID
only to retrieve a recorded receipt. After an effect, obtain another observation.

A command intent commits UNKNOWN before execution. A returned command records
a hash receipt; a retry does not execute it again. Unknown outcomes block new
commands. This is not exactly-once delivery to a remote website. A client that
uses a new ID for a deliberately repeated action requests a new action.

browser_task_finish(expected_text, summary) checks that exact text against a
fresh scoped accessibility snapshot, records its hash and a private model
report, and transitions the task to succeeded. It proves observed page text,
not truth of website claims or arbitrary business success. It never fabricates
a provider ACK. browser_task_result returns that evidence after restart.

## Recovery

Every process restart changes active browser sessions to HOLD. It does not
reconnect and replay commands, extend grants, or reuse stale tab/frame IDs.
Inspect the site outcome through the owner browser, then use browser_task_end
to terminate the held task and start a new task if appropriate. The old command
journal remains in the private database. Tabs predating the new session are
protected against modification and closure; retained tabs are not silently
reclassified as disposable. Only tabs created by the current session can close.

The installer creates an immutable release under
/opt/ai-agent-engine/web18-mcp/releases/<source> and a current symlink.
The canonical browser-task state is /var/lib/ai-agent-engine/web18-mcp,
separate from the legacy controller database; it is a persistent application
queue, not the disposable synthetic pilot. The existing controller release,
legacy DB, browser profiles and original tabs are not replaced.

Initial rollback: systemctl disable --now ae-web18-browser.service.
Preserve its private state and release; never restore a stale database over
new tasks. Re-enabling the service produces HOLD for prior active work.

## Connection still required

OpenAI Secure MCP Tunnel must be associated with the intended personal
organization and ChatGPT workspace. Its runtime key needs only Tunnels Read
and Use, with no inference permissions. The tunnel-client runs on Netcup and
injects the host-only upstream bearer header from a private file. A private
plugin connects using the verified tunnel ID. The personal workspace/tunnel
association is part of the owner trust boundary; do not share this tunnel.

Do not report ChatGPT connectivity from local HTTP or MCP Client tests.
Acceptance requires a real ChatGPT tool call through the installed private
plugin, multiple tabs, real allowed websites, screenshot, action, verification,
durable receipt and unchanged original drafts. Consumer ChatGPT Web message
automation remains POLICY_HOLD.

## Checks

Code 4fe29630918d9cd10b49599fe74aad059a73aa24:
[CI 45147334020](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45147334020).
Linux Python 3.11/3.12/3.13 PASS; Python 3.12 core suite: 1781 tests,
31 optional tests skipped. Package job runs 32 mandatory MCP/runtime/real-HTTP
checks without the earlier HTTP import skip; separate stdio and disposable
Chromium subprocess checks PASS.

Windows FAIL is analyzed, not hidden: prior fcntl/pwd/geteuid/POSIX modes and
symlink assumptions. This Linux service does not claim a native Windows
TaskInbox writer. New runtime tests explicitly identify the Linux boundary.

A pre-existing WEB-09 test assumed a submitted thread had already queued.
Its observation now waits for that queue condition with a bounded deadline;
production WEB-09 logic was not changed.

Live pre-deploy baseline:
[Actions 45144905563](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45144905563):
core 0e04af007375d82daf8f7d3b36c71abb0c784e0b, controller/backup active,
CDP 9222 has two pages, browser MCP and tunnel inactive. No page contents or
credentials were exported.
