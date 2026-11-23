# WEB-18: ordinary ChatGPT MCP session metadata, OFFLINE feasibility

**23 November 2026, owner-directed GPT work.** No ChatGPT Work, Work Chat, Sites, Dots or paid inference service is part of the accepted design. Two *different ordinary ChatGPT chats* remain a live acceptance requirement. This note does not claim that independent chats can be activated by a server.

## Officially documented interface

OpenAI's plugin changelog ([2026-01-15](https://developers.openai.com/plugins/changelog)) states that tool calls carry `_meta["openai/session"]`, an anonymized conversation identifier for correlation within a ChatGPT session. This is a **hint for correlating requests**, not a signed authentication token, a documented remote-chat address or a trigger to launch a dormant conversation.

The Python MCP SDK v2 allows tool handlers to receive a server-injected `Context` invisible to model tool arguments and exposes the raw inbound request context. Local MCP client test code can also supply arbitrary `meta` fields per call. Therefore a role, owner, project or permission **must never** be granted solely because an `openai/session` value is present. The current MCP `agent_id=gpt1/gpt2` options select logical mailboxes under the same owner connector; two independent ChatGPT sessions are not authenticated by that API.

## What the new test proves and what it does not

`tests/test_ordinary_chat_mcp_session_meta.py` uses a **real MCP Client/MCPServer in memory** without network, user cookies, browser, ChatGPT, or server changes. It exercises two synthetic session hints, repeat correlation, missing/malformed metadata, invisible context parameter, and a fail-closed default for a client-forged hint. For privacy, test tool output only includes SHA-256 fingerprints of synthetic session identifiers, never raw identifiers. The test is mandatory in the pinned SDK package CI (`mcp==2.3.0`), even when the default unit jobs do not install the optional SDK.

**Not proved:** ChatGPT Cloud actually forwards that metadata through the owner Tunnel in our deployment; stable session across reconnect; session authenticity under shared owner bearer; registration of trusted role claims; any auto-trigger of a second ordinary chat or hands-free GPT↔GPT exchange. No production deployment and no live ChatGPT Web send.

## Next narrow gates, in order

1. Inspect actual deployed MCP SDK/transport path and verify that request metadata is preserved end-to-end in the existing allowed Cloud MCP tool invocation. Do not print raw session IDs to ChatGPT, logs or GitHub. Use presence/equality or salted/HMAC correlation only, with explicit egress controls.
2. Design a private owner-approved session-to-`agent_id` enrollment and revocation mechanism. Transport authenticity and owner authorization must be checked independently; client-provided `_meta` cannot grant access. Never allow one chat to impersonate another via a model-controlled agent_id.
3. Separately identify a supported and verified mechanism to activate another ordinary ChatGPT conversation when its mailbox receives a message. MCP Events currently document Work/dots, so they are outside owner requirements. No claim of automatic activation until true two-chat live E2E.

## Versions and rollback
Source baseline prior to this branch: `main=61a4f530b0ab0014ff4ed700b3f9d4f6db8f71fa` following the exact documentation-only revert of rejected Codex PR #143 (PR #144). Live Netcup browser addon remained `6de308261748448fc38cbb4a0378e2fd6543803b` after accepted job #45193688338, core release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. This PR adds an isolated test, a CI test invocation and documentation only. Revert those changes if needed; do not delete or migrate SQLite and do not redeploy for this test.
