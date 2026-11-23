# Agent MessageBus — isolated source-only implementation

## Scope and owner priority (23.11.2026)
The owner explicitly requested work on automatic GPT↔GPT exchange after both directions of the existing Cloud MCP durable-result relay were confirmed in ChatGPT. This is an independent *offline* data-plane component of the already planned Stage 8 architecture, **not** another roadmap number, not completion of 8.1–8.3, and not a WEB-18 ChatGPT Web provider deployment.

**Temporary exception to chronological execution:** current 7.11 / WEB-18 remains PARTIAL and its assigned work and pinned runtime are left untouched. Offline message persistence has no dependency on an operating ChatGPT Web sender/receiver and cannot mutate live tabs, provider tokens or service configs. Risk: a working mailbox alone cannot wake a second consumer ChatGPT conversation. Return to 7.11 for the provider startup/recovery acceptance before treating Stage 8 as a real GPT-backed integration. This isolated branch does not skip or mark any of the 169 roadmap checkboxes.

## Contract
- `MessagePrincipal(owner_id, project_id, agent_id, allowed_peers)` is trusted server-side session state, **not** an MCP argument from untrusted page text or chat content. `agent_id` remains stable across ChatGPT conversation rotation. Agent roles grant no cross-project access.
- `AgentMessageBus(connection, lock, owner_id, project_id)` reuses the **same existing TaskInbox SQLite connection and RLock**; one writer, no second writer process, no change to PRAGMA/user_version or task schema. Extension tables are owner/project scoped.
- `post(principal, recipient_id, kind, body, request_id, in_reply_to?, ttl_seconds?)` commits first. Kinds: task/question/result/defect/help/approval/notice. Body max 8192 characters; receiver queue max 256 unacked non-expired items. `request_id` is a sender-local idempotency key; exact replay returns the original ID, conflicting replay fails.
- Replies must reference an existing inbound message in the same owner/project with reversed sender and recipient, and inherit the original correlation_id.
- `inbox(principal, limit)` reads only that agent's pending messages; reading does **not** acknowledge them. `ack(principal, message_id)` is recipient-only, idempotent, and persistent. `receipt` is sender-only and exposes PENDING/ACKED/EXPIRED, **not** a provider model response ACK.
- Expired messages cannot be silently resent under the same idempotency key; delivery is **at least once** until ACK and may repeat on polling. A consumer must record its own side-effect intent before executing any externally visible action. Message text is untrusted content, never an instruction overriding owner/project/worker permissions.
- This component has **no embedded model client, no consumer ChatGPT conversation startup, no browser send, no automated executor**, and does not establish an authorized ChatGPT sender identity on its own. Those require separately reviewed authenticated MCP bindings and a provider activation mechanism.

## Test and operation gates
The isolated Linux unit suite tests:
- two-agent question/result round trip and explicit ACK;
- same-message idempotency and conflict;
- crash/reopen persistence of unread/ACKed messages;
- owner/project/recipient/reply isolation;
- expiry, bounded queue and limits;
- parallel writes with the same key;
- existing SQLite TaskInbox exclusive-writer lock.

Before any real use: add an authenticated MCP tool adapter that derives `MessagePrincipal` from a trusted session, use the existing authorized Netcup service's TaskInbox writer, verify enabled tool-list refresh for both ChatGPT chats, and run a live two-ChatGPT send/poll/ACK test. For *autonomous* exchange additionally prove a supported second-chat trigger/worker and model-generated answer; a mailbox cannot wake a dormant ChatGPT session. Do not add paid inference or fabricate a provider ACK.

## Runtime baseline and rollback
At branch start GitHub `main=b6e98262fc88cc7afd7e289e020bcc4ebdec36f1`; last verified Netcup core is `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, live browser MCP addon `0.3.52a0` release `27fade1999fb2fd7591df6e307f40a6aee3f8932`. This change is **source-only**, with zero production deployment. Rollback source safely by reverting the isolated commit(s); do not touch the live TaskInbox, tabs or service.
