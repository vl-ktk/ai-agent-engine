# HANDOFF — WEB-18 / 7.11 — 24.11.2026

## Objective
Complete an autonomous GPT1 → kernel → GPT2 → kernel → GPT1 cycle through an authorized browser execution channel. No manual switching between chats. Do not repeat already-proven MessageBus or chat registration tests.

## Verified state
- Both existing project chat routes registered, revision 1, by [Netcup run #45278606195](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45278606195), SUCCESS, `OWNER_PROVIDED_GPT2_ROUTE_PERSISTED`. GPT1 preserved; same TaskInbox writer. Source PRs #199, #200, #201.
- Last verified live core: `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; addon: `d083a0c5d20c6425754326bdd16a8debd7c9af34`; previous addon for rollback: `58fb7bfd780040ed4448f668a3c45f48f46da2c4`. No redeployment in this turn.
- Existing test message `msg_ec92f03c80d24c25b27480a03cbe2b64` was last verified PENDING, provider_ack=false. Do not fabricate a reply or blindly resend.
- Source dispatcher `ai_agent_engine/chatgpt_web_mail_dispatch.py` is a durable preparation/send-intent gate, not a complete live browser executor. No genuine model E2E has been established.

## Latest actual check
- Main before handoff: `8c381a713c32db2cd3deeee893f81bb3928b2297`.
- Started the connected Browser Cloud task `task_19525fe740bc43ac8e49b0c9db8cac1c`, RUNNING, unknown_operations=0.
- The supported `browser_tabs` call exposed four github.com tabs and no ChatGPT tabs. No permitted GPT2 tab was available to select for execution.
- Ended this task without any navigation, fill, click, send, response extraction, or retry. ENDED, completion_ack=false. Subsequent MCP status IDLE; session hint authenticated=false, can_wake_chat=false.
- Owner previously stated special permission was supplied. The prior recorded status is OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE. A search of accessible project files and prior personal context did not retrieve the original permission; do not claim that the document never existed or invent its terms.

## Remaining acceptance
Use a genuinely authorized execution interface that exposes the two registered chats and supports model turns; integrate the actual browser worker with the kernel, verify real response attribution and return to GPT1, then restart/recovery verification. Do not bypass connector host protections using owner-admin scripts, alternative drivers, or changed permissions. No new chat creation, no repeated manual test, no fake success. Status: PARTIAL / BLOCKED on supported execution channel.

No production services, routes, secrets, working data, or releases were modified in this turn. Other executors' branches untouched. Historical detail remains in [previous HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/8c381a713c32db2cd3deeee893f81bb3928b2297/HANDOFF.md).

## Owner-requested history and browser operator change — 24.11.2026

Local history rewrite excludes the two owner-specified commit objects from main.
The foundational browser implementation and session-metadata safeguards remain
necessary to preserve subsequent functionality. The generic operator's site,
URL, loopback-CDP and original-tab restrictions are removed; explicit task gates
and audits remain supported. See WEB18_BROWSER_OPERATOR.md for current behavior.
The Chromium nested-heading fixture now builds its adversarial DOM explicitly.
No Netcup services, private routes, deployment pins or working data were changed.
Old deployed version SHA values above remain historical facts, not new deployment
instructions. Backups are local Git bundles; GitHub pull-request refs are managed
by GitHub and cannot be removed with a normal branch force-push.

## Follow-up browser access audit — 24.11.2026

Removed the remaining loopback-only check in the older CDP transport, the
route-host's duplicate site/URL allowlist, required legacy runtime scope fields,
and the factory's one-CDP-endpoint-per-agent restriction. Shared endpoints now
use one in-flight lock across ports; conversation identities remain distinct.
Exact owner/chat verification, task auditing and uncertain-send recovery remain.
No Netcup deployment/configuration/data changes are included. This is source
and synthetic test verification, not live ChatGPT model E2E acceptance.
