# Stage 2.12 — shared task connector activation

## Current verified state (2026-11-25)
- Live core: 0e04af007375d82daf8f7d3b36c71abb0c784e0b.
- Live addon: 0.3.54a0, d5e41e4ed45e4e5809b9116144762e961abc68f7; rollback 0aaa709b60173dc752951143badb7617ebab4245.
- Admin run 45699146187, job 139504337655: ACTIVATED_PASS. All existing tunnels, routes and owner access preserved. Worker opt-in was OFF at that release switch; subsequently enabled in admin run 45706554996 (ACTIVE_PASS).
- Real SDK and HTTP fixture passed in run 45697393956. No live ordinary-chat acceptance yet.

## Approved change (owner consent received 25.11.2026; server activation complete)
One shared worker connector for all agents. Reuse existing gpt2 pilot tunnel rather than create a new tunnel. Preserve owner and gpt1 paths during the pilot. Owner explicitly approved one new worker key and reuse of the GPT2 tunnel. No Keycloak, WorkOS, new public listener, paid API, provider credentials, or account/ACL change. No raw secret in chat, Git, CI logs, artifacts or command arguments.

1. Verify active pointers, exact effective service unit, all tunnel service/health states, route fingerprint, DB integrity, owner idle state, main HEAD, and exact pilot config. Stop on drift.
2. Generate one random independent worker bearer on the host, in a new private mode-0600 file owned by ae-runtime. Do not rotate or overwrite any existing key. Validate distinction from every existing authority locally without exporting values. Stage a private Authorization header file for the tunnel client, keep the original pilot header file unchanged for rollback.
3. Stop affected tunnel services and sole MCP writer only in an idle window. Add the opt-in --task-connector-token-file flag to the existing unit. Set only gpt2 pilot upstream URL to http://127.0.0.1:9381/task-mcp and its header file reference to the new worker header file. Preserve tunnel ID, port, control plane, all other configuration. Verify exact desired diff. Use atomic file replacement; retain original unit/config locally, never copy credentials to a GitHub artifact.
4. Restart writer, check /mcp owner status and existing authorized legacy clients, /task-mcp lists exactly task_read and task_submit, cross-credential access returns 401, wrong task capability denied. Restart tunnels; verify readiness and route fingerprint. On failure restore original unit and pilot config, restart original services, verify all original connections and record rollback. No automatic retry on uncertain changes.
5. Using the existing private tunnel and supported ChatGPT UI, connect one shared worker plugin. Do not disclose or export bearer to user or model. If the account cannot make the worker plugin available without also exposing owner/legacy tools, mark that isolation criterion BLOCKED rather than claim chat identity. The old gpt2 connector may need refresh/reconnect after the upstream tool surface changes; never assume existing tool metadata is fresh.
6. Two ordinary chats: issue two disposable synthetic tasks and distinct task grants, deliver only to intended chat using owner-approved private mechanism, test task_read/task_submit and collect both results. Test wrong-task denial and inability to invoke owner tools. A bearer authorizes a task, not an authenticated conversation. No real customer data.
7. Independently verify supported activation/input delivery and return receipt; do not treat local fixture, tunnel readiness or tool invocation as evidence of autonomous chat wake. If no supported mechanism, record BLOCKED. Remain at 21/109 until acceptance criteria are met.

## Approval boundary
Owner approved steps 2–4 on 25.11.2026. New local key and GPT2 upstream change only; no broader access changes. Changing provider/plugin permissions or disabling the other owner/legacy connectors requires separate approval. No secrets or live DB contents in the runbook. No production task writes in preflight.

## Activation receipt
- Netcup run 45706554996 job 139529918321, ACTIVE_PASS. Existing GPT2 tunnel now points to /task-mcp, independent worker bearer, exactly two worker tools. Owner, GPT1, existing credentials and routes preserved. No new tunnels. All 2182 admin tests passed (67 skips), Linux matrix and wheel passed separately. Windows CI remains failed.
- Steps 1–4 complete. Step 5 requires refreshing the ChatGPT connector and verifying actual tools in an ordinary chat. Worker tools not present in this conversation; private connector not returned by plugin search. This is not proof of failure on the user's account. No additional code rollout required until the UI test supplies evidence. Never expose the permanent server bearer to the chat.
- Rollback restores original GPT2 config from its private local backup and removes the exact worker opt-in flag from the service unit, preserving active addon and original credentials; no rollback requested or performed. Original addon rollback remains 0aaa709b60173dc752951143badb7617ebab4245.
