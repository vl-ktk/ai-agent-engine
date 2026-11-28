# 2.18 — Provider/mode/action matrix

**Историческая справка, не действующая задача.** 28.11.2026 владелец исключил самостоятельное исследование провайдеров из плана. Сохранённые ниже выводы не определяют очередь работ. Допустимость конкретных действий проверяется в их технической приёмке; отсутствие подтверждения не является разрешением.


Дата проверки официальных источников: 28.11.2026. Новый ID 2.18 (прежний 3.6). Scope: обычные ChatGPT-чаты, существующий owner/Workers MCP и Netcup send-only dispatcher; контракт infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md. Технический PASS 2.12 не пересматривается. Другие модели пока не назначены в этой приёмке. Не менять транспорт, подписку, права или production.

## Матрица

| Provider | Mode | Action | Status | Source (28.11.2026) |
|---|---|---|---|---|
| OpenAI | Chat, installed MCP | Chat-initiated tool call to read task data; server validates scope, returns data | DOCUMENTED; prior project technical PASS | S2, S3 |
| OpenAI | Chat, installed MCP | Chat-initiated write/result call | DOCUMENTED conditionally; permissions and required approvals apply; prior project technical PASS does not establish plan-wide entitlement | S2, S3 |
| OpenAI | Chat, subscription | Custom MCP plan eligibility | ACCOUNT-SPECIFIC; Help Center describes full MCP in Business/Enterprise/Edu and Pro read/fetch, developer guide describes personal plugins and read/write; actual owner/Workers calls observed, general availability not inferred | S2, S3 |
| OpenAI | Chat, project | User-created new chat/branch and same-project context | DOCUMENTED conditional on settings; no guarantee of full context transfer | S4 |
| OpenAI | Chat, ordinary chat | Netcup server initiates a new model turn in arbitrary existing chat without user input | BLOCKED: documented supported interface for this exact mode not established | S2, S3, S5, S6 |
| OpenAI | Chat, ordinary chat | Unattended external browser send-only via current dispatcher, including programmatic route creation/input/submit | BLOCKED: technical evidence exists; official authorization for exact mechanism not established. Terms prohibit automated extraction and circumvention; do not infer a blanket ban on all automated input, nor infer permission from silence | S1, S3, S4 |
| OpenAI | Chat, ordinary chat | Programmatic extraction of assistant output or service data outside supported interfaces, or bypassing rate limits/consent/safeguards | NOT ALLOWED | S1 |
| OpenAI | Chat | Required write confirmation | DOCUMENTED: action context/permissions may require user approval; preserve it; no unconditional confirmation-free guarantee | S2, S3 |
| OpenAI | Chat | Scheduled tasks | DOCUMENTED with plan-specific availability, active-task and usage limits; not arbitrary external wake-up | S6 |
| OpenAI | Work / dots | MCP Events, user-authorized subscriptions and callbacks | DOCUMENTED event mechanism; exact ordinary Chat availability not established. Search index describes Work/dots; opened documentation describes subscription flow, not evidence of ordinary Chat support. OUT OF SCOPE for changing current architecture | S5 |
| OpenAI | Work | Supported event-triggered tasks for Gmail/Slack/GitHub | DOCUMENTED for eligible plans; not ordinary Chat external message delivery; OUT OF SCOPE | S6 |
| OpenAI | API | Programmatic conversations and remote MCP | DOCUMENTED separate product; OUT OF SCOPE, no inference API spend or migration | S7 |
| OpenAI | Chat | Model/effort/plan usage | DOCUMENTED variable allowances, reset/fallback; account-specific exact quotas not established, handled by 2.23 | S8, S9 |
| Claude / MiniMax | not active in tested GPT1/GPT2 transport | Other provider modes | NOT ASSESSED; evaluate at actual assigned integration, no new connection or permission implied | scope above |

## Official sources

- S1: https://openai.com/policies/row-terms-of-use/ — effective 2026-01-01; restrictions on extraction and bypass, not specific approval of external send-only browser control.
- S2: https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt — plan eligibility, authorization, tool use and approvals.
- S3: https://developers.openai.com/api/docs/guides/custom-mcp-server and https://developers.openai.com/plugins/concepts/mcp-server — tool-call flow, connected plugins and authentication.
- S4: https://help.openai.com/en/articles/10169521-projects-in-chatgpt — new chats/branch and project context.
- S5: https://developers.openai.com/plugins/build/mcp-events — user-selected subscriptions and webhook callbacks; no evidence of exact ordinary Chat mode.
- S6: https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt — schedule versus event-triggered Work and usage limits.
- S7: https://developers.openai.com/api/reference/resources/conversations/methods/create — API conversation creation; separate from ordinary Chat.
- S8: https://help.openai.com/en/articles/20001354-gpt-6-and-other-models-in-chatgpt — limits depend on model and plan.
- S9: https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits — announced December shared allowance; not assumed already effective.

## Decision / acceptance

Research matrix delivered. Current 2.18 remains BLOCKED for the exact unattended ordinary-chat send-only/wake-up mode; no official supported interface or provider confirmation located for that mechanism. This is a support/authorization evidence gap, not a newly imposed restriction and not proof that all browser input is forbidden. User-directed in-chat MCP operations remain separate from initiating a new chat turn externally. Existing technical receipts (2.12) and backup (2.14) remain valid within their scope. No repeat live send, no new agents, no production, no change of scope or provider. Need documented provider confirmation for exact existing mode or owner's decision on a supported alternative; do not reinterpret an owner instruction as provider confirmation. Per strict queue do not begin later live-dependent items or mark 2.18 PASS while this gap remains. No tests run (documentation research only).
