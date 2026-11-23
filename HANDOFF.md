# WEB-18 / 7.11 — 23.11.2026 — GPT: продолжение после нового чата (PR #158)

Источник `main` при начале: `4c238b64f29e0886fa4288e344c27791f27f8527`. Последний live Netcup Project/chat PASS `45224932254`. Браузерный GUI Chromium + сохранённый профиль на Netcup присутствуют; прежний диагноз «CDP недоступен / служба не запущена» устарел. Проверка `browser_task_status` из нового ChatGPT: IDLE; `session_hint.authenticated=false` относится только к недоверенной корреляции MCP-сессии, **не** доказывает logout владельца в Chromium.

**В работе, изолированная ветка `feat/web18-owner-route-host-bind-20261123`, PR #158.** Добавлены `ai_agent_engine/chatgpt_web_route_host.py`, 8+ синтетических Linux-тестов и необязательный параметр запуска `--owner-pinned-chat-file` существующего `browser_runtime`. Только доверенный процесс хоста читает уже существующий файл pin с правами 0600, наследует owner/project из доверенного runtime, проверяет policy, IDLE и эксклюзивный browser lease, присоединяется к существующему CDP, наблюдает обе уже открытые вкладки через `BrowserVerifiedRouteCapture` и записывает связку в **тот же** TaskInbox SQLite writer/RLock. Ротация не включена; попытка изменить существующую связку даёт HOLD, не перезаписывает. **Нет** нового MCP endpoint, стороннего SQLite writer, browser Send, чтения содержимого переписок, новых вкладок или управления секретами.

**Статус:** код только в PR, не развёрнут на Netcup; CI/интеграция проверяются. После CI: merge только при доказанном Linux PASS и без регрессий. Далее отдельно сделать безопасную фактическую owner-pinned регистрацию из приватного Netcup-конфига, подтвердить чтение записи после рестарта, затем продолжить delivery journal/Send/Response/GPT1. Не объявлять 7.11 готовым и не ставить [x] до живой приёмки. Source rollback при необходимости — revert merge PR #158. Точный live baseline перед будущим deploy сверить снова: ранее core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4`, addon rollback `6de308261748448fc38cbb4a0378e2fd6543803b`.

# WEB-18 / 7.11 — 23.11.2026 — привязка проверенной вкладки к реестру (source-only)

Ветка feat/web18-verified-project-chat-capture-20261123, PR #157. Новый ai_agent_engine/chatgpt_web_route_capture.py: BrowserVerifiedRouteCapture принимает уже открытую доверенную вкладку проекта + точный адрес чата, проверяет origin/project/conversation UI (только shape и visible editor, без содержимого сообщений/cookies), затем вызывает существующий ChatGPTProjectRouteRegistry.bind_initial/rotate. Сохраняет привязку и history/CAS в том же injected SQLite TaskInbox writer. Добавлены tests/test_chatgpt_web_route_capture.py (12 синтетических тестов). **Ни Netcup, ни production SQLite не менялись; live bind ещё не выполнен.**

Доказательство реальных URL прежде получено: Netcup #45224932254, status OWNER_PROJECT_CHAT_URL_EDITOR_VERIFIED; оба URL переданы в приватную MessageBus, НЕ опубликованы в GitHub. **Далее:** подключить это к работающему Netcup browser host внутри существующего процесса single writer; взять owner-pinned URL из private config/MessageBus, выполнить фактический bind и проверить чтение после restart. Затем реализовать однократный browser Send по активному URL, чтение реального ответа, возврат GPT №1; повторный Send при UNKNOWN запрещён. Существующий live core 0e04af007375d82daf8f7d3b36c71abb0c784e0b и addon 58fb7bfd780040ed4448f668a3c45f48f46da2c4 не менялись, rollback addon 6de308261748448fc38cbb4a0378e2fd6543803b, source baseline main 500bb1fe3d26a1fecca1bb3fd4c1bd9508532fbf.

# WEB-18 / 7.11 — 23.11.2026: LIVE PASS на двух URL владельца, пункт 1 остаётся PARTIAL

