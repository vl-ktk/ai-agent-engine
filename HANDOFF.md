# HANDOFF — WEB-18 / 7.11 — 24.11.2026

## Objective
Complete an autonomous GPT1 → kernel → GPT2 → kernel → GPT1 cycle through an authorized browser execution channel. No manual switching between chats. Do not repeat already-proven MessageBus or chat registration tests.

## Verified state
- Both existing project chat routes registered, revision 1, by [Netcup run #45278606195](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45278606195), SUCCESS, `OWNER_PROVIDED_GPT2_ROUTE_PERSISTED`. GPT1 preserved; same TaskInbox writer. Source PRs #199, #200, #201.
- Latest owner-authorized rollout [#45390685414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45390685414) succeeded. Live core remains `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; isolated addon is `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback `d083a0c5d20c6425754326bdd16a8debd7c9af34`. Configuration and both route records were preserved; the core and Chromium profile were not changed.
- Existing test message `msg_ec92f03c80d24c25b27480a03cbe2b64` was last verified PENDING, provider_ack=false. Do not fabricate a reply or blindly resend.
- Source now includes `ChatGPTProjectMailWorker` and the trusted `OwnerBrowserRuntime.deliver_project_mail` entry. It uses the same TaskInbox writer, task audit and browser lease to execute a prebound CDP recipient turn and return its observed response to the GPT1 mailbox. No genuine model E2E has been established.

## Latest actual check
- The updated Browser Cloud now exposes the existing ChatGPT tabs through the supported interface. Owner route metadata was delivered privately in kernel notice `msg_9dc6bc15676c460f815dabfbb2ad8672`; no raw route URL is published here.
- One source prompt was submitted to the registered GPT1 chat in task `task_e240e75443c04c778652d7cef462113f`. The UI explicitly returned "You've reached the maximum length for this conversation". There was no new assistant response. No retry or original mailbox-message resend occurred.
- A Project new-chat button attempt in task `task_c2e1ad4e6fea4c11980a5902456ba66c` returned ACTION_UNCERTAIN, operation `op_rot_project_newchat_6f72b190`. It was not replayed. A separate read-only task inspected existing pages; no newly persisted Project chat was observed. All these tasks ended without a completion ACK.
- The Project composer contains a preexisting 152-character connection-check draft. A proposed backup to the owner's gpt1 mailbox was rejected by automatic approval review because that exact private-payload transfer lacked specific approval. The transfer and replacement were not performed. A specific owner question is pending; do not bypass the rejection or overwrite/export the draft without the required answer.
- Next: after the specific draft decision, create one replacement GPT1 Project conversation using the supported UI, preserve the old chat and route history via verified CAS rotation, then run the bounded GPT1 → kernel → GPT2 → kernel → GPT1 acceptance. Do not replay the uncertain button operation.
- Owner previously stated special permission was supplied. The recorded status is OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE; do not claim independent verification of unspecified terms.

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

## Source mailbox browser executor

`chatgpt_web_mail_worker.py` connects a trusted, exact-route `CDPBrowserPort` to
the existing MessageBus. UNKNOWN_SEND is committed before external work, the
response is persisted before an idempotent `in_reply_to` result is queued for
gpt1, and only then is the destination slot released. Mailbox/provider ACKs
are not fabricated. The source chat must receive its mailbox result through an
authorized active session; this does not wake a dormant ordinary chat.
The host entry uses the active task, existing writer, permission audit and
exclusive browser lease; it is not exposed as a new unrestricted MCP tool.
No Netcup deployment/configuration was performed. Live completion is blocked
on a supported interface exposing the registered ChatGPT conversations.

## Live rollout evidence — 24.11.2026

Read-only preflight proved the exact old addon, healthy core/addon/tunnel,
SQLite integrity and two route records. The separate persistent Chromium unit
was inactive and was left unchanged. Rollout installed only the isolated addon,
took an idle/stopped-service database backup, preserved config/route hashes,
restarted addon/tunnel and passed authenticated MCP IDLE/27-tool and HTTP 401
checks. Rollback restores only the previous source, never old DB rows over
new data. Three source-rollback/ordering tests passed; admin gate ran 1973 tests
successfully (40 optional skips) before the privileged connection.
