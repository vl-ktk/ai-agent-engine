# Native ordinary-chat activation: isolated test

Status: NOT RUN in ChatGPT. No production deployment. This is a direct test of the missing provider interface, not another registry/queue feature.

Official references (26 Nov 2026):
- https://developers.openai.com/plugins/build/chatgpt-ui — standard MCP Apps ui/message.
- https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#prompt-target-and-send-behavior — active/new target only; immediate submission is supported by the protocol, subject to host behavior.
- https://developers.openai.com/plugins/build/mcp-events — Work/dots, not ordinary chat activation.
- https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt — event-triggered tasks run in Work.
- https://openai.com/policies/terms-of-use/ — respect host permissions, no restriction circumvention.

Probe creates a separate MCPServer object only. Do not add it to production or change the shared worker tool list without owner approval. Host it in an explicitly authorized isolated private test endpoint and connect once as an owner-approved test app. It does not require a paid inference API. Open it in an ordinary test chat, not Work. Render the probe, verify the advertised capability, explicitly authorize the single fixed test message. Observe whether the host submits it after three seconds without further input and whether the real chat returns AIE_NATIVE_UI_OK. If host asks for confirmation, refuses, or closes the app, stop and record the result; do not simulate user actions or bypass the host. An error-free bridge reply is not acceptance.

Only if the actual host supports and permits unattended use after explicit bounded opt-in, and maintains the UI in two distinct ordinary chats, evaluate whether a supported app-side subscription/pull channel can drive one authorized message on a real kernel event. No arbitrary target chat ID is documented; each chat would need its own active panel. Do not assume persistence in background tabs, provider permission, identity, or external wake. Test both panels and finally exactly three real cycles without subsequent owner or orchestrator dispatch calls. If the host cannot support this, record the limitation rather than adding unrelated code.

Baseline: 0.3.66a0 active addon 729e6ccf2c2cd0659bd5325f8138557346996405; rollback 3f940307bf413afe8d5d92762a3e87e5aff873a0. No version change. 2.12 remains partial.