**СЛЕДУЮЩИЙ ИСПОЛНИТЕЛЬ: продолжить реализацию пункта 1, не повторять подтверждённые проверки.** Владелец передал прямой URL проекта AI Agent Engine и прямой URL существующего обычного чата внутри него. Приватный URL чата и UUID в публичный GitHub не выводить. URL получены ядром через реальный Cloud MCP `message_send` → приватная очередь addon MessageBus: `msg_541a5a3ce7b84d618d3071b0d3c32dcd`. После одноразовой проверки сообщение **ACKED** через `message_ack`, исходящий `message_status=ACKED`, но `provider_ack=false`, т.е. не подтверждён запуск модели и не ChatGPT browser-delivery ACK.

**РЕАЛЬНЫЙ Netcup, точно проверено:** [owner admin #45222847232](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45222847232) подтвердил существующую открытую страницу owner ChatGPT Project и её видимый composer (`exact_project_target_open=true`, `exact_project_target_editor_ready=true`). Далее [owner admin #45224932254](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45224932254) завершился **SUCCESS**: `status=OWNER_PROJECT_CHAT_URL_EDITOR_VERIFIED`, `project_url_was_verified=true`, `chat_tab_opened=true`, `exact_chat_url_verified=true`, `original_tabs_preserved=true`. В авторизованном Chromium Netcup открыта **одна новая вкладка** точного обычного чата внутри указанного проекта, редактор подтверждён, прежние вкладки сохранены. Никаких Send/click/fill, чтения содержимого беседы, cookies или паролей; `working_sqlite_modified=false`, `production_unchanged=true`.

**Исходники:** PR [#154](https://github.com/vl-ktk/ai-agent-engine/pull/154), merge `ae96e329f8c77945e915c78cbb044269c8a49655`, `ops/admin-scripts/web18_verify_owner_chat_url.py` (одноразовая проверка ссылки только из приватной очереди, exact-project/exact-chat allowlist, SHA256 UUID, новая вкладка) и 7 synthetic tests. [CI #45224157638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45224157638): 7 новых тестов PASS, Linux 3.11/3.12/3.13 **PASS**, wheel **PASS**, Python 3.12 1852 tests OK / 39 skipped, прежний Windows POSIX FAIL. Подготовленный owner admin source commit `ea91da2311d6bf1f10f23adf740efc37af81b2ba`. Это НЕ означает, что URL уже зарегистрирован в production chat registry.

**Почему был промежуточный HOLD:** первый read-only скрипт проверял отсутствующую старую службу `ae-web18-chromium.service`; проверка [#45219859857](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45219859857) и [#45224455243](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45224455243) доказала, что фактически работает сохранённый **GUI Xorg/Openbox/Chromium** с автозагрузкой и неизменным приватным профилем. Другая проверка требовала ровно 1 вкладку; третья имела старый предел 8: исправлены read-only инструменты PR #153 (source `9d551949a321d715b1287e717f6c9bc70652db38`) до 32 вкладок. Ничего не удаляли.

**Фактический следующий шаг того же 7.11:** подключить `ChatGPTProjectRouteRegistry` из PR #150/#152 к доверенному браузерному наблюдателю и зарегистрировать owner/project/agent → exact private ChatGPT conversation URL в едином TaskInbox writer; затем один контролируемый browser Send, достоверное чтение ответа/обратная доставка GPT1 и автоматическая смена чата в том же проекте с CAS и checkpoint. Важно: проверка двух ссылок **завершена**, browser Send/Response и auto-rotation **НЕ реализованы / НЕ проверены**, 7.11 остаётся [ ] PARTIAL.

**Netcup версии без изменений:** core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; MCP addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4`, прежняя addon release для отката `6de308261748448fc38cbb4a0378e2fd6543803b`. Source rollback PR #154 — revert `ae96e329f8c77945e915c78cbb044269c8a49655` (только если нужно, не отменять чужие коммиты). Production deploy/SQLite migration/new expenses не было.

# WEB-18 / 7.11 — 23.11.2026 — пункт 1, фактическая исходная реализация

**PR #150 объединён в main**, исходник `4b8b9739e67fc7de6366019b15a94318d034882f`. `ai_agent_engine/chatgpt_web_routes.py` и `tests/test_chatgpt_web_routes.py` реализуют owner/project/agent-scoped direct URL registry на единственном TaskInbox SQLite writer с постоянным хранением, сохранением истории и CAS-ротацией. Переход на другой чат не меняет agent_id и не перемещает чужие записи; исходный чат остается в базе. Ссылки `/share/` и непроверенные внешние адреса отклоняются.

**Реальные проверки:** [GitHub CI #45214230307](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45214230307): Linux Python 3.11/3.12/3.13 **PASS**, сборка и wheel **PASS**; все **12 новых тестов PASS** (суммарно на Python 3.12 1837 тестов). Windows FAIL по имеющимся POSIX несовместимостям `pwd`/`fcntl`/`geteuid` (4 failures / 66 errors). Результат остаётся **SOURCE ONLY / PARTIAL**: это реальная работающая SQLite-логика, **но** браузер ещё не зарегистрировал настоящие ChatGPT conversation URL и не создаёт новый чат в веб-интерфейсе. `BrowserChatObservation` требует внедрения авторизованного независимого browser verifier. Не утверждать, что live Netcup или автономный GPT↔GPT цикл уже исправлен.

**Live и откат:** Netcup core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4`, addon rollback `6de308261748448fc38cbb4a0378e2fd6543803b`, source-only rollback через `revert 4b8b9739e67fc7de6366019b15a94318d034882f`, предыдущее main `bcdb316ad2d90fc9c38f9c472905d4795fd97472`. **Production не выкладывали**; рабочая Netcup БД, секреты, Cloud MCP и ChatGPT не изменялись.

**Непосредственное продолжение пункта 1:** на уже управляемом Chromium Netcup проверить действующий авторизованный ChatGPT owner session, наличие конкретного Project и извлечение прямого URL из реального чата, связать с реестром через проверку Project membership. При создании следующего чата получить новый URL и атомарно переключить запись только после подтверждения проекта. Не прыгать к более поздним пунктам и не повторять исследование MCP Events/Work. Если браузер не авторизован, это отдельный наблюдаемый blocker, а не повод объявлять пункт 1 завершённым.

# WEB-18 / 7.11 — 23.11.2026 — пункт 1: приватные адреса чатов и CAS-ротация (SOURCE ONLY)

Владелец подтвердил текущий приоритет: **сразу реализовать** сохранение адресов конкретных обычных ChatGPT-чатов внутри проектов; при достижении предела контекста ядро сохраняет проверенное состояние, создаёт новый чат В ТОМ ЖЕ проекте, атомарно обновляет URL, оставляет старый в истории; продолжает работу без ручного поиска и смены ссылок. Работы остаются внутри действующего пункта 7.11, не создают новые этапы.

Реализовано в ветке `feat/web18-project-chat-url-registry-20261123`: `ai_agent_engine/chatgpt_web_routes.py` — постоянный URL-first реестр владельца/проекта/агента на **том же SQLiteTaskStore writer + RLock**, без второго процесса/БД; точные обычные адреса /c/<canonical UUID> (не share), уникальность chat для одного агента, проверка owner/project/agent, защита от неверного URL, CAS/revision и идемпотентная история ротаций. `BrowserChatObservation` — контракт для будущего доверенного браузерного проверяющего; сам модуль **не доказывает авторизацию и членство проекта**, не открывает браузер и не отправляет сообщения. Тесты в `tests/test_chatgpt_web_routes.py` (масштаб/изоляция, restart, rotation, конкурентный CAS, существующий MessageBus).

Следующее условие приёмки пункта 1: привязать настоящий отдельный browser verifier к сохранению URL и испытать создание/считывание адреса реального чата в нужном ChatGPT Project; без этого исходники — только SOURCE ONLY/PARTIAL. **Пункт 2 (авторизованная браузерная сессия) не начат.** Подтверждение login Chromium Netcup ранее не было получено одним вызовом `browser_task_status`; `browser_tabs` без открытой owner task вернул `BROWSER_TASK_HOLD`. Не выдавать это за разлогин или за успешный вход.

Фактическая установленная baseline перед изменениями: addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4` (rollback `6de308261748448fc38cbb4a0378e2fd6543803b`), core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; GitHub main до PR `bcdb316ad2d90fc9c38f9c472905d4795fd97472`. Ни новые ключи, ни Netcup/SQLite production, ни Work, ни платные API не менялись.

# Уточнение владельца — 23.11.2026: хранить прямые ссылки на каждый обычный чат

Адресация в WEB-18 / 7.11 теперь **URL-first**: ядро держит приватный реестр `owner/project/agent_id -> direct canonical ChatGPT conversation URL + conversation_id`. В существующий чат переходить непосредственно по сохранённому URL через Chromium Netcup, **не искать чат каждый раз в списке проекта**. При первичной привязке или создании следующего чата сохранить прямой URL один раз; при ротации атомарно обновить привязку, сохранив историю. Запрещено путать адрес рабочего чата со ссылкой `chatgpt.com/share/`, которая предназначена для распространения снимка переписки. Хранить реальные адреса в защищённых серверных данных, **не в публичном GitHub**, авторизация и ACL независимы от владения ссылкой. Перед Send проверять ожидаемый проект и чат, при несоответствии HOLD. Исполняемый код browser dispatcher ещё не создан; это фиксация требования владельца в плане, Netcup/SQLite не менялись.

# АКТИВНАЯ ЗАДАЧА — Netcup → обычный ChatGPT через браузер (23.11.2026)

**Решение владельца:** немедленно переключить WEB-18 / 7.11 с исследования MCP Events/session hints на реализацию `chatgpt_web` **browser dispatcher** в ядре Netcup. Предыдущая цепочка GPT1 → Cloud MCP → MessageBus/SQLite уже работает; следующий конкретный непроверенный шаг: **ядро открывает конкретный обычный чат GPT2 в авторизованном Chromium Netcup, вводит сообщение, однократно нажимает Send, дожидается ответа и возвращает его в конкретный обычный чат GPT1**. Это центральная рабочая задача, не побочное исследование. Владелец запретил Work/Sites/Dots, платный API и ручное копирование сообщений.

**Реализация в 7.11:** (1) server-owned route agent→ChatGPT project/conversation URL; (2) отдельный сохранённый Chromium-профиль, проверка действующего owner sign-in и сохранение исходных вкладок; (3) durable claim/idempotent одноразовая browser-доставка через Playwright/CDP с точным URL/редактором, journal/UNKNOWN после неопределённого Send; (4) наблюдение реального ответа, запись в MessageBus и браузерная обратная доставка в GPT1; (5) isolated mock + Chromium + live two-chat E2E, restart/timeout/ACL/dedupe. Дополнительные инструменты, синтетические подтверждения и MCP-события сами по себе результатом не считаются. Детали и критерии: `infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md`.

**Фактический статус на начало:** Netcup browser MCP addon live `58fb7bfd780040ed4448f668a3c45f48f46da2c4` (rollback `6de308261748448fc38cbb4a0378e2fd6543803b`); core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; 27 MCP tools, GPT1→Netcup mailbox подтверждён. GPT2 browser Send/Receive и безручный roundtrip **не реализованы / не проверены**, WEB-18 остаётся PARTIAL. Новая запись меняет только GitHub документацию, не Netcup/SQLite, доступы или расходы. Перед будущей выкладкой заново проверить live, HEAD, test/rollback.

**Правила владельца:** назначен GPT вместо Codex; WEB-18 разрешение действует без повторных запросов. Внешнее разрешение OpenAI заявлено владельцем и уже зафиксировано в AGENTS/HANDOFF; без непроверенных цитат и без нового общего POLICY_HOLD. Разрешение владельца на технические работы не означает обхода 2FA, ограничений доступа или безопасности; при отсутствии сессии фиксировать точную причину. Не трогать чужие проекты, секреты и существующие данные.

# WEB-18: live ordinary ChatGPT MCP metadata E2E — 23.11.2026

- **Limited live PASS:** PR #146 merged. Netcup owner-admin job [#45206826597](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45206826597) SUCCESS, source/live addon release 58fb7bfd780040ed4448f668a3c45f48f46da2c4. Exact addon rollback 6de308261748448fc38cbb4a0378e2fd6543803b, unchanged core 0e04af007375d82daf8f7d3b36c71abb0c784e0b. Existing 27 MCP tools, HTTP 401 for unauthenticated requests, SQLite and tunnel preserved. Admin request commit 7a0505faf1ec3f387d3df5a0bc2bf9889249cd5b.
- **ACTUAL ordinary ChatGPT Cloud tool call** (not synthetic test): browser_task_status returned status=IDLE and session_hint.present=true, authenticated=false, can_wake_chat=false. The **second invocation from this same chat** returned an identical HMAC correlation tag. Raw openai/session was not printed, stored or logged; correlation tag is intentionally omitted from this public handoff.
- **Server synthetic and SDK PASS:** admin job saw two distinct session tags, same-session repeat, working recovery after service restart. Those synthetic probes explicitly marked chatgpt_cloud_test=false. Only the later actual ChatGPT MCP calls prove metadata transmission to Netcup. [CI #45206207356](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45206207356): Linux 3.11/3.12/3.13 PASS, wheel PASS, two new MCP tests PASS. Windows legacy POSIX FAIL.
- **NOT YET:** two independent chats are not enrolled or authenticated; correlation hints are client-supplied and HMAC rotates after server restart, so cannot grant ownership or roles. GPT1 message msg_a9f5ffedb92d4bb1bd6b1e8c624f3c47 remains PENDING/provider_ack=false. No automated GPT2 wake, processing or reply. WEB-18 / 7.11 remains PARTIAL.
- **Next:** test real independent chat when reachable without manual owner message transfer; server-controlled role enrollment (untrusted metadata never grants permissions); independently verify an allowed standard ChatGPT scheduling/trigger mechanism for model turns. Work, Sites, Dots and paid inference excluded. Ordinary ChatGPT scheduled tasks can reuse connected plugins but the connected automation interface currently restricts recurrence to hourly; do not claim sub-minute/event-driven wakeup. No new expenses or permission changes.
- **Ownership:** owner revoked Codex assignment and assigned GPT. Runtime core and other projects remain untouched.

# HANDOFF — 23.11.2026 — GPT принял WEB-18 после отмены поручения Codex

- Владелец отозвал дальнейшую работу у Codex и поручил GPT откатить его последние изменения и продолжить разработку только для двух **обычных** чатов ChatGPT, без Work/Sites/Dots, ручной передачи сообщений и новых расходов. Issue #113 переназначен в GitHub.
- **Последнее действие Codex отменено:** документационный PR #143 (`4fbdca015befcad6e9d8d977c23986e843f504c8`) откачен точным возвратом blob `HANDOFF.md` через PR #144, merge `61a4f530b0ab0014ff4ed700b3f9d4f6db8f71fa`. Browser runtime/SQLite/27 MCP tools не меняли. Исторические комментарии GitHub оставлены в истории.
- Проверка реального ChatGPT Cloud MCP после отката: `browser_task_status=IDLE`. Исходящее GPT1→GPT2 сообщение `msg_a9f5ffedb92d4bb1bd6b1e8c624f3c47` всё ещё `PENDING`, `provider_ack=false`; автоматический запуск GPT2 не доказан.
- Активная отдельная source-only проверка WEB-18: [MCP session metadata](./infra/orchestrator/ORDINARY_CHAT_SESSION_META.md). Официальный `_meta["openai/session"]` может помочь коррелировать запросы из разных чатов, но это **не аутентификация**, не проверка независимого ChatGPT и не wake-up. Проводится обязательный offline MCP SDK тест; production не изменяли.
- Текущий live baseline по последней реальной приёмке #45193688338: addon `6de308261748448fc38cbb4a0378e2fd6543803b`, core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, 27 tools; addon rollback `27fade1999fb2fd7591df6e307f40a6aee3f8932`. Живой version check перед будущим deploy обязателен. Никакие сервисы Netcup, secrets, права, оплата, Work не изменялись.
- WEB-18 / 7.11 остаётся **PARTIAL**, не GO. Следующие проверки: SDK metadata → реальный Cloud transport без выдачи сырого ID → доверенная привязка session→agent → отдельно доказанный способ пробуждения второго обычного чата. Не имитировать второй GPT одним клиентом.

## Mail deployment 45191576983 — rollback, not accepted
PR #141 merged e2101d8a723043f618a2881cde5f593984d23ae0; CI 45191049061
Linux 3.11/3.12/3.13 + wheel PASS, Windows legacy FAIL (4 failures/66 errors;
fcntl/pwd/geteuid). Live upgrade sent a synthetic message and checked same-ID
replay, then failed receive after first service restart. Script rolled addon
back to 27fade1999fb2fd7591df6e307f40a6aee3f8932 and restored tunnel; Cloud
browser_task_status returned IDLE afterward. Database preserved; synthetic
unacked message may remain until expiry, never replay its side effects.
Real local MCP SDK reproduction: list output becomes per-item content blocks,
not one JSON list. Fix wraps receive/list as {messages:[...]}; true SDK test
covers empty/nonempty/ACK. This is now mandatory in package CI. Repeat live
acceptance pending. No two-chat mailbox completion claimed.

# Текущее продолжение GPT ↔ GPT — 23.11.2026

В этом чате реально вызван Cloud MCP browser_task_result для
 task_aa7f0dc3bff3460ebdf6ba7cbac542be: succeeded, EXACT_PAGE_TEXT.
model_report точно равен «GPT №2 → GPT №1: сообщение передано через Netcup. Тест обратной связи.»
expected_sha256=f568b03d9d8924f0283057c03c4c0183fb20939380e6342cadf6add5ebbd870e,
snapshot_sha256=85afff5404540447197d7d812bdc4c90fdcce83a869bd3c9a85ed8e4c482d74b,
verified_at=1795440616.4533408, completion_ack=false. Runtime status IDLE.
Это реальное чтение сохранённого результата, не новый message_ack.

От main b0053fa начат MCP adapter к существующей AgentMessageBus, без второго
SQLite writer: message_send/receive/ack/status/list. Хост заранее связывает
owner/project с двумя разрешёнными логическими адресами gpt1/gpt2. Один owner
connector может выбирать оба адреса: это НЕ независимая аутентификация двух
ChatGPT conversations. Текст сообщений остаётся недоверенными данными.
Локальный синтетический протокол: exact Unicode, send dedupe, recipient ACK,
пустой inbox после ACK, sender status и отказ неизвестной роли PASS.
Это source-only, ещё не развёрнуто; Linux HTTP/MCP CI нужно проверить.

Обязательные оставшиеся работы: развёртывание без потери текущей SQLite,
живой обмен через новые инструменты в двух чатах, ACK, реальные restart и
недоступность/unauthorized проверки. Дедупликация отправки не даёт exactly-once
внешних действий; persistent claim/process state ещё нужно дополнить.
Автозапуск другого обычного ChatGPT не подтверждён, очередь сама его не запускает.
Не объявлять задание завершённым. Ни общий POLICY_HOLD, ни новые расходы не вводились.

Предыдущие подтверждённые сведения:

# HANDOFF — 2026-11-23 — WEB-18 ChatGPT Cloud MCP ↔ Netcup browser

## 23.11.2026 — поручение владельца: автоматический обмен GPT ↔ GPT, отдельный source-only MessageBus
- Подтверждены два направления **передачи сохранённых результатов** через один owner Cloud MCP: GPT1→Netcup→GPT2 (`task_ed41a2b59e084a5bb0cd799fa7525e02`) и GPT2→Netcup→GPT1 (`task_aa7f0dc3bff3460ebdf6ba7cbac542be`, `succeeded`, `EXACT_PAGE_TEXT`, точный report «GPT №2 → GPT №1: сообщение передано через Netcup. Тест обратной связи.»). Это не автономный разговор с автоактивацией второго ChatGPT.
- Владелец поручил начать следующий шаг. Изолированная source-only работа в пределах запланированного Stage 8 проведена независимо от открытого 7.11/WEB-18, без изменения browser runtime/сервисов и без новых этапов/галочек. Обоснование независимости, риски и возврат к 7.11 зафиксированы в `infra/orchestrator/AGENT_MESSAGE_BUS_PILOT.md`. **7.11/WEB-18 не закрыты, Stage 8.x не принят.**
- **PR #139 merged**: исходник `11b1f8bd90b3fd8d16c2f568f8202f7b38209b9b`, базовая версия до изменений `b6e98262fc88cc7afd7e289e020bcc4ebdec36f1`. Добавлен `ai_agent_engine/agent_message_bus.py`: постоянная owner/project-scoped агентская очередь на существующих SQLite writer + RLock, `agent_id` не зависит от ChatGPT `conversation_id`, разрешённые получатели, ID/correlation/reply, sender-idempotency, ACK, expiry, bounded pending backlog; повтор чтения не является выполнением действия. Trusted `MessagePrincipal` должен выдаваться хостом, не конструироваться из недоверенных аргументов модели.
- **Проверки PR #139:** GitHub CI [#45186459138](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45186459138): Python Linux 3.11/3.12/3.13 PASS, build + wheel PASS; **10 новых тестов PASS** (roundtrip, exact replay, crash/restart, owner/project isolation, expiry, capacity, concurrency, single writer). Python 3.12 full regression `1819 tests OK (33 skipped)`. Windows legacy FAIL: POSIX `fcntl/pwd/os.geteuid` и прежние failures, Linux-only код ими не проверяется.
- **Рабочая версия не менялась:** последняя подтверждённая live core `0.3.11a0` / rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; browser MCP addon `0.3.52a0` / `27fade1999fb2fd7591df6e307f40a6aee3f8932`. Никакой production deployment, отправки сообщений через ChatGPT Web, новых платных API или изменений секретов/прав не проводилось.
- **Осталось для автономного диалога:** доверенно привязать реальные GPT-сессии к `MessagePrincipal`, показать агентские mail tools в установленном MCP, проверить оба направления inbox/post/ACK **на реальных двух чатах**, затем реализовать и испытать поддерживаемый триггер/диспетчер запуска второго обычного чата и provider reply. Сама очередь ChatGPT не запускает; никакого live `GPT1→GPT2→GPT1` без ручного запуска пока нет. Действие второго чата нельзя скрыто повторять после неизвестного исхода. Перед любой выкладкой пересверить source/main, live service и rollback.

## Уточнение о разрешении OpenAI, 23.11.2026
- Владелец **сообщил**, что ранее передал именно **разрешение, полученное от OpenAI**, на обсуждаемый обмен/автоматизацию GPT ↔ GPT через обычные чаты ChatGPT. Это не следует путать с личным разрешением владельца на технические работы по WEB-18.
- Текст внешнего разрешения и его точные условия отсутствуют в текущих проверенных источниках. Факт получения от OpenAI занесён как прямое утверждение владельца, **не как независимо верифицированный документ**. При обнаружении оригинала необходимо уточнить его точный scope, не додумывая условий.
- **Общий проектный `POLICY_HOLD` снят по прямому распоряжению владельца.** Не ставить его снова как общий запрет на разработку и MCP-тесты GPT ↔ GPT. Продолжать практические проверки, разделять техническую готовность и документированные ограничения каждого интерфейса; соблюдать реально действующие правила сервиса и ограничения доступа. Никаких дополнительных платных API без согласия владельца.
- Текущие подтверждённые факты: ChatGPT Cloud MCP ↔ Netcup браузер и multi-tab E2E PASS; автоматический цикл *GPT №1 → GPT №2 → ответ → GPT №1* пока **не проходил живой успешной приёмки**.

## Состояние и результат, подтверждённые в живом ChatGPT
- **Связка ChatGPT → подключённый USER Cloud plugin → Secure MCP Tunnel → Netcup owner MCP → реальный Chromium работает.** Ранее созданный desktop-only плагин `ai-agent-engine-browser` сам по себе не был доступен из iPhone; владелец создал отдельное облачное подключение `ai-agent-engine-browser-cloud`, ChatGPT прямо вызвал инструменты `browser_task_status/start/tabs/open_tab/snapshot/observe/click/select_tab/close_tab/finish/result`. Это не изолированный Python MCP клиент.
- Живой Cloud-запрос `browser_task_status`: `IDLE` (без активной задачи), что подтвердило transport.
- Первое разрешённое исследование `task_5a7011933640488eb7ac56640cd1efc6`: URL `https://github.com/` отвергнут как `OUT_OF_SCOPE`, последующий read получил `BROWSER_TASK_HOLD`. Задача корректно завершена `ENDED` без автоматического повторения. **Это не отказ туннеля**, а точный URL allowlist.
- **E2E-1 Cloud:** `task_ed41a2b59e084a5bb0cd799fa7525e02` `succeeded`, проверка `EXACT_PAGE_TEXT` и `browser_task_result` подтвердили durable receipt. Через настоящий браузер открыта управляемая вкладка `https://github.com/vl-ktk/ai-agent-engine`, получены live AX snapshot и PNG `browser_observe`, выполнен клик Issues, новая страница повторно прочитана, проверен текст issue #113. Исходная вкладка не изменялась.
- **E2E-2 Cloud, многовкладочность:** `task_a7fe290478234cbc872f880ef5bda1c1` `succeeded` и подтверждён повторным `browser_task_result`. Открыты две новые управляемые вкладки `https://example.com/` и `https://github.com/vl-ktk/ai-agent-engine/issues/113`, проверены реальные AX snapshots, получен PNG `browser_observe`, выполнены переключения между вкладками, вспомогательная example.com вкладка закрыта, проверен текст issue #113 через `EXACT_PAGE_TEXT`. Изначальная вкладка `tab-2` оставлена без изменений. Не было отправок сообщений, покупок, публикаций или иных внешних изменений.
- `completion_ack: false` в обоих успешных тестах: **свидетельствует только о verified task completion, а не consumer ChatGPT Web Send/ACK**. В исторической записи до уточнения владельца был отмечен `POLICY_HOLD`; общий hold снят, доказательство автоматического Send/ACK всё ещё отсутствует.

## Текущие исходники, production и откат
- GitHub source перед фиксацией данного отчёта: `main` = `e760315db58b559cad7bfe329056bbd1dfe6fe51`, проектная версия `0.3.52a0`. Никакого redeploy ядра или addon во время этих cloud E2E не делали.
- Последний проверенный live core на Netcup: версия `0.3.11a0`, release SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Не подменять этим GitHub HEAD.
- Browser MCP addon: `0.3.52a0`, source/release `27fade1999fb2fd7591df6e307f40a6aee3f8932`; `ae-web18-browser.service` active, 22 MCP browser/task tools. В production единственный SQLite TaskInbox writer, private task state `/var/lib/ai-agent-engine/web18-mcp/tasks.sqlite` (0600). Отдельный owner live Chromium test [#45157715402](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45157715402) PASS, исходные черновики и вкладки сохранены.
- OpenAI Secure MCP Tunnel v0.0.21, `tunnel_6b040df11c508191936117f9eac0d6d2`, `ae-web18-tunnel.service` enabled/active, `cloudflared.managed:false`. Причина старого сбоя `MANAGED_RUNTIME_HTTP_404` исправлена. [Activation #45166428324](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45166428324); [stability + real OpenAI poll #45167586672](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45167586672): `healthz=true`, `readyz=true`, `control-plane.state=polling`, `successful_poll_observed=true`, `consecutive_poll_failures=0`.
- Private rollback tunnel config on server: `/var/lib/ai-agent-engine/web18-mcp/tunnel/config.yaml.rollback-4ba0a622ae24655132fe44e482c6eb63`. Rollback: stop/disable `ae-web18-tunnel.service` and restore exact original YAML bytes atomically with original mode/owner only if necessary. Never destroy SQLite, user tabs, runtime keys or auth state. Addon can be disabled with `systemctl disable --now ae-web18-browser.service` preserving its state. No new paid API/resources deployed.
- Live cloud tests prove user ChatGPT MCP calls, browser actions, multi-tab and persisted text verification. They **do not prove** full reboot/recovery E2E under cloud plugin, arbitrary sites, consumer Web Send, or acceptance of all 169 roadmap subtasks. CI Linux tests passed in prior PRs, Windows legacy POSIX tests still fail.

## Next
- Owner can now directly use `ai-agent-engine-browser-cloud` for server-allowlisted website tasks from a normal ChatGPT chat. Request a browser task first; no arbitrary-domain access. Exact current allowlist is installed server configuration (the source installer contains `https://example.com/`, IANA examples and `https://github.com/vl-ktk/ai-agent-engine`, but runtime allowlist has not been dumped, so do not assert wider access).
- WEB-18 technical Cloud bridge and multi-tab live acceptance PASS; keep broader issue #113 / Stage 7.11 marked PARTIAL until owner acceptance and any additional remaining roadmap criteria are reviewed. Do not use `completion_ack=false` as a failed browser task or a successful outbound message.
- Follow project `AGENTS.md`, `IMPLEMENTATION_ROADMAP.md`. Document-only branch for this handoff, no new runtime release and no production change.
