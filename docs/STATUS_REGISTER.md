# AI Agent Engine — реестр фактических статусов

**24.11.2026 — действующая точка возобновления: WEB-18 / 7.11, SEND-ONLY + MCP callback, PARTIAL.** Существующие core, addon/tunnel, MessageBus/SQLite и два точных маршрута подтверждены предыдущими проверками. Rollout [#45390685414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45390685414) SUCCESS; core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34`. Старый worker имеет browser-read и фиксированное GPT1→GPT2, новый send-only не реализован. GPT1 capped, попытка ротации uncertain, существующий черновик не изменён; реальный E2E не подтверждён. **Следующее:** send-only порт → MCP callback → двусторонняя служба → ротация и проверки. Подробности: [новый контракт](../infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md), [HANDOFF](../HANDOFF.md). Старая схема Send/Read/Return и прежние номера версий ниже — исторические, не актуальные инструкции. Галочки не менялись; проверка допустимости автономного ввода остаётся открытой.

**WEB-18 / 7.11, 23.11.2026 — LIVE OWNER PROJECT+CHAT URL VERIFICATION PASS, DISPATCHER NOT READY:** [Netcup #45222847232](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45222847232) existing owner Project tab exact match/editor PASS. [Netcup #45224932254](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45224932254) actual owner chat exact link opened in ONE new Chromium tab; `OWNER_PROJECT_CHAT_URL_EDITOR_VERIFIED`, verified editor, prior tabs preserved, NO Send/content/credentials/database writes. Project+chat links delivered privately via GPT Cloud MCP, message ACKED (provider_ack=false). Source PR #154 `ae96e329f8c77945e915c78cbb044269c8a49655`, Linux 3.11–3.13 / wheel PASS, 7 new tests PASS, legacy Windows POSIX FAIL. **Next**: bind real browser observation to existing persistent `ChatGPTProjectRouteRegistry` (single TaskInbox writer), then real ChatGPT browser Send/Response/return and rotation. 7.11 **PARTIAL**; core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4` unchanged, addon rollback `6de308261748448fc38cbb4a0378e2fd6543803b`.

**WEB-18 / 7.11, 23.11.2026 — URL FIRST REGISTRY SOURCE MERGED, LIVE NOT YET:** [PR #150](https://github.com/vl-ktk/ai-agent-engine/pull/150) main `4b8b9739e67fc7de6366019b15a94318d034882f`. 12 tests PASS, Linux 3.11/3.12/3.13 and wheel PASS [CI #45214230307](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45214230307), Windows previous POSIX FAIL. Single-writer persistent ChatGPT routes, project-scope and history implemented; **not yet connected to live Chromium**. Live core/addon unchanged and 7.11 OPEN/PARTIAL.

**WEB-18 23.11.2026 — 7.11 FIRST POINT / URL-FIRST REGISTER, SOURCE ONLY:** PR #150 из ветки `feat/web18-project-chat-url-registry-20261123`: новый `ChatGPTProjectRouteRegistry` на существующем единственном TaskInbox SQLite writer, привязка приватных direct URL к owner/project/agent, CAS ротация и неизменяемая история, тесты синтетических ChatGPT-проектов/чистов и MessageBus. **Фактическая авторизация Netcup Chromium и browser-capture реальной ссылки ещё НЕ проверены, автоматический чат→чат НЕ работает**. Live addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4` без изменений; rollback `6de308261748448fc38cbb4a0378e2fd6543803b`. Пункт 7.11 открыт.


**WEB-18 / 7.11 — 23.11.2026 — ACTIVE NEXT: Netcup Chromium browser dispatcher to ordinary ChatGPT:** владелец прямо назначил приоритет непосредственной разработки browser Send/Receive для GPT1→MCP→MessageBus→Chromium→обычный ChatGPT GPT2→ответ→browser→обычный GPT1. Единственная текущая задача внутри существующего 7.11, без Work/Sites/Dots или нового платного API. Требования и проверки в [CHATGPT_WEB_FIRST_GATE.md](../infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md). Статус: **NOT IMPLEMENTED / E2E NOT TESTED**, не отмечать 7.11 выполненным. Последний подтверждённый live browser MCP addon `58fb7bfd780040ed4448f668a3c45f48f46da2c4`, rollback `6de308261748448fc38cbb4a0378e2fd6543803b`, core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Запись документационная, без live-переключения.

**WEB-18, 22.11.2026 — local multimodal model protocol, SOURCE ONLY:**
изолированный реальный Chromium E2E на предыдущем source `529d087`
[GitHub CI #45064129507](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45064129507)
**PASS**, Ubuntu 3.11/3.12/3.13 + wheel PASS, Windows FAIL.
`browser_local_vision.py` добавляет 127.0.0.1-only OpenAI-compatible
image input → strict JSON decision, pre-model `EXTERNAL_REQUEST` grant,
без внешних API/cookies/send/retry. Обновлённый Chromium test проверит
транспорт на fake model; **до нового CI его успех не заявлен**.
Source version 0.3.46a0, локальный полный regression 1745 OK
(5 skipped) / 71.629s на повторном прогоне; первый прогон имел один
неустойчивый прежний WEB-11 FIFO test FAIL. Live 0.3.11a0, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`;
WEB-18 `[ ] PARTIAL`/ChatGPT Web `POLICY_HOLD`.


**WEB-18, 22.11.2026 — image-capable tool bridge / disposable browser smoke:**
source-only visual cycle умеет передавать PNG bytes доверенному
планировщику и исполнять ровно одно scoped действие с SQLite grants;
снимок на click пересверяется по SHA-256, любое изменение → HOLD.
Опциональный реальный Chromium E2E добавлен в GitHub CI на изолированном
синтетическом сайте, **результат CI пока не подтверждён**. Локально
1737 tests OK (5 skipped), wheel 0.3.45a0 PASS. Это не
автоматический GPT-провайдер, не Netcup acceptance и не ChatGPT Send;
`WEB-18 [ ] PARTIAL`, live `0.3.11a0`, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.


**WEB-18, 22.11.2026 — реальная причина HOLD = NO_COMPOSER:**
[Netcup #45056348977](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45056348977)
SUCCESS (1694 runner tests, 1 skip), `dom_hold_code=NO_COMPOSER`, а
AX/CDP оба обобщённых DOM_DRIFT, 0 leaf/count. Изначальные вкладки,
редакторы/хеши, URL сохранены, Send=false, production `0.3.11a0`.
Это **не** подтверждение динамических DOM изменений. Исправление source-only:
две проверенные формы редактора `#prompt-textarea` или
`[contenteditable="true"][role="textbox"]`, объединение элементов
по identity и ровно один видимый editable. При двух редакторах fail-closed.
Synthetic Node JS позитивные/негативные тесты на все варианты прошли,
полный локальный regression **1697 tests OK (4 skipped)**, wheel PASS;
живой повтор после patch пока не выполнен.

**WEB-18, 22.11.2026 — AX+native CDP server gate и причина обобщённого HOLD:**
[Owner-admin #45055692648](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45055692648)
SUCCESS (1693 runner tests PASS, 1 skipped, wheel и server), исходник
`de68407`, pinned request `213a804`. Оригинальные 2 вкладки,
редакторы по SHA/длине/DOM-форме, URL сохранены, `Send=false`,
production `0.3.11a0`. Результат **AX_DOM_DRIFT + CDP_DOM_DRIFT**,
обе структуры пока HOLD; provider ACK/role proof нет. Эти названия
**не являются доказанным изменением DOM**: исходный leaf collector
сворачивает любой `TemporalCaptureHold` в одноимённые обобщённые HOLD.
Новый независимый одноразовый diagnostic `dom_hold_code` +
`dom_leaf_count` с закрытыми причинами в том же read-only child и
строгим parent; 31 unit AX+CDP PASS, полный локальный regression
**1694 OK (4 skipped)**, wheel PASS. Нужен отдельный staged live запуск.

**WEB-18, 22.11.2026 — verified Netcup AX gate, CDP follow-up source-only:**
[owner-admin #45055034931](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45055034931)
SUCCESS на закреплённом исходнике `1586e3d` (request `d66d20a`):
1690 runner tests PASS (1 skipped), wheel, owner gate; больше нет
`unsafe child metadata`. Результат **WEAK_AX_HOLD / AX_HOLD** и 0 weak
листьев/AX ролей, **не** доказательство GPT reply. Parent проверил
2 исходные вкладки, два черновика, равенство длины/числа детей/SHA
содержимого и URL, закрытие временной вкладки; `browser_send=false`,
`production_unchanged=true`. Безопасность original state PASS.
Источник нового этапа: `ops/admin-scripts/web18_temporal_ax_readonly.py`
дополнен закрытыми причинами `ax_hold_code` и отдельным CDP-join
`capture_temporal_cdp_linkage` на той же pinned read-only Page с
`cdp_hold_code`, ограниченными счётчиками и строгим parser; приватный
текст/URL/IDs не экспортируются. 30 локальных AX/CDP unit PASS,
полный регресс **1693 OK (4 skipped)**, wheel и source-boundary PASS;
новая live CDP acceptance **пока не выполнена**.

**WEB-18, 22.11.2026 — AX parent/child schema fix, SOURCE ONLY:**
У `ops/admin-scripts/web18_temporal_ax_readonly.py` дочерний CHILD выдавал
extra `pinned_url`, а строгий parent требовал `same_chat`; родительский
`unsafe WEB-18 AX child metadata` теперь объясняется локально проверяемым
контрактным дефектом. В CHILD начальный ключ исправлен на `same_chat`;
parent-парсер/требования безопасности не изменены. Новый тест проверяет
не fake-ответ, а **AST исполняемой CHILD-строки**, включая все записываемые
ключи; 11 профильных тестов PASS, полный локальный регресс
**1690 OK (4 skipped)**. Это ещё **не** реальный Netcup AX PASS;
для подтверждения нужен повторный read-only owner gate. Предыдущий
[CI #45053723861](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45053723861)
для `66a4690`: три Linux и wheel PASS, Windows по прежней CI-WIN-001 FAIL.
Production `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18, 22.11.2026 — CDP DOMSnapshot+AX linking (SOURCE ONLY):**
Встроен `chatgpt_web_temporal_cdp.py`: две нативные read-only CDP операции
на уже выделенной Playwright Page между hash-only DOM наблюдениями,
strict join через Chrome backend DOM IDs только внутри `main`, SHA структуры
и фиксированные счётчики вместо raw текста/URL/атрибутов/ID. 16 новых
synthetic unit tests PASS; полный локальный регресс **1689 tests OK,
4 skipped**, compileall, public-source/workflow check, wheel PASS;
CI нового коммита проверить после публикации. Отбор технологий
(Playwright MCP, browser-use, Steel, AgentQL, Stagehand, Crawl4AI,
Puppeteer, CDP) см. [WEB18_BROWSER_TECH_REVIEW](./WEB18_BROWSER_TECH_REVIEW.md).
Модель/автор/целый ответ/GPT ACK не подтверждены, TaskInbox не подключён;
нет нового Send, production deployment и платных API. WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — live после AX parser HOLD:**
[owner-admin #45050381280](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050381280)
1673 tests PASS, скрипт остановился на `unsafe WEB-18 AX child metadata`;
этот лог **не доказывает AX result или cleanup**. Отдельно
[no-click #45050671837](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050671837)
SUCCESS: ровно две исходные вкладки до/после, обе непустые черновые
области, те же URL, никакого click/Send, popup закрыты; bytewise draft
равенство не проверено. `MODEL_BUTTON_HOLD` только из-за другого home
model label, не потери вкладки. GitHub Linux 3.11/3.12/3.13 и wheel PASS,
Windows CI-WIN-001 FAIL. Production `0.3.11a0`, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Нужна безопасная
диагностика parent parser HOLD, затем read-only CDP acceptance.

**WEB-18, 22.11.2026 — первый Netcup AX/DOM gate STOP до браузера:**
[owner-admin #45049834101](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45049834101)
прошёл immutable request, исходник, 1672 runner unittest и wheel,
но Netcup script закончил `isolated Python missing; HOLD` **до CDP**:
стандартный `venv/bin/python` — symlink; новый скрипт ошибочно отвергал
symlink, хотя runtime manifest и `is_file()` корректны. В source исправлен
этот guard, добавлен offline symlink тест, **1673 полный regression OK
(4 skipped)**; повторный owner request
требует отдельного нового commit. **Не было нового ChatGPT Send/открытия
вкладки или изменения production/SQLite**. WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — исходный isolated AX/DOM gate (SOURCE ONLY):**
Подготовлен скрипт `ops/admin-scripts/web18_temporal_ax_readonly.py` для
однократного наблюдения в прежнем test chat, только после immutable
owner-admin request. Он проверяет две сохранённые исходные вкладки/черновики,
временную вкладку того же project/chat UUID (включая canonical project slug),
два native `aria_snapshot` bracket и закрытие временной вкладки. Утечки raw
сообщений и URL в stdout запрещены строгим JSON-валидатором; ChatGPT Send,
role proof, TaskInbox ACK, production deploy отсутствуют. До первой заявки live не было;
9 новых offline-тестов + **1672 полный регресс OK (4 skipped)**, compile,
public-source/workflow-boundary/diff-check PASS; первый live pre-CDP HOLD выше.
WEB-18 `[ ] PARTIAL`, production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18, 22.11.2026 — native Playwright AX bracket (SOURCE ONLY):**
`capture_temporal_ax_bracket` проверяет два hash-only DOM снимка вокруг
встроенного `locator('main').aria_snapshot(timeout=1500)`, затем удаляет raw
AX и возвращает только SHA с ограниченными счётчиками ролей.
`UnattributedAXMonitor` требует stable DOM append, Stop→idle, cleared editor
и изменившегося/устоявшегося AX SHA. Scope/history/document/AX/race drift
дают HOLD; AX наследует данные DOM и **не доказывает** assistant, целостное
сообщение или TaskInbox ACK. Native Chromium локально заблокирован IPC
`Operation not permitted`; дополнительный browser test skipped, без обхода.
Полный локальный regression **1663 OK (4 skipped) / 72.323s**;
compileall/workflow-boundary/diff-check PASS.
Live Netcup нового кода не было, production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — временное наблюдение + open-source browser review:**
На базе уже имеющегося Playwright/CDP добавлен отдельный read-only
`capture_unattributed_delta` и `UnattributedDeltaMonitor`. Hash-only
ordered `p/li` snapshots проверяются на pinned scope, append-only history,
Stop visible→gone, cleared editor и стабильность. Результат `OBSERVED`
означает лишь изменение UI, не роль/границу сообщения/GPT ACK; строгий
`TemporalSendCorrelation` этот слабый снимок не принимает. Сравнение
Playwright MCP, browser-use, Stagehand, Crawl4AI и вывод о native
Playwright/AX + temporal event observation: [обзор](./WEB18_BROWSER_TECH_REVIEW.md).
Выкладки/live Send/TaskInbox/production/SQLite изменений не было;
WEB-18 `[ ] PARTIAL`, production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18, 22.11.2026 — Netcup speaker-heading live:**
[owner-admin #45042997056](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45042997056)
SUCCESS, source `62d1055`, request `bb6dbe7`, `OWNER_ADMIN_TESTS_PASS`.
На двух известных `div`-ветвях **ровно по одному `h4.sr-only`**, но оба
текста заголовков классифицированы **`unrecognized`** при точном
en/ru/uk whitelist (raw текст не экспортировался). Это не доказывает
автора и не отрицает ответ GPT: `TOPOLOGY_ONLY`, `NO_TURN`,
`boundary_proven=false`, `message_pair_verified=false`,
`PINNED_ACK_HOLD`. Тот же chat/URL, временная вкладка закрыта, исходные
вкладки/оба черновика сохранены, Send=false, production `0.3.11a0` и
SQLite v14 не менялись. [CI #45042997095](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45042997095):
Ubuntu 3.11/3.12/3.13 + wheel PASS, Windows CI-WIN-001 FAIL;
source regression 1646 OK (3 skipped). WEB-18 `[ ] PARTIAL`; дальше —
только source-only безопасная классификация неизвестных heading patterns
или независимая аттестация полного message container.

**WEB-18, 22.11.2026 — heading speaker-hint source-only:** расширена
строгая диагностика 1 extra heading в каждой из двух известных ветвей:
только bounded `h1…h6` tag, `sr_only`/`visible`/`aria_hidden` и enum
точной speaker phrase `user`/`assistant`/`unrecognized`/`suppressed`/
`none`/`ambiguous`. Никаких сырых заголовков/HTML/DOM/URL наружу.
Дубли, вложенные headings, quote, hidden, malformed parent/child,
дрейф маршрута → HOLD. Даже positive pair не доказывает авторство,
`boundary_proven=false`, `ACK` не разрешён. **5 новых unit tests, полный
regression 1646 OK (3 skipped)**, compileall, Node syntax,
public-source/workflow/diff-check PASS. Пока без нового Netcup run,
Send/prod/SQLite не менялись, WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — Netcup extra-text categories live:**
[owner-admin #45041942147](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45041942147)
SUCCESS, source `8b6354b`, request `3882f5a`, `OWNER_ADMIN_TESTS_PASS`.
В каждой из двух отдельных `div`-ветвей **ровно один дополнительный
видимый `heading` text node** (`prompt/reply_extra_text_kind=heading`,
`prompt/reply_extra_text_nodes=1`). Заголовки не экспортировались.
Проверка точных `h4/h5/h6.sr-only` author-labels по-прежнему дала
`none/none`, так что это ещё не авторская атрибуция: `TOPOLOGY_ONLY`,
`NO_TURN`, `region_exclusive_candidate=false`, `boundary_proven=false`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Тот же чат/URL, две
исходные вкладки/черновики сохранены, временная закрыта, Send=false,
Netcup production `0.3.11a0` и task SQLite v14 без изменений. CI
[#45041942299](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45041942299):
Ubuntu 3.11/3.12/3.13 + wheel PASS, общий Windows CI-WIN-001 FAIL;
source regression 1641 OK (3 skipped). WEB-18 `[ ] PARTIAL`; следующий
source-only gate — безопасные структурные категории этих двух headings,
без сырых текстов и без повышения ACK.

**WEB-18, 22.11.2026 — extra-visible-text source-only:** в ограниченной
read-only диагностике `EXTRA_VISIBLE_TEXT` классифицируется отдельно по
обеим ветвям в whitelisted `button/link/heading/tooltip/status/paragraph/
other/mixed/none` с bounded count 0–99. Никакие raw тексты, DOM-классы,
метки, URL не экспортируются. Любое несоответствие типа, числа узлов,
категории или redirect → HOLD; положительная категория не устанавливает
message identity или author role. Дополнены mock и JS negative tests;
**4 новых unit tests, полный regression 1641 OK (3 skipped)**, compileall,
Node syntax/public-source/workflow/diff-check PASS;
живой Netcup этим исходником ещё не проверен. WEB-18 `[ ] PARTIAL`,
production/Send/SQLite не менялись.

**WEB-18, 22.11.2026 — Netcup region exclusivity live:**
[owner-admin #45040991809](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45040991809)
SUCCESS, source `f19793d` / owner request `eb0cc38`,
`OWNER_ADMIN_TESTS_PASS`. Прежняя топология двух `div`-ветвей подтверждена,
но `region_exclusive_candidate=false`,
`region_candidate_reason=EXTRA_VISIBLE_TEXT`: в одной или обеих ветвях
есть дополнительный видимый text-node, сырой текст не экспортировался.
Нет доказательства полного message container или роли;
`TOPOLOGY_ONLY`/`NO_TURN`, `boundary_proven=false`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Тот же чат и URL,
обе исходные вкладки/URL/черновики сохранены, временная вкладка закрыта,
Send=false, production `0.3.11a0` и task SQLite v14 неизменны.
[CI #45040991680](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45040991680):
Linux 3.11/3.12/3.13 + wheel PASS, Windows CI-WIN-001 FAIL; исходник
1637 regression OK (3 skipped). WEB-18 `[ ] PARTIAL`, дальше — source-only
классификация extra text в фиксированные категории или иной независимый
message identity proof, не отправка заново.

**WEB-18, 22.11.2026 — region-exclusivity source-only:** расширен
read-only topology probe необходимыми проверками двух ветвей: известный
целевой текст должен быть единственным видимым текстовым узлом в каждой;
вложенные quote/code/editor, nested author/turn, лишние sibling, большой
text scan и две `p`-ветви одного сообщения отсеиваются. Только fixed
`region_candidate_reason` и boolean, без текста/URL; даже положительный
candidate **не доказывает full message container или автора** (есть
контрпример с двумя `div` внутри одного сообщения). `boundary_proven=false`,
`ACK=false`; 5 новых unit tests, полный regression **1637 OK (3 skipped)**,
compile/public-source/workflow PASS, без нового Netcup run/Send/production изменения. WEB-18
`[ ] PARTIAL`; следующий отдельный gate — live read-only этой версии.

**WEB-18, 22.11.2026 — Netcup accessibility hints live:**
[owner-admin #45039470491](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45039470491)
SUCCESS, source `ee916cd`, request `63b8008`, `OWNER_ADMIN_TESTS_PASS`.
Два раздельных `div` под одним `div`, depth=9/9, но в обеих ветвях
`accessible_label=none`, `semantic_label_pair=false`; только
`TOPOLOGY_ONLY`/`NO_TURN`, `boundary_proven=false`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Это не опровергает наличие
GPT-ответа; авторство и полный message container не доказаны. Два
исходных черновика/вкладки/URL сохранены, временная закрыта, Send=false,
production `0.3.11a0` и task SQLite v14 неизменны. CI
[#45039470493](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45039470493):
Linux 3.11/3.12/3.13 + wheel PASS, Windows CI-WIN-001 FAIL. Полный
регресс исходника 1632 OK (3 skipped). WEB-18 `[ ] PARTIAL`; следующий
шаг — source-only строгие границы message container с negative tests.

**WEB-18, 22.11.2026 — accessibility-label source-only:** в bounded
DOM topology probe добавлены точные `sr-only` heading hints для `user` и
`assistant` (en/ru/uk). Вывод только fixed enum/boolean, не текст; visible,
quoted, duplicate/unknown → нет пары. Даже корректная пара —
`semantic_label_pair`, но `boundary_proven=false`, нет `ACK`. 6 новых mock
tests PASS, полный regression **1632 OK (3 skipped) / 63.777s**. Реальный Chrome
ещё не проверен этим исходником; WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — Netcup structural boundary live:**
[owner-admin #45038172111](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45038172111)
SUCCESS; два эксклюзивных `div` под одним `div` с двумя детьми, depth 9/9,
но `TOPOLOGY_ONLY`, `boundary_proven=false`, автор/turn отсутствует:
`NO_TURN`/`PINNED_ACK_HOLD`. URL same-chat stable, временная вкладка закрыта,
оригинальные вкладки/черновики и production/SQLite сохранены, Send=false.
CI Ubuntu+wheel PASS, Windows CI-WIN-001 FAIL. WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — source-only boundary topology:** новый
`BOUNDARY_PROBE_JS` считает только структурные параметры общего предка
двух известных узлов и их эксклюзивных ветвей (в bounded DOM snapshot).
Нет raw текста/URL, CSS/геометрия не удостоверяют автора; раздельные ветви
означают `TOPOLOGY_ONLY`, не `boundary_proven`. 7 новых negative/mock tests
PASS, общий regression **1626 OK (3 skipped) / 64.444s**. Планируемый live
read-only run отдельно от source и production. WEB-18 `[ ] PARTIAL`.

**WEB-18, 22.11.2026 — crash/race hardening, SOURCE ONLY:**
Приватный temporal SQLite journal теперь повторно проверяет owner/mode
каталога/файла, inode, schema revision на каждой операции и запрещает
использование унаследованного FD после `fork`. Новые offline тесты проверяют
изменённые права/schema, inode swap, независимый процесс и 8³ = **512**
неоднозначных temporal последовательностей с cold reopen: ни один путь не
разрешает автоматический повтор или provider ACK. **7 новых tests PASS;
полный regression 1619 OK (3 skipped) / 64.928s**. WEB-18 `[ ] PARTIAL`, Netcup
production `0.3.11a0` и работающие вкладки не менялись.

**WEB-18, 22.11.2026 — journaled temporal cycle, SOURCE ONLY:**
`TemporalJournaledCycle` объединил `capture_temporal_dom`,
`TemporalSendCorrelation` и private `SQLiteTemporalSendJournal` в одном
проверяемом test-double маршруте. До будущего внешнего Send обязателен commit
`UNKNOWN_SEND`; нет реального click/API/provider ACK и нет auto-resend.
Ошибки capture, route drift, timeout, duplicate и недостоверный scope →
sticky HOLD; только settle даёт hash-only `CANDIDATE`. **14 новых offline tests
PASS**, полный regression **1612 OK (3 skipped)**. Netcup/production не
менялись, WEB-18 `[ ] PARTIAL`, `POLICY_GO` и live boundary proof отсутствуют.

**WEB-18, 22.11.2026 — durable pre-click journal, SOURCE ONLY:**
`SQLiteTemporalSendJournal` отдельно от task DB записывает scope, hashes и
одноразовую попытку. `UNKNOWN_SEND` коммитится **до** потенциального Send;
повторная выдача попытки запрещена даже после `os._exit(37)` и перезапуска.
`CANDIDATE` не становится provider ACK, `HOLD` необратим. 13 новых offline
тестов и полный regression **1598 OK (3 skipped) / 61.774s**; реального CDP/ChatGPT Send,
TaskInbox ACK, Netcup deploy или изменения production/рабочей SQLite нет.
WEB-18 `[ ] PARTIAL`; реальные границы сообщений и `POLICY_GO` не доказаны.

**WEB-18, 22.11.2026 — source-only DOM snapshot collector:** реализован один
атомарный синтетический DOM read (без live browser), hash-only сериализация
контейнеров/редактора и строгая валидация результата в `TemporalFrame`.
13 новых DOM mock tests и полный regression 1585 OK (3 skipped).
Отсутствующие в реальном UI turn/author attributes по-прежнему означают
HOLD, не `TECH_GO`. Никакого Send/Netcup deploy/SQLite write; WEB-18 `[ ] PARTIAL`.
Остальное в [HANDOFF](../HANDOFF.md).

**WEB-18, 22.11.2026 — temporal source-only:** добавлен независимый
`TemporalSendCorrelation` для синтетических неизменяемых снимков до и после
единственной *логической* попытки Send. Итог при успешных проверках только
`CANDIDATE/TEMPORAL_PAIR_ONLY` (SHA/длина без текста), а не проверенный
assistant/ACK; quote/duplicate/redirect, drift baseline, неопределённый Send,
отсутствие stop→settle и небезопасный lease дают HOLD. Live DOM attestor,
atomic collector и durable pre-click журнал **не подключены**; live Netcup
и production не менялись. [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/)
ограничивают программное извлечение ответов ChatGPT, `POLICY_GO` нет.
WEB-18 `[ ] PARTIAL`, WEB-19/20 не начинались. Подробности в [HANDOFF](../HANDOFF.md).

**Уточнение WEB-18 (21.11.2026, после предыдущего снимка):** read-only owner-admin [#44950507107](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44950507107) SUCCESS доказал, что видимые `model=Instant` и `effort=Instant` ссылаются **на один DOM-элемент** (`model_is_effort_candidate=true`, `distinct_effort_count=0`), а не на два независимых переключателя. CI **1445 тестов за 63 с**, после [#44947614247](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44947614247) `cancelled` тестовый шаг ограничен 300 с и выдаёт поимённый прогресс. `WEB-18` всё ещё `[ ] PARTIAL`: выбор mode/model и pinned conversation не подтверждены; `TECH_GO/POLICY_GO/INTEGRATION_GO` не заявлены; Send и production не менялись. В исходнике добавлен fail-closed guard alias model/effort — source-only, проверяется offline, не live acceptance.

**Оперативный статус WEB-18 / 21.11.2026:** live Netcup [#44923340638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923340638) подтвердил **именно** AI Agent Engine ChatGPT Project, [#44923901414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923901414) — выбранный `Instant`, пустой editor. Первое обращение [#44924434346](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924434346) остановилось до Send; [#44924886637](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924886637) доказало наличие единственной активной aria-Send и очищенного draft. Второй однократный smoke [#44925253764](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44925253764) отметил `send_clicked_once=true`, новый адрес чата в точном проекте, но старые message-role selectors нули. **Read-only triage [#44926068337](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44926068337) SUCCESS:** тестовый prompt в разговоре; один известный ACK был в нём, а общий UI содержит **два** ACK (`main_chars=294`, без raw текста). Это свидетельство GPT-ответа, требующее отдельной DOM-атрибуции assistant. **Не повторять send.** Локальный regression 1383 OK (3 skipped); `WEB-18 [ ] PARTIAL / ONE LIVE SEND / ACK TWICE`, не завершённый `INTEGRATION_GO` и не независимо удостоверенный `POLICY_GO`. Production controller `0.3.11a0`, rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task DB v14 не менялись. [HANDOFF](../HANDOFF.md).

**Снимок на 21.11.2026. Базовый GitHub `main` перед WEB-01: `06e30efb347f344b084788a3850bfddaecaf0681`.** Этот файл — короткий индекс, а не замена [единому плану](../IMPLEMENTATION_ROADMAP.md), [HANDOFF](../HANDOFF.md), [Web-first gate](../infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md), исходникам и протоколам испытаний. Если описание расходится с кодом или свежими журналами, проверять первичные доказательства, не повышать статус задним числом.

## 1. Проверенные флажки дорожной карты

| Этап | Отмечено `[x]` / всего | Честный статус на текущий момент |
|---|---:|---|
| 1. Авторизация моделей | 13/17 | **ЧАСТИЧНО:** открыты 1.12 (длительный фоновый режим), 1.14 (real refresh/revoke), 1.15 (перенос авторизации), 1.17 (финальное решение GO/NO-GO) |
| 2. Архитектура, роли, права | 0/14 | **ОТКРЫТО:** архитектурные решения обсуждены и частично документированы, но чекбоксы 2.1–2.14 не закрыты испытаниями |
| 3. Open-source движок | 14/14 | **ЗАВЕРШЕНО В РАНЕЕ ПРИНЯТОМ OFFLINE-ОБЪЁМЕ:** это каркас, а не живой автономный GPT-оркестратор |
| 4. Netcup, безопасность, backup | 24/24 | **ПРИНЯТО В СОГЛАСОВАННОМ ОБЪЁМЕ:** Netcup и семь локальных снимков; копия вне VPS при полной утрате не доказана |
| 5. Системное ядро задач | 14/14 | **ПОДПУНКТЫ ЗАКРЫТЫ:** API/SQLite/DAG/permission/retry/process/offline интеграция проверены; это не доказательство самостоятельной работы всех агентов в production |
| 6. GPT/Claude-исполнители | 14/14 | **ПОДПУНКТЫ ЗАКРЫТЫ В УЗКОЙ ОБЛАСТИ:** source/offline контракты и ограниченные owner-approved одноразовые live GPT SIWC + Claude; это **не** обычный Web ChatGPT |
| 7. Главный ИИ-оркестратор | 7/14 | **ЧАСТИЧНО:** 7.1–7.6 и 7.10 отмечены `[x]` в описанном source/offline объёме; 7.7–7.9, 7.11 частично открыты; 7.12–7.14 не начинались |
| 8. Общение агентов и QA | 0/14 | **НЕ НАЧАТО:** схемы/частичные offline контракты этапа 7 ещё не заменяют живой MessageBus и QA |
| 9. MCP и рабочая панель | 0/12 | **НЕ НАЧАТО** |
| 10. Память и обучение процессов | 0/14 | **НЕ НАЧАТО КАК ОТДЕЛЬНЫЙ ЭТАП:** отдельная проектная память 7.6 существует offline; общая база, AI School/AI University не реализованы |
| 11. Пилот, подключение проектов, город | 0/18 | **НЕ НАЧАТО** |

**Итого по прямым подпунктам:** **86 `[x]` / 169**, **83 `[ ]`**. Метка `[x]` означает только доказанный **конкретный объём** соответствующего подпункта, **не** общий production PASS всей системы. Отдельная **7.7A — Secure Vault** есть в roadmap как открытый infrastructure BACKLOG **вне счётчика 169**, не забывать перед масштабированием новых проектов.

**Контроль выполнения подключения:** внутри [7.11 плана](../IMPLEMENTATION_ROADMAP.md) **19 внутренних WEB-01…16, WEB-18…20: 16/19 `[x]`, 3/19 `[ ]`**. WEB-01 — [source review](../infra/orchestrator/CHATGPT_WEB_WEB01_REFERENCE_REVIEW.md); WEB-02 — [adapter](../infra/orchestrator/CHATGPT_WEB_WEB02_ADAPTER.md), 12 unit PASS; WEB-03 — [agent sessions](../infra/orchestrator/CHATGPT_WEB_WEB03_SESSIONS.md), 14 unit PASS; WEB-04 — [Project gate](../infra/orchestrator/CHATGPT_WEB_WEB04_PROJECT_MEMBERSHIP.md), 14 unit PASS; WEB-05 — [mock ChatManager](../infra/orchestrator/CHATGPT_WEB_WEB05_CHAT_LIFECYCLE.md), 17 unit PASS, [CI #44889580956](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44889580956) Linux + wheel PASS, 17 WEB-05 Windows unit PASS, общий Windows FAIL по [CI-WIN-001](./KNOWN_ISSUES.md). **WEB-06 `[x] OFFLINE MOCK PASS`** — [model catalog/policy/selection](../infra/orchestrator/CHATGPT_WEB_WEB06_MODEL_SELECTION.md), 18 unit PASS, source `0.3.31a0`, без fallback при чужом/неподтверждённом model ID. [CI #44891594867](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44891594867): Linux 3.11/3.12/3.13 и wheel PASS, общий Windows FAIL по CI-WIN-001, все 18 WEB-06 Windows unit PASS. **WEB-07 `[x] OFFLINE MOCK PASS`** — [model-specific reasoning choice, policy и proof](../infra/orchestrator/CHATGPT_WEB_WEB07_REASONING_SELECTION.md), 22 unit PASS, source `0.3.32a0`, no fallback. **WEB-08 `[x] OFFLINE MOCK PASS`** — [scoped versioned project instructions](../infra/orchestrator/CHATGPT_WEB_WEB08_INSTRUCTIONS.md), 23 unit PASS, source `0.3.33a0`; чужие/устаревшие инструкции и непроверенный grant блокируются. **WEB-09 `[x] OFFLINE MOCK PASS`** — [scoped context pressure](../infra/orchestrator/CHATGPT_WEB_WEB09_CONTEXT_PRESSURE.md), 15 unit PASS, 1211 regression OK, source `0.3.34a0`; 60/75/90, bounded estimate, unknown → HOLD. **WEB-10 `[x] OFFLINE MOCK PASS`** — [crash-safe mock rotation](../infra/orchestrator/CHATGPT_WEB_WEB10_ROTATION.md), 17 unit PASS, source `0.3.35a1`, idempotent task/chat lineage; **WEB-11 `[x] OFFLINE MOCK PASS`** — [scoped checkpoint/memory handoff](../infra/orchestrator/CHATGPT_WEB_WEB11_HANDOFF.md), 19 новых unit PASS, 1247 regression OK, source `0.3.36a0`; **WEB-12 `[x] OFFLINE MOCK PASS`** — [TaskInbox/TaskPermissionGate/SharedCapacity + strict Web v1 response](../infra/orchestrator/CHATGPT_WEB_WEB12_CORE_BRIDGE.md), 17 новых Linux unit PASS, 1264 regression OK, source `0.3.37a0`; **WEB-13 `[x] OFFLINE MOCK PASS`** — [durable correlation/lease/ACK + безопасный bounded pre-send retry](../infra/orchestrator/CHATGPT_WEB_WEB13_DELIVERY.md), 15 новых Linux unit PASS с настоящим `os._exit(37)` и double-delivery, 1279 regression OK, source `0.3.38a0`, **без** реального Web UI/автоматического recovery; **WEB-14 `[x] OFFLINE MOCK PASS`** — [closed fault codes + scoped sticky HOLD](../infra/orchestrator/CHATGPT_WEB_WEB14_FAILURE_HOLD.md), 13 новых unit PASS, 1292 regression OK, source `0.3.39a0`, нет live browser или durable agent recovery; **WEB-15 `[x] OFFLINE MOCK PASS`** — [private SQLite FIFO/checkpoint/session scope + safe cold-start reconciliation](../infra/orchestrator/CHATGPT_WEB_WEB15_RECOVERY.md), 16 новых Linux unit PASS с настоящим `os._exit(37)` и restart, 1308 regression OK, source `0.3.40a0`, без сохранения реального browser login; **WEB-16 `[x] OFFLINE MOCK PASS`**; WEB-17 удалён решением владельца, WEB-18 `[ ] PARTIAL / NETCUP READINESS PASS`, WEB-19/20 `[ ]`. 169 прямых подпунктов/86 ранее выполненных не меняются. WEB-16 offline acceptance подтверждена; `LIVE_PASS`, лимиты обычного ChatGPT, `POLICY_GO` и итоговый `INTEGRATION_GO` **не достигнуты**.

**WEB-06 локальные проверки:** 18/18 новых unit PASS; общий регресс **1151 OK (3 skipped)**, wheel `0.3.31a0` и `compileall` PASS. `WEB-06` принят только в offline/mock-объёме, реальный UI и пределы подписки остаются неподтверждёнными.

**WEB-07 проверки:** 22/22 новых unit и 1173 локальный regression OK (3 skipped), source `0.3.32a0`, compileall/wheel PASS, reasoning proof до BrowserPort внутри FIFO. [GitHub CI #44894136371](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44894136371): Linux 3.11/3.12/3.13 и wheel PASS, Windows global FAIL на CI-WIN-001, все 22 новых Windows unit PASS. [Протокол](../infra/orchestrator/CHATGPT_WEB_WEB07_REASONING_SELECTION.md). Mock не означает реального выбора effort в UI.

**WEB-08 проверки:** 23/23 новых unit PASS, полный локальный регресс **1196 OK (3 skipped)**, wheel `0.3.33a0` с instruction bootstrap, compileall и diff check PASS. [CI #44895009301](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44895009301): Ubuntu 3.11/3.12/3.13 и wheel PASS, общий Windows FAIL на CI-WIN-001, все 23 новых Windows unit PASS. [Протокол WEB-08](../infra/orchestrator/CHATGPT_WEB_WEB08_INSTRUCTIONS.md).

**WEB-09 проверки:** 15/15 новых unit, полный локальный регресс **1211 OK (3 skipped)**, wheel `0.3.34a0`, compileall и diff check PASS. [CI #44897250136](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44897250136): Ubuntu 3.11/3.12/3.13 и wheel PASS; Windows global FAIL по прежней CI-WIN-001 (4 failures/44 errors), но 15/15 новых Windows unit PASS. [Протокол WEB-09](../infra/orchestrator/CHATGPT_WEB_WEB09_CONTEXT_PRESSURE.md). Это лишь scoped offline preflight, не настоящий ChatGPT token count или ротация чата.

**WEB-10 проверки:** 17/17 новых offline unit с idempotent mock-port, SQLite-journal и настоящим kill дочернего процесса между mock create и commit; полный локальный regression **1228 OK (3 skipped)**, wheel `0.3.35a1`, compileall/diff check PASS. [CI #44898972473](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44898972473): Ubuntu 3.11/3.12/3.13 и wheel PASS, 17/17 WEB-10 Windows unit PASS, global Windows FAIL лишь по прежней CI-WIN-001 (4 failures/44 errors). [Протокол WEB-10](../infra/orchestrator/CHATGPT_WEB_WEB10_ROTATION.md). Никакой live-автоматизации ChatGPT; ограниченный журнал ротации не заменяет TaskInbox/WEB-15.

**WEB-11 проверки:** 19/19 новых offline unit PASS, включая проверку `COMMITTED` WEB-10 journal/активного mock-чата, pinned checkpoint/memory, WEB-08 grant/instructions, отказ cross-scope, восстановление и FIFO. Полный локальный regression **1247 OK (3 skipped)**; wheel `0.3.36a0`, `compileall` и diff check PASS. [Протокол WEB-11](../infra/orchestrator/CHATGPT_WEB_WEB11_HANDOFF.md), [source `468c91e`](https://github.com/vl-ktk/ai-agent-engine/commit/468c91e8150aa32bbd77de35c84d63dedf17306d): [первый CI #44900933638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44900933638) отменён на Linux 3.11 новым docs commit (Linux 3.12/3.13+wheel PASS, 19/19 новых Windows PASS). [Повторный CI #44901368899](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44901368899) на том же исходнике + документации: **Linux 3.11/3.12/3.13 и wheel PASS**, общий Windows FAIL по старой CI-WIN-001. Только scoped mock-port; **не** работающий live ChatGPT, серверная память, TaskInbox/lease или `POLICY_GO`.

**WEB-12 проверки:** 17 новых Linux SQLite unit PASS, полный локальный regression **1264 OK (3 skipped)**, wheel `0.3.37a0`, compileall/diff check PASS. [Протокол реального ядра + mock Web](../infra/orchestrator/CHATGPT_WEB_WEB12_CORE_BRIDGE.md): проверены owner/pin/permission/budget, provider-neutral request/response, невозможность повторной локальной отправки при `RUNNING/SUCCEEDED` и сохранение слота при неопределённом итоге. [Source `077e28f`](https://github.com/vl-ktk/ai-agent-engine/commit/077e28f6def193d0060e56e3273f442568d4a9c1), [CI #44902277270](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44902277270): Linux 3.11/3.12/3.13 и wheel PASS; общий Windows FAIL по прежней CI-WIN-001 (4 failures/44 errors), 17 WEB-12 Linux-only tests skipped. Живого Web UI и TaskInbox delivery ACK пока нет.

**WEB-13 проверки:** 15 новых Linux SQLite tests PASS: реальный kill дочернего процесса внутри mock BrowserPort и restart без второго side effect, concurrent double-delivery, denial/retry budget, lease expiry → HOLD, ack failure после `SUCCEEDED`, permissions/schema/secrecy журнала. Полный локальный regression **1279 OK (3 skipped)**, `compileall`, wheel `0.3.38a0`, `git diff --check` PASS. [Source `4b3350c`](https://github.com/vl-ktk/ai-agent-engine/commit/4b3350c10408ce1b5cf1b2252e7f52480d70d4d4), [протокол](../infra/orchestrator/CHATGPT_WEB_WEB13_DELIVERY.md). [CI #44903904629](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44903904629): Ubuntu 3.11/3.12/3.13 и wheel PASS, Windows global FAIL по прежней CI-WIN-001 (4 failures/44 errors, 210 skipped), все 15 новых WEB-13 skipped как Linux-only; новые Windows failures по WEB-13 не обнаружены. Внешней гарантии exactly-once нет; после неопределённого исхода ручной reconciliation, а не повторная отправка. TaskInbox v17 без миграции; Netcup/production и обычный ChatGPT UI не затронуты.

**WEB-14 проверки:** 13 новых unit PASS (9 cross-platform, 4 Linux-only): все закрытые fault codes auth/session/rate-limit/timeout/UI drift/CAPTCHA/anti-bot/wrong scope/model, malformed/unknown response → HOLD, подозрительные сообщения/поддельные коды не интерпретируются, 20 конкурентных вызовов → одна mock попытка, следующий WEB-13 delivery заблокирован до выдачи token, при ошибке во время вызова сохраняется `ACTIVE` lease/capacity. Полный локальный regression **1292 OK (3 skipped)**, wheel `0.3.39a0`, `compileall`, diff check PASS. [Source `34bdebb`](https://github.com/vl-ktk/ai-agent-engine/commit/34bdebbe0ece050a918b96d998ede6f4da9c411f), [протокол](../infra/orchestrator/CHATGPT_WEB_WEB14_FAILURE_HOLD.md). [GitHub CI #44905071753](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44905071753): Ubuntu Python 3.11/3.12/3.13 и wheel PASS, Windows global FAIL по прежней CI-WIN-001 (4 failures/44 errors, 214 skipped), 9 новых WEB-14 Windows tests PASS и 4 Linux-only skipped. Guard in-memory, не durable session recovery; реального UI/CAPTCHA/bypass/проверки лимита обычной подписки нет.

**WEB-15 проверки:** 16 новых Linux-only unit PASS (включая настоящий kill дочернего процесса внутри mock BrowserPort, cold restart без повторной отправки, FIFO/permission/checkpoint/request integrity, pre-send capacity и durable fault); полный локальный regression **1308 OK (3 skipped)**, `compileall`, wheel `0.3.40a0`, diff check PASS. [GitHub исходник `84e3d034`](https://github.com/vl-ktk/ai-agent-engine/commit/84e3d034d563f8924a7363e61ebf91531fd17f63) и [CI #44908451926](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44908451926): Ubuntu 3.11/3.12/3.13 и isolated wheel PASS, общий Windows FAIL из-за прежней CI-WIN-001 (4 failures, 44 errors, 230 skipped; 16 новых Linux-only skipped). Нет настоящего ChatGPT session persistence, реального web-драйвера, `TECH_GO`/`POLICY_GO`, production выкладки. [Протокол WEB-15](../infra/orchestrator/CHATGPT_WEB_WEB15_RECOVERY.md).

**WEB-16 проверки:** 8 новых Linux-only multi-project integration tests PASS: один TaskInbox/2 approved teams+plans/2 profiles, модели+effort, параллельные FIFO, WEB-09→10 rotation, WEB-11 handoff, WEB-13/14 ACK/HOLD, WEB-15 cold restart/reconciliation, запрет чужих scope, CAPTCHA и unknown send. Полный локальный regression **1316 OK (3 skipped)**, повтор на финальной версии `0.3.41a0`, `compileall`, wheel+SHA/diff check PASS. [Протокол](../infra/orchestrator/CHATGPT_WEB_WEB16_ACCEPTANCE.md), [GitHub source `6d3fcec`](https://github.com/vl-ktk/ai-agent-engine/commit/6d3fcec313bb339200f2dbdf29b918eeb2b25811), [CI #44910201321](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44910201321): Ubuntu 3.11/3.12/3.13 и wheel PASS, общий Windows FAIL старый CI-WIN-001 (4 failures, 44 errors, 238 skipped; 8 новых тестов пропущены). Вся матрица не зелёная, real ChatGPT/live/Netcup/`TECH_GO`/`POLICY_GO` нет.

**WEB-18 факты/блокер:** владелец удалил WEB-17, направил WEB-18 на существующий Netcup и отдельно 21.11.2026 сообщил, что разрешение на браузерное подключение получено ранее; запись `OWNER_ATTESTED`, документальные условия провайдера не представлены. [GitHub read-only status #44911287445](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44911287445) и **[настоящий owner-admin readiness #44912163882](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44912163882) PASS**: pinned SSH/root, три службы active, core release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite v14/integrity PASS, v14–v17 backup hook reviewed, один старый snapshot verify + disposable restore PASS. Новый источник [f4ae730](https://github.com/vl-ktk/ai-agent-engine/commit/f4ae7306208f551c32d1f2d49e869d7f1aa67bc4), 5 unit tests PASS, полный локальный 1321 OK (3 skipped). Код `0.3.41a0` source-only, реального ChatGPT BrowserPort/send/response нет; публичные [Terms of Use](https://openai.com/policies/terms-of-use/) ограничивают программное извлечение Output, независимого `POLICY_GO` пока нет. WEB-18 **[ ] PARTIAL / NO LIVE GPT**, не было deployment, миграции SQLite или платных API; [протокол](../infra/orchestrator/CHATGPT_WEB_WEB18_LIVE_BLOCKER.md).

## 2. Точка остановки — текущий 7.11

| Компонент | Что реально сделано | Чего ещё нет / что держим HOLD |
|---|---|---|
| `chatgpt_web` | WEB-01…16: [scoped mock sessions](../infra/orchestrator/CHATGPT_WEB_WEB03_SESSIONS.md), [Project gate](../infra/orchestrator/CHATGPT_WEB_WEB04_PROJECT_MEMBERSHIP.md), [ChatManager/rotation](../infra/orchestrator/CHATGPT_WEB_WEB10_ROTATION.md), [model/effort policy](../infra/orchestrator/CHATGPT_WEB_WEB07_REASONING_SELECTION.md), [WEB-08 instructions](../infra/orchestrator/CHATGPT_WEB_WEB08_INSTRUCTIONS.md), [WEB-11 scoped context](../infra/orchestrator/CHATGPT_WEB_WEB11_HANDOFF.md), [WEB-12 TaskInbox+capacity](../infra/orchestrator/CHATGPT_WEB_WEB12_CORE_BRIDGE.md), [WEB-13 durable mock delivery/ACK](../infra/orchestrator/CHATGPT_WEB_WEB13_DELIVERY.md), [WEB-14 безопасный fault HOLD](../infra/orchestrator/CHATGPT_WEB_WEB14_FAILURE_HOLD.md), [WEB-15 durable queue/cold restart](../infra/orchestrator/CHATGPT_WEB_WEB15_RECOVERY.md), [WEB-16 интегральная приёмка](../infra/orchestrator/CHATGPT_WEB_WEB16_ACCEPTANCE.md), source `0.3.41a0` | **НЕТ** реальных ChatGPT Project/chats, подтверждённой UI membership, browser profiles, live model/effort verification, настоящего mailbox/recovery после неизвестного side effect, live подключения или доказанного ChatGPT quota; `POLICY_HOLD` |
| `SharedCapacity` | Исходники + SQLite v17, offline тесты, disposable Netcup **GPT SIWC + Claude** owner-approved E2E PASS | Нет включения во все вызовы постоянного диспетчера; production лимиты не утверждены; рабочая SQLite остаётся v14 |
| 7.7 QA incidents | Часть source-only диагностики, протоколов и разовых gate/тестовых заготовок | Полный живой поток дефектов и production-приёмка не завершены |
| 7.8 Эскалация | Source-only/частично согласованные правила кризисного специалиста | Нет end-to-end живой эскалации/доставки владельцу |
| 7.9 Руководители направлений | Source-only owner-approved contract + SQLite v16, offline tests | Нет live owner-intake и назначения в работающем оркестраторе; `DEFERRED/PARTIAL` |
| 7.10 Обмен подзадачами | `[x]` контракт и offline QA узких scoped peer subtasks | Живой обмен сообщениями между самостоятельными чатами не работает |
| 7.12–7.14 | Требования определены | Не выполнялись; после 7.11/gate |
| Project ChatManager и chat rotation | WEB-05 mock lineage, WEB-09 пороги, WEB-10 mock idempotent rotation, WEB-13 TaskInbox delivery lease/ACK и WEB-15 Linux SQLite cold-start recovery логической FIFO-очереди с crash/double-send тестами | Нет реального web-провайдера, настоящей ротации UI, сохранения авторизации браузера или безопасного автоматического повторения при неизвестном внешнем результате; такие случаи HOLD |
| Project instructions/model-effort | Архитектурные правила и server registry предложены | Нет проверенного управления проектами/выбором веб-моделей/усилия |
| Общая библиотека знаний | Требования изоляции и передачи утверждены | Нет доказанной общей публикации/retrieval по grants |
| AI School/AI University | Instant/высокое рассуждение и правило **трёх подтверждённых неудач суммарно по школе/проектам** описаны | Нет запущенных учеников/исследователей, глобальной дедупликации и проверенной автоматической передачи |

**Строгая следующая работа:** **WEB-18 `[ ] PARTIAL` — завершить реальное подключение на основном Netcup**, по прямой команде владельца; WEB-17 удалён из активного плана без перенумерации. [Netcup readiness PASS #44912163882](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44912163882), владелец подтвердил ранее полученное разрешение (`OWNER_ATTESTED`), но текст/сфера действия провайдерского разрешения не доступны для проверки и нет настоящего ChatGPT BrowserPort/response. [Доказательства и условия завершения](../infra/orchestrator/CHATGPT_WEB_WEB18_LIVE_BLOCKER.md). WEB-19/20 не начинать до работающего разрешённого канала и живого результата. Не переключаться незаметно на Work/Codex/SIWC/paid API; отдельные расходы только с разрешения владельца.

## 3. Что зафиксировано о реальном Netcup

- Из последнего подтверждённого [HANDOFF](../HANDOFF.md): production controller **`v0.3.11a0`**, release/rollback **`0e04af007375d82daf8f7d3b36c71abb0c784e0b`**, рабочая task SQLite **`v14`**.
- Изолированные owner E2E [#44807319708](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44807319708) OFFLINE PASS и [#44808394097](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44808394097) **SIWC GPT + Claude LIVE PASS** — *не* deployment новой SQLite и *не* проверка обычного Web ChatGPT.
- Запись текущей даты — **документальная**, состояние работающего Netcup напрямую в этом действии **не перепроверялось**. Никогда не интерпретировать этот снимок как новый live health-check.

## 4. Обязательные правила обновления после каждого подпункта

1. Сначала сверить исходник `main`, текущую живую версию (если имеет отношение), `HANDOFF` и область поручения владельца.
2. По каждому действию отделить **решение/архитектуру**, **код без тестов**, **OFFLINE PASS**, **isolated LIVE PASS**, **production deployment** и **принятый подпункт `[x]`**. Не повышать статус без соответствующего доказательства.
3. Записать в roadmap: точный ID подпункта, что сделано и что осталось, фактические тесты/артефакты/CI, known issues и риск, `GO/HOLD/NO-GO`. При подтверждённой повторяемой ошибке — также [KNOWN_ISSUES](./KNOWN_ISSUES.md) и регрессионную защиту.
4. В начале `HANDOFF.md` оставить **одну актуальную короткую записку** с текущим пунктом, последним commit/source, live version, release rollback ID, проверками и следующим действием. Исторические записи сохранять там или в Git history, но не считать более свежими текущей записки.
5. Перед выкладкой проверить HEAD и live release ещё раз; не затирать чужой source/deploy, не менять production без поручения. После изменения перепроверить опубликованный Git SHA и настоящие результаты.
6. Этот реестр — **снимок**: после следующих выполненных работ обновить и его, чтобы сумма статусов, roadmap и HANDOFF не расходились. Если есть противоречие — `HOLD` до проверки первичных доказательств.

## 5. Ссылки для передачи задачи

- [Единый roadmap](../IMPLEMENTATION_ROADMAP.md)
- [Текущий HANDOFF](../HANDOFF.md)
- [ChatGPT Web First Gate](../infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md)
- [Реестр повторяющихся дефектов](./KNOWN_ISSUES.md)

**С этого статуса не следует право запускать live ChatGPT web-автоматизацию, переносить секреты или обновлять production.**
