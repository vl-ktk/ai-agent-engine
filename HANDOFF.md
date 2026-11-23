# HANDOFF — 2026-11-23 — WEB-18 / private MCP stdio transport

**WEB-18, 23.11.2026 — candidate `0.3.50a0`: runnable disposable Chromium MCP pilot (branch, CI pending).**
Source baseline `main` `0ae6d07b13deb27763de4a6ae1a3c7e0828dec63`, rollback to this source SHA if needed; last previously confirmed live `0.3.11a0` (live rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`), live state not newly verified.
New module `ai_agent_engine/browser_mcp_pilot.py`, Linux-only CLI `python -m ai_agent_engine.browser_mcp_pilot --confirm-synthetic-only`: creates isolated temporary SQLite RUNNING task/grants/0700 lease, launches headless disposable Chromium inside MCP bridge worker, allows only hardcoded route.fulfilled test HTML for `example.com/project-a`, no user DB/profiles/chats/network website navigation, no TaskInbox ACK. Add subprocess MCP stdio + **real Chromium** CI smoke `tests.test_browser_chatgpt_stdio_chromium`; validates original-tab protection, out-of-scope denial, real PNG, visual click, DOM result, replay HOLD, cleanup; CLI with no explicit flag must fail. CI package-build stage updated.
This is a real executable **synthetic pilot**, NOT live OpenAI Tunnel nor working owner task. Connection will still require ChatGPT custom MCP rights and Platform Tunnels, secure tunnel ID/runtime API key/user connection; no keys or costs authorized. Source **branch** `web18/stdio-real-chromium-0.3.50a0`, CI/PR status must be checked before merging. Production, Netcup SQLite, real browser profiles unaffected. WEB-18 PARTIAL; consumer ChatGPT Web Send POLICY_HOLD.

**WEB-18, 23.11.2026 — `0.3.49a0` SOURCE MERGED (PR #110), LIVE не выкладывали.**
Source main SHA: `dfb6da166186828812e832b2e7e0e82e83aa4279` (squash); предыдущий source main для revert: `1bae6d659c617bcb69c98c4db051de1a42de5994`. Ранее подтверждённый production `0.3.11a0`, live rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; live read **не проводился**, эту версию не выдавать за проверенную сегодня.
Добавлен приватный runner `run_private_browser_mcp_stdio(trusted_session_factory)`, работающий только через stdio и не создающий HTTP listener/ключи/новую owner задачу. Тест в отдельном MCP child process с synthetic SQLite task: 17 tools, PNG, click, denied out-of-scope, no replay; CI интеграция в Ubuntu wheel job. Инструкция: `infra/orchestrator/WEB18_PRIVATE_MCP_TUNNEL.md`.
GitHub [CI #45132689781](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45132689781) на итоговом head ветки: Ubuntu Python 3.11/3.12/3.13 PASS, MCP v2 11/11 PASS, MCP stdio subprocess PASS, real disposable Chromium 2/2 PASS, wheel/install/release rehearsal PASS. Windows Python 3.12 FAIL на старых POSIX-only тестах, в т.ч. `fcntl`. Это **не полностью зелёный** CI.
Критическая runtime граница: `SQLiteTaskStore` эксклюзивно блокирует DB через `flock`, второй независимый TaskInbox поверх активного controller запускать нельзя. Для live нужны либо целиком изолированный pilot owner/task store, либо MCP ingress внутри существующего controller с общей БД и авторизацией; **ни то ни другое live не делалось**. OpenAI Secure MCP Tunnel требует Platform `tunnel_id`, Tunnels permissions и runtime control-plane API key; не платный inference API, но доступность/стоимость не подтверждены. Нет connected tunnel, customer ChatGPT plugin, live CDP, ChatGPT Web Send/ACK; consumer Web остаётся `POLICY_HOLD`, WEB-18 `[ ] PARTIAL`. Production, реальные вкладки и секреты не изменены.
Следующий исполнитель: читать эту запись и исходник main; изучать owner-only runtime bridge с единственным SQLite writer и изолированной тестовой задачей, проверять Tunnel/Plugin только с корректной ролью, без расходов и без live вмешательства.

**WEB-18, 23.11.2026 — `0.3.48a0` SOURCE MERGED; live НЕ выкладывали.**
После проверки GitHub `main` baseline `50978db9ca361e02d50c9bd298ef1993ec8b366c` выполнена source-only доработка MCP browser bridge: отдельный durable `EXTERNAL_REQUEST` перед передачей приватного AX-текста через `browser_snapshot`, блокировка дальнейших MCP действий после `ACTION_UNCERTAIN`, `NAVIGATION_UNCERTAIN`, `CLOSE_UNCERTAIN` и после неожиданной ошибки на mutating tool. Неизвестный исход не вызывает повторного действия. Четыре новых протокольных теста.
Изолированная ветка `web18/mcp-failclosed-0.3.48a0` проверена в [CI #45131451692](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45131451692): Linux Python 3.11/3.12/3.13 PASS, MCP v2 client 11/11 PASS, disposable real Chromium 2/2 PASS, wheel build/install/release rehearsal PASS. Windows Python 3.12 FAIL в старых POSIX-only тестах (в т.ч. `fcntl` import); не выдавать общий CI за полностью зелёный. PR [#109](https://github.com/vl-ktk/ai-agent-engine/pull/109) squash-merged, кодовый commit `6cb92a026880f5ab821812b7e1f587fa8dd638a8`, source rollback baseline `50978db9ca361e02d50c9bd298ef1993ec8b366c` (только через отдельный проверенный revert, не force push).
Состояние: WEB-18 `[ ] PARTIAL`; HTTP MCP listener, OAuth/Secure MCP Tunnel, owner RUNNING task и реальная CDP-сессия не запущены/не проверены; пользовательский ChatGPT plugin не установлен. Consumer ChatGPT Web Send/ACK остаётся `POLICY_HOLD`. В настоящие вкладки, SQLite на Netcup и production не вмешивались. Последняя **ранее подтверждённая** live-версия `0.3.11a0`; её rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b` (прямой live read на этом шаге не проводился).
Далее: готовить authenticated owner-only MCP pilot с Secure MCP Tunnel и отдельно подтверждать законность/авторизацию живой сессии; без production и без автоматического ChatGPT Send.

**WEB-18, 22.11.2026 — ChatGPT MCP browser bridge, SOURCE ONLY.**
После сверки GitHub main baseline `3561a76acb85a25ef21467dd65e136b43a0bc149`
и [CI #45066660140](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45066660140)
(Linux Python 3.11/3.12/3.13 PASS, disposable real Chromium + wheel PASS,
Windows FAIL старой POSIX-only части) выбран **прямой официальный MCP-путь**
подключения browser tools к обычному чату ChatGPT — **без обязательной
локальной AI-модели и без платного inference API**. MCP SDK v2.3.0 optional;
новый `browser_chatgpt_mcp.py`: 15 scoped browser text tools,
`browser_observe` с настоящим MCP PNG, `browser_visual_click` по одному
внутреннему fresh screenshot token. Сам браузер + Playwright создаются
в одном persistent single-worker thread; отдельный durable
`EXTERNAL_REQUEST` перед выдачей приватного PNG модели, scope/lease/grants
остаётся у существующего `TaskBrowserTools`. При отмене/неизвестном исходе
дальнейшие вызовы HOLD без скрытого повтора. Ни один инструмент не ставит
TaskInbox ACK и не открывает ChatGPT Web Send.

Новый Python MCP client→server offline protocol: **7 tests PASS**;
полный повторный локальный регресс **1753 tests OK (6 skipped) / 69.872 s**;
`compileall`, public-source scan, workflow boundaries и staged diff PASS;
wheel **`ai_agent_engine-0.3.47a0-py3-none-any.whl`** PASS, MCP bridge
включён в пакет. Добавлен opt-in **disposable real Chromium E2E через
фактический MCP image tool**, будет запущен CI Ubuntu package-build,
пока **PENDING до публикации и GitHub run**. Источник `0.3.47a0` —
новый коммит после проверки/push. В production изменений нет: последний
подтверждённый `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**Открытый блокер WEB-18:** MCP listener, OAuth/tunnel, конкретная
owner-authorized RUNNING task и настоящая CDP browser session **не
подключены/не проверены**; custom MCP plugin в пользовательском ChatGPT
не установлен. Из исходника нельзя выводить автономную работу GPT,
безлимитное subscription inference, смену GPT Projects или
`TECH_GO/POLICY_GO`. ChatGPT Web consumer Send/ACK остаётся отдельным
`POLICY_HOLD`. Продолжать WEB-18 с безопасной authenticated live MCP
приёмки; не начинать 7.12 и не менять рабочие вкладки без live gate.

**WEB-18, 22.11.2026 — локальный vision-model wire adapter, SOURCE ONLY.**
Source baseline `529d087f6095fd19d4959146bc7099e4da5f7504`,
GitHub [Actions #45064129507](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45064129507):
**реальный disposable Chrome E2E PASS**, build-wheel PASS, Linux 3.11/3.12/3.13
PASS, Windows FAIL (POSIX-only compatibility остаётся отдельной проблемой).
Новый `browser_local_vision.py`: владелец может указать **локальный
image-capable OpenAI-compatible model** по точному model ID и порту
`127.0.0.1`; bytes PNG → multimodal Chat Completions → строго валидированный
один `VisualDecision`. Никаких платных API/сетевых облачных вызовов,
API ключей, cookies, credentials или ChatGPT Send; реальная локальная
модель **не** запускалась/не проверялась. Вокруг каждого model-call
дополнительно durable `EXTERNAL_REQUEST` (перед передачей image),
как и double gate для browser action. Zero retries, bounded HTTP,
fail-closed model pin, JSON schema, prompt injection не создаёт grant;
screenshot TTL 90 s с повторным SHA-256 кадра непосредственно перед
координатным кликом. Real-Chromium CI test теперь проверяет путь
**настоящий PNG → fake локальный model transport → mouse.click**.
Версия source `0.3.46a0`: **1745 tests OK (5 skipped) / 71.629s**
после полного повторного прогона; профильные offline vision tests PASS,
compileall/public-source/workflow boundaries/diff PASS, wheel PASS.
Первый общий прогон дал **1 flaky FAIL в старом WEB-11 FIFO race-test**
(`pending=1`, ожидалось 2); отдельный тест PASS и повторный полный
регресс PASS. Непредсказуемую гонку не скрывать; отдельную часть WEB-11
не изменяли. Новый GitHub CI и реальный Chromium smoke с fake model
**пока PENDING** до публикации source.
Live release последний подтверждённый `0.3.11a0`, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`; Netcup controller,
task SQLite, исходные вкладки и черновики не менялись. WEB-18 `[ ] PARTIAL`:
не подключены локальная модель и реальная owner-CDP worker-сессия;
для consumer ChatGPT Web по-прежнему независимый `POLICY_HOLD`.


**WEB-18, 22.11.2026 — source-only vision planner + disposable Chromium E2E.**
Продолжение с GitHub `main` `7a49a4dfafed641d76283c902b8f8783371cd22f`:
`browser_visual_agent.py` и расширение `TaskBrowserTools` дают существующему
доверенному RUNNING worker полноценный **in-memory PNG → image-capable
planner callback → scoped browser action** цикл без платной модели/API.
Строгий project URL prefix, Linux exclusive Chrome lease, SQLite durable
`EXECUTE_TOOL` на чтение/действие и nested `EXTERNAL_REQUEST` на эффект.
Координаты принимаются только из последнего frame: URL/viewport/PNG
SHA-256 повторно проверяются сразу перед click, одноразовый токен,
динамический UI → HOLD без повтора. Визуальный final **не TaskInbox ACK**.
Опциональный `test_browser_operator_chromium.py` запускает реальный
headless Chromium только при `AE_WEB18_CHROMIUM_SMOKE=1`, отдельный
Playwright browser в CI с synthetic route.fulfill/abort и исходным
test draft; все реальные websites/owner tabs/credentials не затрагивает.
`.github/workflows/ci.yml` теперь запускает этот disposable smoke в
package-build Ubuntu job. **До фактического успешного GitHub run E2E
PENDING**. Локальный полный регресс **1737 OK (5 skipped) / 74.547s**
(в том числе опциональный real-Chromium smoke skipped), профильные
39 unit PASS, compileall/public-source/workflow security/diff PASS;
wheel `ai_agent_engine-0.3.45a0-py3-none-any.whl` PASS.
Никаких ChatGPT Send, платных API, Netcup или production
изменений. Источник версии `0.3.45a0` после публикации; последний
live production **0.3.11a0**, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Статус WEB-18
`[ ] PARTIAL`: настоящий image-capable model/worker binding,
owner CDP E2E и provider policy/ACK отдельно не подтверждены.


**WEB-18, 22.11.2026 — browser task agent bridge, SOURCE ONLY.**
После публикации источника `8b5ca9ccf9db40883c00a64b60499224bd88db91`
(GitHub main подтверждён) следующий source-only контракт интегрирует
универсальный BrowserOperator с фактическим `Agent`/`ToolRegistry` и
RUNNING `TaskInbox`, не копируя второй агентный цикл. Новый
`ai_agent_engine/task_browser_tools.py` + тесты: 15 типизированных
семантических text tools, `EXECUTE_TOOL` для каждого вызова и вложенный
durable `EXTERNAL_REQUEST` только на эффект; дополнительный
owner-approved exact URL project prefix, shared process-level browser
profile lease через существующий `WorkspaceRoot.acquire`/POSIX `flock`,
HOLD на другой worker/project, stale assignment/task, отказ второго
контроллера даже до подключения. `browser_screenshot`/`visual_click`
остаются в низкоуровневом API, поскольку текущий Agent tool interface
текстовый, image-capable loop не готов.
Синтетический `FakeModel` прошёл Agent → Open Tab → Snapshot → Final,
реальный grant/audit SQLite PASS, без TaskInbox ACK. Открытый критический
пункт: live/disposable Chrome на Netcup/CI, image-capable tool transport,
WEB-18 technical/policy gates; никакой ChatGPT Web Send, customer data,
production или новая платная модель не использовались. Исходная версия
`0.3.44a0`, production последний подтверждённый `0.3.11a0`, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
**9 новых offline проверок** (2 URL-scope + 7 Agent/SQLite/browser lease);
весь репозиторий **1728 tests OK, 4 skipped, 70.926s**, `compileall` PASS,
wheel `ai_agent_engine-0.3.44a0` PASS. GitHub source SHA/CI — отдельно
после публикации. WEB-18 `[ ] PARTIAL`, 7.11 остаётся открытым.

**WEB-18, 22.11.2026 — смена фокуса владельцем на full-browser control,
универсальный оператор SOURCE ONLY.** GitHub `main` на старте этой работы
`39c3a2e59a5d594bd02b21332ffb715f10ab4b8c` (сверен с remote),
рабочая Netcup production по последнему подтверждённому live состоянию
`0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Дополнительно изучены официальные Playwright MCP, Browser Harness,
Chrome DevTools MCP, Browser Use, agent-browser, Stagehand, Crawl4AI,
OpenAI Computer Use. **Выбор:** переиспользовать установленный Python
Playwright/CDP и semantics готовых MCP инструментов, не добавлять второй
LLM/браузер/платный API. Новый `ai_agent_engine/browser_operator.py`
(`0.3.43a0` исходника) реализует **17 AI tool calls** для вкладок,
навигации, AX snapshot, скриншота, семантических действий и однократного
визуального клика, JSON tool schemas, owner-approved HTTPS hosts, защиту
исходных вкладок, default-deny, независимый `POLICY_HOLD` для ChatGPT.
`task_permission_browser_runner` связывает внешние браузерные эффекты
со scoped `TaskPermissionGate.run(EXTERNAL_REQUEST)` с durable SQLite
аудитом **до** действия и запретом двойного исполнения.
**22 изолированных теста** нового слоя, включая настоящую SQLite grant/deny,
PASS; полный локальный регресс **1719 tests OK, 4 skipped, 71.733s**;
`compileall`, public source/workflow boundary проверки PASS;
wheel **`ai_agent_engine-0.3.43a0`** собран, новый модуль внутри проверен.
Исходная GitHub-публикация и GitHub CI указываются отдельно после push.
В executor system Chromium не запускается:
`socket() failed: Operation not permitted`, bundled shell не установлен.
Действующий GPT `CDPBrowserPort` и его Send не менялись; реального Netcup
attachment, E2E, API-платежей и production deploy не было. Осталось:
отдельный disposable live Chromium тест на доступном Netcup/CI, включение
этого инструмента в task worker с exclusive browser lease, подтверждение
`TECH_GO/POLICY_GO` и отдельное авторство/ACK для ChatGPT Web. Ни при каких
обстоятельствах не повышать HTTP/TaskInbox ACK из клика или AX наблюдения.
Документация: [WEB18_BROWSER_OPERATOR.md](./infra/orchestrator/WEB18_BROWSER_OPERATOR.md).
**WEB-18 `[ ] PARTIAL`**, 7.11 не закрыт, следующие пункты не начинать.

**WEB-18, 22.11.2026 — доказана первичная причина native AX/CDP HOLD, editor selector SOURCE ONLY.**
[Owner-admin #45056348977](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45056348977)
(pinned request `0c6c9b2a07713edf6ee55bbdf5ba75cf48b234bd`, source
`1e9301209594ce640354df2a1cb22f068bc5caf4`) выполнил 1694 runner
tests PASS (1 skipped), owner/netcup gate SUCCESS, подтвердил сохранение
исходных вкладок/черновиков, no Send, production unchanged.
Новый оригинальный strict leaf код показал **`dom_hold_code=NO_COMPOSER`**:
в pinned временном проектном чате не найден строго ожидаемый
`#prompt-textarea`. Поэтому `AX_DOM_DRIFT`/`CDP_DOM_DRIFT` пока были
обобщённым следствием этого HOLD, а не доказанным DOM race. Следующий
source-only patch в `chatgpt_web_temporal_dom.py` и `_delta.py` допускает
**два ранее засвидетельствованных селектора** для *одного и того же* редактора:
`#prompt-textarea` либо `[contenteditable="true"][role="textbox"]`.
Объединение через `Set`, ровно 1 уникальный видимый editor, контроль
`contenteditable=true` и прежние hash/draft/stop правила; при 0/2
редакторах HOLD. Synthetic Node JS tests проверяют id-only, role-only,
both-on-same-node и два различных editor → HOLD. Полный локальный
regression **1697 tests OK, 4 skipped, 71.616 s**, wheel/compileall/
source-boundary PASS. Это не сообщение GPT, не provider ACK, не
гарантирует наличие редактора в новой временной вкладке.

**WEB-18, 22.11.2026 — CDP+AX live source-only probe выполнен, root-cause diagnostic.**
[Owner-admin #45055692648](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45055692648)
по immutable `213a804e6c4553ad33356834606e79675ba77001`
(source `de68407f77178e26fb717753ff4edeb5d2afaadd`):
1693 runner tests PASS (1 skipped), wheel, server gate SUCCESS,
`browser_originals_preserved=true`, `browser_send=false`,
`production_unchanged=true`. Однако weak AX и native CDP **оба HOLD**:
`ax_hold_code=AX_DOM_DRIFT`, `cdp_hold_code=CDP_DOM_DRIFT`,
0 листьев/linked AX, ACK=false, role proof=false.
**Важная коррекция:** оба `*_DOM_DRIFT` являются обобщающими метками:
wrapper подставляет их и при *любом* `TemporalCaptureHold` из общего
`capture_unattributed_delta` — не доказано, что сама страница менялась.
Для выяснения настоящей причины в CHILD добавлен независимый одноразовый
read-only strict DOM preflight с whitelist `dom_hold_code`,
`dom_leaf_count` в parent; никакого raw content/URL. 31 AX+CDP unit
тест PASS; полный локальный regression **1694 tests OK, 4 skipped,
72.706 s**, wheel/compileall/source-boundary PASS, без изменений
production, Send/TaskInbox. Следующая проверка —
отдельный pinned Netcup probe именно нового closed DOM reason.

**WEB-18, 22.11.2026 — Netcup AX retry SUCCESS как безопасная процедура,
но диагностический AX_HOLD; следующий CDP probe SOURCE ONLY.**
[Owner-admin #45055034931](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45055034931)
запущен по immutable `d66d20aa96ff67be46212ad144e77a7a79527fb7`
(reviewed source `1586e3dc692b169f65a64b1a61e8ff5137225733`):
1690 runner tests PASS (1 skipped), wheel, admin и server gate SUCCESS.
Parent metadata ошибка **больше не воспроизводится**; отчёт
`WEAK_AX_HOLD`, `reason=AX_HOLD`, `weak_leaf_count=0`, все 8 AX роли =0,
`browser_originals_preserved=true`, `browser_send=false`,
`task_inbox_ack=false`, `message_role_proven=false`, production unchanged.
Parent проверил 2 исходные вкладки, URL и digest/длину/DOM-форму обоих
редакторов до/после, отсутствие дополнительной вкладки и закрытие временной.
**Почему AX_HOLD — этот лог не раскрывает; не объявлять AX PASS.**
В следующем source-only изменении протокол расширен двумя независимыми
слабыми диагностическими выходами: whitelisted `ax_hold_code` и нативный
`CDP DOMSnapshot ↔ AX backendNodeId` join на той же уже открытой временной
вкладке, `cdp_hold_code`, ограниченные leaf/node counts. Parent строго
валидирует новые поля и невозможность подделать ACK/role; AX/CDP могут
порознь HOLD, оригиналы сохраняются; raw данные не передаются в GitHub.
30 unit AX+CDP PASS; полный локальный регресс **1693 tests OK
(4 skipped, 71.794 s)**, wheel, `compileall`, public-source/workflow
boundaries PASS. Это **ещё не live результат новой CDP версии**.
Источник прежней production `0.3.11a0`, rollback
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18, 22.11.2026 — устранена первопричина `unsafe child metadata`, SOURCE ONLY.**
После live AX owner-admin #45050381280 в исполняемой строке CHILD обнаружено
расхождение с валидатором parent: инициализировалось лишнее поле
`pinned_url` вместо обязательного `same_chat`. Child позже писал
`same_chat`, но `pinned_url` оставался, поэтому строгий parent отвергал
**любой** такой JSON независимо от AX. Заменён ровно один ключ CHILD,
валидатор **не ослаблен**; новый regression-test парсит сам встроенный
CHILD и сверяет весь фактический набор его начальных и присваиваемых полей
со строгим parent-контрактом. 11/11 профильных тестов PASS; полный локальный
регресс **1690 OK (4 skipped, 72.518 s)**, `compileall`, source-boundary
checks PASS. Старый live
HOLD нельзя считать доказательством, что AX был собран: теперь нужен
новый ограниченный owner-admin gate с прежними safety условиями.
Предыдущий [CI #45053723861](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45053723861)
для CDP source `66a4690758b7601b60c756e278746d2ef6e6fd95`:
Linux 3.11/3.12/3.13 + wheel PASS; общий Windows FAIL по CI-WIN-001.
Нового Send, production deploy и операций с рабочей SQLite не было.

**WEB-18, 22.11.2026 — расширенное изучение готовых browser-технологий и native CDP join, SOURCE ONLY.**
Проверены upstream Microsoft Playwright, Chrome CDP DOMSnapshot/Accessibility,
browser-use enhanced snapshot, Puppeteer, Steel Browser, AgentQL, Stagehand,
Crawl4AI, MutationObserver и сетевые события. Отдельный MCP/AI crawler
не добавляли: у нас уже работает Chrome+Playwright, а UI extraction не
доказывает автора/однократный Send. Из официального Chrome CDP взят более
полезный механизм: **сопоставление `backendDOMNodeId` AX и `backendNodeId`
DOMSnapshot**. Новый независимый `chatgpt_web_temporal_cdp.py` выполняет на
уже переданной Playwright Page hash-only DOM → 2 read-only CDP calls →
hash-only DOM, сверяет границы окна и выводит только hash структурной
топологии плюс whitelisted ограниченные счётчики ролей/листов. Приватные
строки, URL и CDP IDs в логах отсутствуют; ни role proof, ни GPT/TaskInbox
ACK, ни реального Send. 16 синтетических тестов нового модуля PASS;
полный локальный regression **1 689 tests OK, 4 skipped, 68.831 s**,
`compileall`, public-source/workflow boundary checks и сборка wheel PASS.
Новый Python-модуль включён в wheel `0.3.42a0`, но пакет **не установлен**
в production; CI нового коммита проверить после публикации.
**CDP live пока не проверен**.
Подробный технический выбор и первоисточники в
`docs/WEB18_BROWSER_TECH_REVIEW.md`. Production прежний `0.3.11a0`,
rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`;
WEB-18 `[ ] PARTIAL`, `TECH_GO/POLICY_GO/INTEGRATION_GO` отсутствуют.

**Последние живые Netcup результаты WEB-18, 22.11.2026.**
Исправленный AX owner-admin
[#45050381280](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050381280)
по source `7367ba803da44e88823f242fc5af2597eb40d7e4` и request
`667e17fcb587e1b27700ab77402492f35f8a950d` выполнил 1673 runner
unittest PASS и дошёл до read-only AX child, но parent завершился
`unsafe WEB-18 AX child metadata`; не заявлять AX proof или подтверждённый
cleanup по этому логу. Поэтому **не повторяли создание временной вкладки**.
Отдельный существующий no-click/no-navigation inventory
[#45050671837](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050671837)
по request `7ab343e185109e56a310c411ab07d9d444ea49c6` завершился SUCCESS:
`before_count=after_count=2`, `one_context=true`, `exact_original_tabs=true`,
оба редактора непусты, `tabs_preserved=urls_preserved=true`, оба popup закрыты,
`browser_send=browser_click=false`, `production_unchanged=true`.
`MODEL_BUTTON_HOLD` ожидаем из-за главной кнопки не-`Instant` (давний UI
факт), это **не** отказ сохранности двух tabs. Содержание черновиков bytewise
не сверяли, рабочую SQLite не читали/не меняли. Последний CI
[#45050671856](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050671856):
Linux Python 3.11/3.12/3.13 и wheel PASS, Windows 3.12 прежний `CI-WIN-001`
FAIL. Следующий этап — устранить AX metadata HOLD source-only с
отрицательными тестами, затем отдельно разрешённый staged CDP live probe;
никакого Send/retry/production.

**WEB-18, 22.11.2026 — исправление первого Netcup gate, SOURCE ONLY.**
Первый immutable owner-admin
[#45049834101](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45049834101)
по source `441f7cb97683ce1336a4b744233047fd1c7a95cd` и request
`0b66636536b609396f738559f363c0198c5dd9c2` прошёл проверку
одноразового JSON, source scan, **1672 runner unittest PASS**, wheel и SSH,
но остановился на Netcup с `RuntimeError: isolated Python missing; HOLD`.
Причина точно установлена: скрипт ошибочно запрещал стандартный venv symlink
`venv/bin/python`; прежние проверенные admin scripts разрешали его при
`is_file()`. Предотвращено до `runuser`/CDP attach и создания вкладки:
никакого browser Send/новой вкладки/доступа к drafts, prod/SQLite изменений.
Убран только лишний отказ, `is_file`/pinned runtime manifest сохранены,
добавлен 10-й тест на реальный symlink в тестовом каталоге.
Полный локальный regression **1673 OK (4 skipped) / 71.422s**; Python
compile, public-source/workflow-boundaries, diff-check PASS.
Нужно опубликовать фикс отдельным
source commit, потом новый одноразовый request с новым script SHA-256;
прежний request не перезапускать. WEB-18 `[ ] PARTIAL`,
production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**Исходная подготовка WEB-18, 22.11.2026 — native AX/DOM Netcup read-only gate, SOURCE ONLY.**
Новый независимый `ops/admin-scripts/web18_temporal_ax_readonly.py` через
существующий immutable owner-admin workflow прикрепляется к уже работающему
owner Chromium, требует ровно две исходные вкладки с неизменяемыми черновиками,
находит только прежний SHA-закреплённый `Exact Token Reply`, открывает одну
временную вкладку того же chat UUID/проекта, снимает два native Playwright
AX/DOM bracket и закрывает её. Канонический redirect с тем же chat UUID и
project slug разрешён внутри приватного процесса; смена проекта/UUID/домена,
несогласованные DOM и ошибки AX → HOLD. Ни raw текста, URL,
секретов и editor drafts, ни ложной атрибуции GPT/TaskInbox ACK в логах.
9 новых offline-тестов проверяют строгий JSON-контракт, отказ на подмену,
redirect и отсутствие отправки. Полный regression **1672 OK (4 skipped) /
70.841s**, Python compile, public-source/workflow-boundaries и diff-check PASS.
До первого owner Netcup run не было live результатов;
последовавшая первая попытка закончилась pre-CDP HOLD, см. запись выше.
Никакого нового Send, production deploy или SQLite изменений.
WEB-18 `[ ] PARTIAL`; последний известный production `0.3.11a0`, rollback
release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 native Playwright accessibility correlation, 22.11.2026 — SOURCE ONLY.**
После `ec4aa055` добавлен `chatgpt_web_temporal_ax.py`:
`capture_temporal_ax_bracket` на уже выделенной Playwright Page выполняет
hash-only DOM snapshot → `locator('main').aria_snapshot(timeout=1500)` →
повторный hash-only DOM snapshot; совпадение scope/document/history/composer/
Stop проверяется, различие/неполная страница/невалидный AX → HOLD.
AX raw текст находится только в памяти приватного процесса до локального
SHA-256; наружу выводятся SHA и восемь ограниченных счётчиков стандартных
AX-ролей, не имена/тексты сообщений. `UnattributedAXMonitor` требует
одновременно стабильного нового DOM `p/li` tail и изменившегося/устоявшегося
AX snapshot после Stop→idle. **`OBSERVED/UNATTRIBUTED_AX_AND_LEAF_CHANGE`
остаётся слабым фактом изменения двух представлений одного DOM, а не
автором/полным сообщением, GPT ACK или `GO`.**
Playwright API проверен по официальной документации, девять синтетических
unit кейсов PASS; локальный Chromium integration test в этом executor
пропущен: socket `Operation not permitted`, обхода не было. Полный локальный
regression **1663 OK (4 skipped) / 72.323s**, compileall,
workflow-boundary и diff-check PASS.
**CI correction:** исходный run
[#45048064306](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45048064306)
показал Linux 3.11/3.12/3.13 FAIL исключительно из-за
`ModuleNotFoundError: playwright` в дополнительном Chromium-тесте:
core CI умышленно не устанавливает optional `[web]` extra. Тест теперь
делает `SkipTest` **только** если optional `playwright` отсутствует;
это отдельно проверено под `python -S` и обычным Python (10 OK,
1 skipped в обоих случаях). Исправление не касается runtime коррелятора.
Нет Netcup
live, Send, автоматического повтора, рабочих SQLite/production/draft изменений,
платных API. Следующий gate: source-pinned owner-admin **read-only** на том же
pinned Netcup conversation. WEB-18 `[ ] PARTIAL`, production `0.3.11a0`,
rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 temporal pivot + browser open-source review, 22.11.2026 — SOURCE ONLY.**
После live `h4.sr-only` без узнаваемых меток автора прекращаем серию
лексических DOM-probe. В `chatgpt_web_temporal_delta.py` добавлен read-only
снимок упорядоченных видимых `p/li`-листьев внутри `main`: браузер отдаёт
только SHA-256 позиции/содержимого, длину, SHA документа, редактор и Stop,
без raw сообщений/URL/HTML. `UnattributedDeltaMonitor` сверяет pinned URL/
document, strict time/revision, неизменный исторический префикс, новый
tail, цикл Stop visible→gone, очищенный редактор и 500–5000 мс стабильности.
История/маршрут/stream drift, quoted/nested/hidden leaves и timeout → HOLD.
**`OBSERVED/UNATTRIBUTED_STABLE_APPEND` — только изменение UI, не
message/assistant proof, не GPT ACK и не `TECH_GO`.** Nodes имеют
`kind=unattributed`, `boundary_proven=false`; строгий коррелятор их отвергает.

Параллельно заново проверены первичные GitHub-источники Playwright MCP,
browser-use, Stagehand, Crawl4AI; результат в
`docs/WEB18_BROWSER_TECH_REVIEW.md`. **Выбор:** интегрировать родные
read-only Playwright accessibility snapshots и DOM change observation
в существующий Python CDPBrowserPort после отдельного source-only
контракта/негативных тестов. Новый MCP/LLM/cloud-сервис пока избыточен;
никакой инструмент сам по себе не подтверждает авторство и idempotent Send.
Нет нового live Send, browser attachment, TaskInbox ACK, paid API, Netcup
deploy и изменения рабочей SQLite. Следующий WEB-18: ограниченный pinned
read-only owner-admin gate этого наблюдателя, затем независимая проверка
авторства и journal integration. WEB-18 `[ ] PARTIAL`; production `0.3.11a0`,
rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 live speaker-heading metadata, 22.11.2026 — READ-ONLY SUCCESS / HOLD.**
Однократный owner-admin
[#45042997056](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45042997056)
по immutable source `62d1055e03276503e947bebd7e5ff611f2684c22` и отдельному
request `bb6dbe757c2075855f6875e49c75f30b25281493` завершился SUCCESS;
`OWNER_ADMIN_TESTS_PASS`. На том же exact pinned ChatGPT conversation:
**оба extra heading — `h4`, `sr_only`**, по одному в каждой `div`-ветви,
но `prompt_heading_speaker=unrecognized`,
`reply_heading_speaker=unrecognized`. То есть **строго известных exact
en/ru/uk speaker labels не нашли**, а не отсутствие ответного сообщения.
Raw текст/HTML/атрибуты не экспортировались. Прежний role matcher также
`NO_TURN`, `prompt/reply_accessible_label=none/none`,
`semantic_label_pair=false`, `region_exclusive_candidate=false`/
`EXTRA_VISIBLE_TEXT`, `boundary_reason=TOPOLOGY_ONLY`,
`boundary_proven=false`, `message_pair_verified=false`, `PINNED_ACK_HOLD`.
Пин того же chat и URL стабилен, disposable вкладка закрыта, две исходные
вкладки/URL/черновики сохранены, `browser_send=false`, production
`0.3.11a0` и рабочая SQLite v14 не менялись. Request CI
[#45042997095](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45042997095):
Ubuntu 3.11/3.12/3.13 + wheel PASS, общий Windows CI-WIN-001 FAIL;
source full regression **1646 OK (3 skipped)**.
**Следующий WEB-18:** исследовать в source-only ограниченные варианты
доступного speaker heading (только whitelisted структурные/лексические
enum без raw содержимого), с негативными тестами и ограниченным live
read-only gate; **или** применить независимое proof полного message
container, если семантических меток объективно нет. По одному h4/sr-only
не признавать роль, TaskInbox ACK, TECH_GO/POLICY_GO/INTEGRATION_GO,
никаких auto Send. WEB-18 `[ ] PARTIAL`; rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 bounded speaker-heading metadata, 22.11.2026 — SOURCE ONLY.**
Новая диагностика в `BOUNDARY_PROBE_JS` рассматривает лишь по одному
единственному дополнительному видимому heading text-node в каждой
обособленной ветви известного prompt/ACK. Отдаёт только fixed enum
`prompt/reply_heading_level` (`h1…h6`/`none`/`ambiguous`),
`prompt/reply_heading_presentation` (`visible`/`sr_only`/`aria_hidden`/
`none`/`ambiguous`) и `prompt/reply_heading_speaker` (`user`/`assistant`/
`unrecognized`/`suppressed`/`none`/`ambiguous`). Сам текст заголовка,
классы, aria-значения, URL, HTML/DOM и secret не экспортируются;
проверяются только точные ранее известные английские/русские/украинские
фразы внутри браузера (лимит 160 символов). При extra nodes ≠1,
unknown/quote/nested/duplicate/hidden, UI drift или redirect →
санитарный HOLD. Child и parent требуют согласованных enum и состояния.
Даже точные `user/assistant` heading hints **не** повышают `boundary_proven`,
`message_pair_verified`, TaskInbox ACK и не разрешают новый Send. Тесты
включают heading-level, sr-only/aria-hidden, swapped, fake/unknown,
quote, nested, duplicate, hidden и malicious metadata.
**5 новых unit tests; полный regression 1646 OK (3 skipped) / 69.884s**,
Python compileall, Node syntax, public-source, workflow-boundary и
`git diff --check` PASS. Следующий
отдельный шаг — source-pinned owner-admin read-only Netcup на том же
известном project chat, без касания исходных drafts, production `0.3.11a0`,
SQLite v14; rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18 `[ ] PARTIAL`.

**WEB-18 live extra-visible-text categories, 22.11.2026 — READ-ONLY SUCCESS / HOLD.**
Один owner-admin
[#45041942147](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45041942147)
по immutable source `8b6354bcb921df87d2b16267cef26fa83cf39f5b`
и owner request `3882f5abf2d3b400b5a018641b400fe32d884c38` завершился SUCCESS;
`OWNER_ADMIN_TESTS_PASS`. В реальном pinned ChatGPT UI extra-visible-text
теперь локализован: **`prompt_extra_text_kind=heading`,
`reply_extra_text_kind=heading`, `prompt_extra_text_nodes=1`,
`reply_extra_text_nodes=1`**. В обеих отдельных `div`-ветвях один
дополнительный видимый заголовок; его текст, свойства и HTML **не
публиковались**. Это не подтверждает user/assistant — текущий строгий
`h4/h5/h6.sr-only` exact-label matcher вернул `none/none`,
`semantic_label_pair=false`. Прежняя LCA `div` с двумя `div`-ветвями,
depth=9/9, `boundary_reason=TOPOLOGY_ONLY`,
`region_exclusive_candidate=false`/`EXTRA_VISIBLE_TEXT`,
`role_match_reason=NO_TURN`, `boundary_proven=false`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Same-chat/URL stable,
временная вкладка закрыта, две исходные вкладки и оба черновика/URL
сохранены, `browser_send=false`, production `0.3.11a0`/task SQLite v14
не менялись. Request CI
[#45041942299](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45041942299):
Linux 3.11/3.12/3.13 + wheel PASS, Windows общий CI-WIN-001 FAIL;
source full regression **1641 OK (3 skipped)**.
**Следующий WEB-18:** один source-only ограниченный классификатор именно
этих двух headings (только уровень `h1…h6`, hidden/sr-only и exact known
speaker-label enum без raw текста), с негативными тестами на подмену,
цитаты, дубли и вложенные заголовки; затем отдельный pinned read-only gate.
Даже true speaker hint не даёт independent full-message/author proof и не
разрешает TaskInbox ACK/auto Send. WEB-18 `[ ] PARTIAL`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 bounded extra-visible-text categories, 22.11.2026 — SOURCE ONLY.**
В том же read-only `BOUNDARY_PROBE_JS` улучшена диагностика причины
`EXTRA_VISIBLE_TEXT`: отдельно для каждой из двух эксклюзивных ветвей
выводятся лишь `prompt/reply_extra_text_kind` из фиксированного набора
`none/button/link/heading/tooltip/status/paragraph/other/mixed` и
`prompt/reply_extra_text_nodes` (целое 0–99). Категория определяется
только по whitelisted DOM-предкам **внутри** текущей ветви; текст узлов,
метки, HTML, классы, URL и атрибуты наружу не выходят. При любой иной
`region_candidate_reason`, превышении пределов (256 nodes на ветвь,
4096 символов на node, максимум 99 extras), ошибке или redirect
значения обнуляются и остаётся HOLD. Positive категория — только
диагностика, **не** доказательство автора или whole-message boundary.
Добавлены отрицательные synthetic тесты типов кнопок/ссылок/heading/
tooltip/status/paragraph/mixed, чужого текста, hidden-node и forged
metadata; parser принимает только точную схему и согласованные count/enum.
**4 новых unit tests, полный regression 1641 OK (3 skipped) / 68.594s**;
Python `compileall`, Node syntax, public-source, workflow-boundary и
`git diff --check` PASS.
Следующий шаг — единственная source-pinned read-only проверка того же
разговора на Netcup; без новых Send, без переключения браузера/контроллера,
без записи в рабочую SQLite или production. WEB-18 `[ ] PARTIAL`,
production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 live region-exclusivity falsification, 22.11.2026 — READ-ONLY SUCCESS / HOLD.**
Однократный source-pinned owner-admin
[#45040991809](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45040991809)
по source `f19793d97006231bf05f6eeb8402802019f4c154` и отдельному request
`eb0cc38f473be9a36706856fc409305f60357cf0` завершился SUCCESS,
`OWNER_ADMIN_TESTS_PASS`. В том же ChatGPT разговоре и URL:
`boundary_safely_observed=true`, две `div`-ветви одного `div`, ровно два
прямых ребёнка, depth=9/9. Однако **`region_exclusive_candidate=false`,
`region_candidate_reason=EXTRA_VISIBLE_TEXT`**: хотя известные prompt и
ACK отделены структурно, хотя бы в одной ветви найден посторонний видимый
текстовый узел. Его содержимое не читалось наружу и не записывалось;
это не доказательство второго сообщения или его отсутствия. `sr-only`
меток автора по-прежнему `none/none`, `semantic_label_pair=false`,
`TOPOLOGY_ONLY`/`NO_TURN`, `boundary_proven=false`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Same-chat и URL стабильны;
временная вкладка закрыта, оба оригинальных URL, вкладки и черновики
сохранены, `browser_send=false`, production `0.3.11a0`/SQLite v14
неизменны. Request CI
[#45040991680](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45040991680):
Ubuntu 3.11/3.12/3.13 и wheel PASS, Windows общий FAIL (`CI-WIN-001`).
Source full regression **1637 OK (3 skipped)**. **Следующий WEB-18:**
отдельный source-only анализ причин extra visible leaf **категориями без
сырых текстов**, вместе с контрпримерами toolbar/quote/nested/двух div,
либо независимое доказательство message identity; до него никаких
`boundary_proven`, `ACK`, `TECH_GO`, повторного Send или CDP production.
Rollback действующего release:
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18 `[ ] PARTIAL`.

**WEB-18 region-exclusivity falsification, 22.11.2026 — SOURCE ONLY.**
В том же read-only `BOUNDARY_PROBE_JS` добавлен необходимый, **не
достаточный** gate для полноты отдельных DOM-ветвей: общий предок не `main`,
ровно два непосредственных ребёнка, сами ветви не `p/span/li`, в ветвях
нет вложенных цитат/редакторов, более одного `turn/author`-маркера,
посторонних видимых текстовых узлов; лимиты 256 text nodes и 4096 символов
на узел. Вывод только `region_exclusive_candidate` и фиксированный enum
`region_candidate_reason`, без текстов/HTML/атрибутов. Даже `true` **не
доказывает сообщение и его автора**: два отдельных `div` одного сообщения
могут дать candidate. `boundary_proven=false`, `message_pair_verified=false`,
`PINNED_ACK_HOLD` сохраняются. Новые synthetic/negative тесты покрывают
quote/nested/toolbar/sibling/scan limit и этот контрпример; child и parent
проверяют точные поля и не позволяют повысить ACK.
**5 новых unit tests, полный regression 1637 OK (3 skipped) / 67.446s**;
`compileall`, public-source scan, workflow boundaries и `git diff --check` PASS.
Следующий шаг WEB-18 —
отдельная source-pinned read-only проверка на том же Netcup UI, только если
владелец продолжит; не повторять Send, не менять рабочие вкладки/SQLite/
production `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18 `[ ] PARTIAL`.

**WEB-18 live semantic-label probe, 22.11.2026 — READ-ONLY SUCCESS / HOLD.**
Однократный owner-admin [#45039470491](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45039470491)
по source `ee916cd89cd3a595c5dc17a6a5a2036231b42fb2` и request
`63b800808db18d1723ae66473c71f284c357dace` завершился SUCCESS;
`OWNER_ADMIN_TESTS_PASS`. Реальный pinned ChatGPT UI: два разных
`div`-ответвления одного `div` (`common_child_count=2`, depth=9/9),
но `prompt_accessible_label=none`, `reply_accessible_label=none`,
`semantic_label_pair=false`. `boundary_reason=TOPOLOGY_ONLY`,
`boundary_proven=false`, `role_match_reason=NO_TURN`,
`message_pair_verified=false`, `PINNED_ACK_HOLD`. Это не отсутствие ответа:
точные ранее известные текстовые узлы и топология наблюдаемы, но полноценный
контейнер сообщения и авторство независимо не доказаны.
Тот же chat и URL стабильны, временная вкладка закрыта, обе исходные
вкладки, URL и черновики сохранены, `browser_send=false`, Netcup production
`0.3.11a0` и task SQLite v14 не менялись. CI request
[#45039470493](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45039470493):
Ubuntu 3.11/3.12/3.13 и wheel PASS, общий Windows FAIL (`CI-WIN-001`).
Локальный full regression этого исходника: **1632 OK (3 skipped)**.
**Следующий WEB-18:** только source-only, fail-closed исследование
полного message container с негативными случаями quote/nested/toolbar;
не повышать `boundary_proven`, `ACK`, `TECH_GO` и не делать новый Send.
Rollback действующего release:
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18 `[ ] PARTIAL`.

**WEB-18 accessibility semantic-label hypothesis, SOURCE ONLY, 22.11.2026.**
В том же strict topology `BOUNDARY_PROBE_JS` добавлена внутренняя проверка
ограниченного числа `h4/h5/h6.sr-only` с точными известными accessibility
заголовками (en/ru/uk); наружу возвращаются только `user/assistant/none/
ambiguous` и bool `semantic_label_pair`. Quote/code, visible headings,
неизвестные/дублирующиеся подсказки не проходят. Ни сырой heading, ни
другие тексты/DOM-атрибуты не экспортируются. **Даже пара user/assistant
не даёт `boundary_proven` или `message_pair_verified`**: это независимая
семантическая подсказка, ещё не испытанная на живом UI. 6 новых
offline negative tests PASS, полный regression **1632 OK (3 skipped) / 63.777s**.
Следующий отдельный шаг — source-pinned owner-admin read-only на Netcup,
Send запрещён; active `0.3.11a0`, rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочую SQLite не трогать.

**WEB-18 live boundary topology, 22.11.2026 — READ-ONLY SUCCESS / ROLE HOLD.**
Однократная owner-admin проверка [#45038172111](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45038172111)
закончилась SUCCESS для закреплённых source `717bd048ec0fda39a2ec8f2a0f8b1408b20b0110`,
request `031574dc2148ef5917c7bced4dc253721dd9d580`. Реальный ChatGPT UI:
`boundary_safely_observed=true`, `branches_separate=true`, LCA `div`,
`common_child_count=2`, ветви `div/div`, обе depth=9; *только*
`boundary_reason=TOPOLOGY_ONLY`, `boundary_proven=false`.
`role_match_reason=NO_TURN`, `message_pair_verified=false`, статус
`PINNED_ACK_HOLD`. Пин того же чата и стабильность URL подтверждены;
временная вкладка закрыта, 2 исходные вкладки, оба черновика/URL сохранены,
`browser_send=false`, production `0.3.11a0` и SQLite не менялись.
Linux 3.11/3.12/3.13 + wheel на request CI [#45038172130](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45038172130)
PASS, Windows общая совместимость FAIL (`CI-WIN-001`). Следующий WEB-18:
создать **независимый контракт границ полного message container** по
реальной двухветвевой структуре, с негативными тестами quote/nested/toolbar,
только потом подключать `TemporalJournaledCycle` к CDP. Без независимой
проверки не ставить `boundary_proven`, роль assistant или TaskInbox ACK.
Откат действующего release: `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**WEB-18 live-boundary topology source gate, 22.11.2026.**
`ops/admin-scripts/web18_pinned_ack_readonly.py` получил `BOUNDARY_PROBE_JS`:
в уже закреплённом read-only тестовом разговоре вычисляются только
обезличенные глубины двух уникальных ветвей DOM, тип их общего предка и
ограниченное число его детей; quote/hidden/duplicate, изменения URL или
неожиданные поля → HOLD. **Даже раздельные ветви — только `TOPOLOGY_ONLY`,
`boundary_proven=false`, никакого `assistant`/ACK доказательства.**
7 новых synthetic tests, включая сценарий двух абзацев *одного* сообщения,
malformed metadata и redirect → PASS; полный regression
**1626 OK (3 skipped) / 64.444s**. Новый Send/Netcup core/SQLite не менялись;
`0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Следующий шаг в WEB-18 — однократная read-only проверка именно этого
диагностического кода на Netcup через vetted owner-admin; только затем
решить, существует ли независимое доказательство целого message container.

**Текущий шаг WEB-18, 22.11.2026 — source-only crash/race hardening.**
В `chatgpt_web_temporal_journal.py` добавлена защита от использования
SQLite journal FD после `fork`, повторная проверка owner/0700/0600,
прикреплённого inode и schema version на каждом доступе. Добавлено
**7 offline unittest**: fork inherited-FD, отдельный процесс и flock,
permissions после открытия, замена файла, schema drift, перебор
**512 трёхшаговых событий** с проверкой sticky HOLD, отсутствия ACK и
невозможности повторной попытки после reopening. Целевые tests PASS;
общий регресс **1619 OK (3 skipped) / 64.928s**. Никакого браузерного Send,
Netcup/TaskInbox/SQLite production deploy. Active `0.3.11a0`, rollback
release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. WEB-18
`[ ] PARTIAL`, следующие необходимые доказательства: independent real-DOM
message boundaries и `POLICY_GO`, не ещё один live Send.

**Следующий source-only шаг WEB-18, 22.11.2026 — journaled temporal cycle.**
`ai_agent_engine/chatgpt_web_temporal_cycle.py` объединяет trusted
`TemporalDOMScope` с task/project, hash-only DOM capture, коррелятор и
приватный SQLite-журнал: `ARMED → UNKNOWN_SEND` до какого-либо внешнего
клика, затем synthetic observations → `CANDIDATE` (никогда не ACK) или
sticky `HOLD`. Нет браузерного click/callback, live transport и TaskInbox
bridge. **14 новых offline tests PASS**, включая restart UNKNOWN_SEND,
сохранённый HOLD на DOM/route drift и запрет повторной отправки; общий
регресс **1612 OK (3 skipped)**. GitHub CI предыдущего коммита
`bafd189`: Ubuntu 3.11/3.12/3.13 и wheel SUCCESS, общий Windows FAIL на
оффлайн unittest (ранее известный POSIX CI-WIN-001). Production по-прежнему
`0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Следующий WEB-18 — независимое доказательство real DOM boundary и
юридически допустимого provider access; `TECH_GO/POLICY_GO/INTEGRATION_GO`
не проставлены.

**Текущий шаг, 22.11.2026 — WEB-18 durable pre-click journal, SOURCE ONLY.**
`ai_agent_engine/chatgpt_web_temporal_journal.py` хранит scoped попытку в
отдельной приватной SQLite (0700 каталог / 0600 файл, Linux flock,
`synchronous=FULL`, owner/inode/schema/integrity check), без prompt/response
текстов и секретов. Однократный переход `ARMED → UNKNOWN_SEND` фиксируется
**до возможного клика**; ошибка клика/краш не приводит к retry; `CANDIDATE`
никогда не считается provider ACK, `HOLD` не снимается. В
`tests/test_chatgpt_web_web18_temporal_journal.py` — 13 offline тестов,
включая настоящий `os._exit(37)` и повторный процесс: PASS; общий regression
**1598 OK (3 skipped) / 61.774s**. Нет вызова CDP/Send/Netcup/TaskInbox, изменений
production `0.3.11a0`, task SQLite v14, вкладок и черновиков. Live rollback
release: `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Следующий открытый шаг всё ещё WEB-18: доказать реальные message boundaries,
получить независимый `POLICY_GO` и только затем отдельно решать live gate;
`TECH_GO/POLICY_GO/INTEGRATION_GO` отсутствуют, WEB-18 `[ ] PARTIAL`.

## Источник и результат

- Источник истины `vl-ktk/ai-agent-engine`, ветка `main`. Задача владельца: WEB-18; не трогать чужие части, рабочую SQLite и production controller, не отправлять новые ChatGPT сообщения, не читать/копировать browser credentials.
- Netcup production **не переключён**: `0.3.11a0`, `current -> releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` — id для отката. `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` были активны на последней live-проверке; task SQLite не менялась.
- **Снятие двухчасового таймера фактически подтверждено**: [owner-admin #44940141535](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44940141535) SUCCESS, `WEB18_UNLIMITED_GUI`: Xorg, Openbox, Chromium активны; `RuntimeMaxUSec=infinity` у каждого, `Restart=always`, CDP только loopback и вкладка ChatGPT присутствует. Единый приватный авторизованный Chromium-профиль остался на месте, Send не выполнялся. Ревизия GUI `web18-unlimited-gui-v1`, source commit `f364276c09b380b032b0760754e5b7f182e5c3e9`, request commit `6dee46377eb252345911c7f0b7277ad7505cb6f1`.
- Три работающие transient units: `aeweb18-unlimited-48d59141-{xorg,openbox,chromium}.service`. Для отката самого GUI останавливать **только эти три**; production release не трогать. Исходные `RuntimeMaxSec=7200` завершились по времени [#44929507696](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44929507696).
- Причина прежних отказов — owner-admin `umask(0o077)` и отсутствие `chmod(0o755)` у root-owned родительского runtime; X11 был доступен root, но недоступен ae-runtime. Исправлено без ослабления cookie `Xauthority` (0600) и пользовательского runtime (0700). Полная локальная проверка GUI-правки: **1408 тестов OK (3 skipped)**, GitHub Actions source/test checks PASS.

## Автозапуск и следующий шаг

- **Автозапуск установлен и включён**: [owner-admin #44941453930](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44941453930) SUCCESS, `WEB18_BOOT_AUTOSTART`: `ae-web18-gui-autostart.service` enabled for next boot, **not started now**. Исходники из точного GitHub SHA скопированы в `/usr/local/lib/ai-agent-engine-web18-boot/`, unit создан с `RuntimeMaxSec=infinity`. Текущие GUI units, приватный профиль и CDP остались активны. Ревизия `web18-autostart-v1`, source commit `80cce70d38120d7b7c90f8ef664dd7c8147fdf89`, request `bc3b85a16605d293556b9d800751f7e096f12a89`. Локальный regression **1415 OK (3 skipped)**, GitHub workflow полный PASS.
- **Не делали фактический reboot:** автозапуск включён, но холодный старт пока не подтверждён. VPS не перезагружать только ради теста: production controller должен оставаться активным. Для отката включения использовать `systemctl disable ae-web18-gui-autostart.service` и удалить только его сверенный unit/source; работающий GUI не трогать.
- **Независимый read-only [#44941910003](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44941910003) SUCCESS**: `unit_enabled_for_reboot=true`, `unit_revision_and_infinite_runtime=true`, `unit_contains_valid_boot_identity=true`, `pinned_source_files_match=true`, `original_unlimited_gui_healthy=true`; `unit_active_before_first_boot=false` ожидаемо. GitHub regression **1417 OK (3 skipped)**. Нет фактического reboot.
- **Отдельная CDP-версия `0.3.42a0` staged inactive на Netcup**: owner-admin [#44942502507](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44942502507) SUCCESS, `WEB18_STAGE_CDP`, исходный SHA `64d40a7980373e6fc815900319af4b2ff3855f4c`, wheel SHA256 `825d5f72579019c8d4f0802f24d83b943fcaa3ff23708f283f1cf6a73cfb7d52`, `unprivileged_cdp_import=true`, task SQLite schema `14`. Активный `current` остаётся `0.3.11a0`, release и службы не переключались; ChatGPT Send не было. Источник stage request `78f965454ba72321b9f22ab1859bf43e4eac5fed`.
- **Read-only проверка staged [#44943191479](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44943191479) завершена**: `WEB18_STAGED_CDP_PROBE=STAGED_CDP_HOLD`, `adapter_import=true`, `playwright_available=false`, `cdp_attached=false`; production, GUI, private profile и Send не затронуты. Причина — immutable stage установлена `--no-deps`, optional Playwright не включён. Тесты на этом этапе **1420 OK (3 skipped)**.
- **Установлен отдельный Playwright runtime**: [owner-admin #44944188827](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44944188827) SUCCESS, `WEB18_ISOLATED_PLAYWRIGHT=ISOLATED_CDP_ATTACHED_READONLY`. От `ae-runtime` успешно `connect_over_cdp` к работающему Chromium, ровно один context; `playwright 1.65.2`, `greenlet 3.5.6`, точные wheel SHA-256 подтверждены. Путь `/opt/ai-agent-engine/web18-web-runtimes/cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d`, source commit `cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d`, request commit `13b8d7e00725bb9981e4c33f80c1677a4edc57e3`. GitHub CI: **1426 OK (3 skipped)**. Старый stage `64d40a...` и production не переключены, не отправляли ChatGPT Send.
- **Live adapter read-only [#44944808040](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44944808040) SUCCESS (скрипт), `ADAPTER_READONLY_HOLD` (адаптер)**: один Chromium context, `page_count=1`, **`owner_conversation_count=0`**, поэтому адаптер не создавали и `_composer` не вызывали; это не сбой Playwright. Никаких Send/навигации/чтения разговора. Source `5bd706dd954f4e350afd217d5b3a56b05f3b4708`, request `1ed60421706bf57732d44444e0c40f5253a95c49`, CI **1430 OK (3 skipped)**.
- **Route diagnosis [#44945334321](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44945334321) SUCCESS**: `WEB18_LIVE_TAB_ROUTE`, одна вкладка `chatgpt_home`, не проектная и без chat ID, без query/fragment. Это доказанная причина `ADAPTER_READONLY_HOLD`; CDP работает, но ожидаемой переписки в Chromium сейчас нет. Source `bf4ddd387013bf215362623f4bacebf3c32ecc31`, request `6574def5b37b4e4c231804c73c0d2bd3b9a2f3b9`, GitHub CI **1434 OK (3 skipped)**. Никаких Send/навигации/чтения чата, production нетронут.
- **Owner project tab open [#44945842069](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44945842069) SUCCESS**: `PROJECT_TAB_READY_NO_SEND`, login UI preflight passed (home editor + owner-sidebar link), создана ровно одна **дополнительная** вкладка конкретного owner project, editor на ней доступен. Исходная главная вкладка сохранена. `browser_send=false`, production/SQLite/controller нетронуты. Source `817e0855d4289f3806a4d711339b510cf8ccf0f9`, request `3262d0e7a9d64e177488e9542d32a5da81b18dde`, GitHub CI **1437 OK (3 skipped)**.
- **Real adapter read-only [#44946509669](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44946509669) SUCCESS**: `PROJECT_ADAPTER_EDITOR_RECOGNIZED`, ровно 1 Chromium context, 2 вкладки (главная и проект), `CDPBrowserPort` создан, `_composer` успешно находит единственный редактор проекта, `model_control_count=1`; page opener преднамеренно заблокирован. `model_and_effort_verified=false`, `conversation_pin_verified=false`, Send не было. Production и SQLite нетронуты. Source `e373371aa3b5abfefdabe0e063d06c957b9b7203`, request `b2a7938f6acf0e4cc42a3fcacfde7b5c370fc5f3`, GitHub CI **1441 OK (3 skipped)**.
- **Model UI read-only [#44947144466](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44947144466) SUCCESS**: `VISIBLE_MODEL_CONTROL_FOUND`, active project `model_count=1`, модельная кнопка `Instant`, `model_aria="Select ChatGPT model"`, `model_testid=null`; `effort_count=1` с **теми же** label и aria, возможно это один и тот же DOM-элемент, а НЕ самостоятельный effort control. Пустой редактор (`editor_count=1`, `message_count=0`); `project_link_count=11` (неуникален); `effort_selected_verified=false`, `conversation_pinned=false`. Source `9b4779d9bbbb037824b8db264413f1b5ca27238d`, request `7ea1298fa591c2b68618df8306f2ef3539279be5`, CI **1445 OK (3 skipped)**; Send/навигации/production change не было.
- **Следующая DOM identity read-only проверка НЕ выполнена:** source `f938d107154de923af602bbd533d3c3f06752bc8` опубликован, owner request `cab1ede914c83fd77f198a87356714a4a28550b3`, но [Actions #44947614247](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44947614247) **CANCELLED** через 25 минут в предварительном `python3 -m unittest discover -s tests -q` после прохода public-source/workflow-boundaries/compile/pip. `Prepare immutable source` и `SSH/Netcup` пропущены; никаких новых live результатов нет. Предыдущий [#44947144466](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44947144466) прошёл **1445 CI тестов за 62 с**, а повторный локальный полный прогон 21.11.2026 прошёл **1445 за 58 с, 3 skipped**. Непроверенная гипотеза: нестабильное зависание CI test; конкретный тест неизвестен. Следующий источник добавляет bounded verbose CI diagnostics (`-q -v` + `timeout 300s`) с неизменными pre-SSH security checks. После PASS — новый owner request на ту же DOM identity read-only проверку.
- **DOM identity live probe ВЫПОЛНЕН [#44950507107](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44950507107) SUCCESS**: source `8cddd6942c06f548a6b61ccdc926a111efb2f5b4`, request `81b42d68fdf9a930eca7b393dfd3e2bd3e36a3f5`, **1445 CI tests за 63 с, OK**. `model_is_effort_candidate=true`, `distinct_effort_count=0`, `model_count=1`, `effort_count=1`, обе UI-метки `Instant`, `editor_count=1`, `conversation_pinned=false`. Доказано: *одна и та же DOM-кнопка*, а не два независимых подтверждения model/effort. Владелецский проект открыт, Send/навигации не было. Production, SQLite/controller без изменений. Previous CI hang в этом повторе не воспроизвёлся; конкретная причина #44947614247 остаётся неизвестна. GitHub workflow теперь выводит название каждого теста, `timeout 300s` перед любым SSH.
- **Текущая правка к публикации — fail-closed CDP evidence**: `CDPBrowserPort._assert_page` перед потенциальным заполнением/Send сравнивает DOM identity модели и effort через Playwright ElementHandle; одинаковый элемент отклоняется `WRONG_MODEL`, недоступная атрибуция — `UI_DRIFT`. `CDPBrowserConfig` отвергает равные selectors; mock regression покрывает разные селекторы, указывающие на один DOM-элемент, и невозможность получить ElementHandle. Это source/test guard, а **не** доказательство model/effort или live интеграции. Следующий шаг: отдельный owner-approved ограниченный UI inventory единого ChatGPT picker без выбора опции, создания чата и Send; потом выбрать поддерживаемую модель доказательства и pin проекта/разговора. Официальные заметки OpenAI от 10.06.2026 описывают единый picker `Instant/Medium/High`, поэтому отсутствующий независимый effort control сам по себе не UI bug.
- **Guard опубликован в GitHub source `9f88c355fcc290396f5fc8b2c689f6d0f4bf874e`**, пока **не установлен на Netcup**. Локально **1447 тестов OK (3 skipped)**, compileall/public-source/workflow-boundaries/diff PASS. [CI #44951813926](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44951813926): wheel и Linux Python 3.11/3.12/3.13 **PASS**; Windows Python 3.12 **FAIL**, ранее открытый `CI-WIN-001` (4 failures / 57 errors, POSIX-only dependencies; оба новых alias-guard теста Windows PASS). Не объявлять всю CI matrix зелёной. Точка возобновления: безопасный read-only UI picker inventory; не применять старый stage к production, не отправлять повторно тестовый prompt. Live `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite v14 по последней live-проверке без изменения.
- **Готовится ограниченная проверка единого UI picker:** `ops/admin-scripts/web18_picker_menu_readonly.py` использует отдельный уже установленный Playwright 1.65.2 runtime с `ae-runtime` только для одного клика по точной закрытой кнопке `Select ChatGPT model`, чтения **строго whitelisted** режимов и `Escape`. Только существующая проектная вкладка, пустой редактор, без выбора режима, chat content, Send, navigation, profile/secret reads. При неоднозначном UI — `PICKER_HOLD`. В `tests/test_web18_picker_menu_readonly.py` проверены один разрешённый клик, Escape, неразрешённая/занятая UI блокируется. Результат настоящего Netcup ещё не получен; до серверной проверки не объявлять picker ready, `model/effort pin` и `WEB-18` остаются HOLD.
- **Первый picker owner-admin [#44952637931](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44952637931) SUCCESS / скрипт `PICKER_HOLD`**: source `2efd2b5961c30814c6487e9b9d707dc595937315`, request `1d947be7a8c89f6197d3e916e7ebfa723435d90f`, CI **1452 теста OK за 48.5 с**. CDP: один context, две вкладки, но `project_tab_count=0`, `trigger_clicked=false`, `escape_sent=false`, `browser_send=false`. Причина — чрезмерно узкий route guard `len(parts)==3`; предыдущий live route classifier разрешает owner project subpaths. Исправление сохраняет exact owner project ID, origin, запрет query/fragment и `/c/`, разрешая иной project subview path. Добавлен mock-test subroute vs foreign/conversation. Повторный Netcup UI результат ещё не подтверждён, production и SQLite не менялись.
- **Второй picker owner-admin [#44953163838](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44953163838) SUCCESS / скрипт `PICKER_HOLD`**: source `4d7b3ad479c14af0ba12222b80be3a95fba8cbd3`, request `068b9e4a401ac371c22a301841e813651a153458`, CI **1453 теста OK за 47.9 с**. Проектная вкладка теперь распознана (`owner_project_tab=true`, `project_tab_count=1`); ровно одна кнопка model (`trigger_closed=true`, `trigger_count=1`), один редактор (`editor_count=1`), но `editor_empty_before=false`. Поэтому **ни одного click, Escape, выбора режима или Send**; URL/label неизменны, production не переключён. Причина непустого `textContent` не определена — может быть draft или placeholder; текст не извлекался.
- **Новая ограниченная диагностика редактора готовится в том же picker-скрипте**: детектировать лишь booleans `textContent`/`innerText` empty, placeholder/empty-state markers, non-placeholder text leaf, direct text node и ограниченное число дочерних узлов. Raw private draft никогда не выводить. До безопасного доказательства пустого редактора меню не открывать. Дальше — интерпретация live metadata и отдельное исправление gating, если это лишь UI placeholder; `WEB-18` по-прежнему `[ ] PARTIAL` и без `model/effort/conversation pin`.
- **Editor structure [#44954041392](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44954041392) SUCCESS / `PICKER_HOLD`**: source `0529eb5a3c84688dae3ad561c0387d1ee42eb2f0`, owner request `a9ce4a4c9f88afd7e0191bb135c210f3e5fc31bf`, CI **1453 теста OK за 62.8 с**. Existing project: `editor_visible_blank=false`, `editor_content_blank=false`, `editor_nonplaceholder_text_leaf=true`, `editor_placeholder_marker=false`, `editor_empty_dom_marker=false`, `editor_child_count=1`; это **видимое содержимое, не placeholder**, но сам текст не читали. `trigger_closed=true`, однако `trigger_clicked=false`, `escape_sent=false`, Send/model selection/navigation не было. Production `0.3.11a0`, working SQLite/controller не изменены.
- **Следующий строго ограниченный шаг:** новый `web18_picker_temporary_tab.py` в уже авторизованном Chromium проверяет ровно две исходные вкладки и наличие draft в исходном проекте, создаёт **одну временную** вкладку фиксированного owner project, требует в ней пустой editor/закрытую модель `Instant`, один раз открывает только picker, считывает whitelisted названия режимов, нажимает Escape и закрывает только временную вкладку в `finally`. Исходные вкладки и черновик не трогает, ни Send, ни выбор режима; любой drift → HOLD. Нет доказательства live результата до отдельного owner-admin. По-прежнему `WEB-18 [ ] PARTIAL`, `POLICY_GO/INTEGRATION_GO` отсутствуют.
- **Live временной вкладки [#44958115718](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44958115718) SUCCESS / `TEMP_PICKER_HOLD`**: source `033251c2e586b732e2d3f32d702e5351ef52ace2`, request `11fbde411f202668195d12b35edd1adfecae6cb3`, GitHub **1460 тестов OK (3 skipped)**. Создана одна временная вкладка, её редактор **не пуст** (`temporary_editor_empty=false`), поэтому picker/Send/model selection не было. Ошибка в cleanup исходника — `page.close(timeout=5000)` не поддерживается Playwright Python; `temporary_closed=false`, `remaining_page_count=3`, `original_tabs_preserved=false`, при этом `original_draft_still_present=true`. Вкладка осталась на Netcup. **Нельзя повторно запускать picker** до отдельного безопасного cleanup.
- **Восстановление ожидает live:** исправлен вызов `page.close(run_before_unload=False)`, добавлен узкий `web18_cleanup_disposable_tab.py` для закрытия только более новой из двух owner-project вкладок при доказанном возрасте документов (разница ≥10 минут), исходном черновике и точно одной главной вкладке; иначе `CLEANUP_HOLD`. Не закрывать и не перезагружать весь Chromium, не менять рабочую SQLite/controller, не отправлять ChatGPT Send. После cleanup получить `before_count=3`, `after_count=2`, `two_original_tabs_preserved=true` и только затем планировать новый шаг WEB-18. При невозможности подтвердить уникальность временной вкладки остановиться и оставить её открытой.
- **Первая cleanup [#44958640876](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44958640876) SUCCESS / `CLEANUP_HOLD`**: source `ec9b666a6ff4d2a3a7c08b2294395b542ff31788`, request `1f97217aecaaca815ad5e9f023e37d2b5c3bc0bf`, **1465 CI тестов OK (3 skipped)**. `before_count=3`, `after_count=3`, `originals_verified=false`, `candidate_closed=false`: Playwright не сохранил предполагаемый порядок вкладок. Ни одна вкладка не закрыта, никакой ChatGPT Send, controller/SQLite/production без изменений. Следующий вариант выбирает две вкладки проекта по URL и различает их только по возрастам документов (разница ≥10 мин, кандидат ≤30 мин), независимо от порядка `context.pages`, проверяет неизменность главной и старой проектной вкладок. Если этот набор условий не выполнен — снова HOLD без закрытия; повторный picker не запускать до cleanup.
- **Live cleanup успешен [#44958994464](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44958994464)**: source `3121a5a8a883d46b6bc7e219a54bb6e7b2ecf818`, request `2d32cf7799436a657958be78980912bc99ead483`, CI **1466 тестов OK (3 skipped)**. `DISPOSABLE_CLOSED_ORIGINALS_PRESERVED`: `before_count=3`, `after_count=2`, `candidate_closed=true`, `two_original_tabs_preserved=true`, `original_draft_before/after` фактически `original_draft_present=true`, `original_draft_after=true`. Ровно одна новая owner-project вкладка закрыта, исходная главная и проектная с черновиком сохранены, модель не выбрана, Send нет. Production `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, controller/SQLite не переключались. Следовательно запрет повторного picker из-за лишней вкладки снят, но исходная проектная вкладка **всё ещё содержит черновик**.
- **Следующий read-only probe:** `web18_home_picker_readonly.py` использует **исходную главную вкладку** только при пустом редакторе и точно одной сохранённой проектной вкладке с непустым черновиком. Один click по закрытой `Instant` кнопке модели, whitelist названий, Escape; проверка URL/числа вкладок и наличия черновика до/после. Никакого создания/закрытия вкладок, проектного клика, текста, Send, смены модели. Любой дрейф → `HOME_PICKER_HOLD`; это ещё не подтверждение `model/effort` или production CDP-адаптера.
- **Live home picker [#44996632180](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44996632180) SUCCESS / `HOME_PICKER_HOLD`**: source `169699dd4edcb276da65578dcdf4053cf33d5bf2`, owner request `39704d0bbc2c89c1c8eae784904c3b74933aeefb`, **1472 CI теста OK (3 skipped)**. Исходных вкладок ровно две и обе сохранены, проектный черновик до/после непустой, **главный editor также непустой** (`home_editor_empty_before=false`), `trigger_unique_closed=false`; поэтому ни click, ни Escape, ни выбора модели/Send. Пока не известно, какой именно признак кнопки изменился в главной вкладке; текст приватного редактора не извлекали. Production `0.3.11a0`, SQLite/controller не переключали.
- **Новая диагностика к проверке:** `web18_model_button_metadata.py` только считывает bounded booleans/counts модели и редактора отдельно на двух исходных вкладках, без клика, ввода, создания/закрытия/навигации. Нужна для отделения непустого editor от реального `trigger` drift; следующий шаг зависит от живого результата. Защищённый проектный черновик не очищать.
- **Модельные кнопки live [#44997682845](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44997682845) SUCCESS / `MODEL_BUTTON_HOLD`**: source `e33e20a3e8141390da068b590b29b990db31061a`, request `a5c56d4c740807548e7c3a70dc4df39e1fc7c48d`, CI **1478 тестов OK (3 skipped)**. Обе исходные вкладки сохранены; редакторы обеих непусты. На каждой одна видимая модельная кнопка с `aria-haspopup`, обе закрыты: проектная имеет label **`Instant`**, главная **не `Instant`**. Число popup=0. Никаких кликов/Send/модельных выборов, raw draft не выводили, production/SQLite/controller без изменений. Поэтому прежний `HOME_PICKER_HOLD` обусловлен как непустым home редактором, так и несоответствием expected label.
- **Следующий ограниченный owner probe:** `web18_project_picker_with_draft.py` проверяет точный live паттерн двух вкладок и закрытого проекта `Instant`, затем **один click только по trigger модели**, считывает лишь whitelist названий режимов, жмёт Escape, проверяет неизменность URLs, количества вкладок, видимого model label, наличие черновиков и форму редактора (длина/число дочерних элементов, без экспорта самих текстов). Никакого выбора пункта, ввода, Send, навигации. При дрейфе — `PROJECT_PICKER_HOLD`. Это пока source и unit tests, не live. Режимы по официальной справке OpenAI для GPT-6: `Instant/Medium/High/Extra High` и `Pro` при наличии плана; реальные варианты надо прочитать из owner UI.
- **Проектный picker live [#44998276200](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44998276200) SUCCESS / `PROJECT_PICKER_HOLD`**: source `c3c8b1df425836d54e1206dec9ec35ce082ed0d2`, request `d860d614b1d6a46c4d628f347898937d3f16e5e3`, **1485 CI тестов OK (3 skipped)**. В существующем проекте trigger `Instant` проверен и **один раз нажат**, popup_count=1, item_count=5, распознанный whitelist `modes=[Instant]`. Никакого выбора пункта или Send, вкладок по-прежнему две и URL сохранены. **Escape не выполнен**: неподдерживаемый keyword `timeout` в вызове Playwright `keyboard.press` вызвал исключение; поля `*_after=false` не доказывают исчезновение черновиков, потому что проверки после Escape не исполнялись. Меню может остаться открытым, НЕ нажимать trigger второй раз. Production `0.3.11a0`, SQLite/controller не переключались.
- **Приоритетный cleanup:** исправлен будущий вызов на `page.keyboard.press("Escape")`, добавлен отдельный `web18_close_project_menu.py`, который при точно двух вкладках и проектном `Instant` проверяет наличие черновиков и состояние popup, отправляет **только Escape** при единственном открытом меню или ничего, если оно уже закрыто. После этого проверяет редакторы, URLs и вкладки. Никаких click/model select/Send. Не продолжать picker, пока не получен live `PROJECT_MENU_CLOSED` или `PROJECT_MENU_ALREADY_CLOSED`.
- **Первый Escape-cleanup live [#44998668619](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44998668619) SUCCESS / `MENU_CLEANUP_HOLD`**: source `692c79201800dd69182d60739e6480254eae8080`, request `e71cc252064aaf5b11109234d456cce85c6857b3`, **1490 CI тестов OK (3 skipped)**. Popup проекта **по-прежнему открыт** (`project_popup_before=1`, `project_popup_after=1`), `instant_button_unique=false`, поэтому Escape не отправлен. Но оба редактора действительно непусты до и после (`home_draft_before/after=true`, `project_draft_before/after=true`), вкладок две и URLs сохранены. Предположительно при открытом popup кнопка меняет label/видимость; причина не установлена. Никакого Send/выбора модели, production/SQLite/controller не менялись.
- **Следующая recovery-правка:** `web18_close_project_menu.py` проверяет **сам открытый popup** на единственный DOM-root и точный whitelisted leaf `Instant`, даже когда trigger при раскрытии изменился. При совпадении и защищённых редакторах отправляет **один Escape без timeout**, затем проверяет закрытие и сохранность черновиков. При отсутствии элемента `Instant` или иной неоднозначности — HOLD без Escape. Отдельные тесты проходят; live ещё не подтверждён.
- **Второй Escape-cleanup [#44999008321](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44999008321) SUCCESS / `PROJECT_MENU_CLOSED`**: source `1ee44411f29d7fb48a987bbe7f510fae04da62b9`, request `52413d8a62b04c638121ab75dd5eb9a37714bacc`, CI **1490 тестов OK (3 skipped)**. `project_popup_before=1`, `popup_has_instant_option=true`, один Escape, `project_popup_after=0`, `instant_label_stable=true`, обе вкладки и URL сохранены, оба редактора содержат черновики до/после. Никакого Send/выбора модели, production `0.3.11a0` / SQLite/controller без изменений.
- **Полный цикл picker [#44999414430](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44999414430) SUCCESS / `PROJECT_PICKER_HOLD` только по распознаванию режимов**: source parent `52413d8a62b04c638121ab75dd5eb9a37714bacc`, request `d965a7e3fc3f7fdada1128819f80662090af7c8e`, **1490 CI тестов OK (3 skipped)**. Один click `Instant`, popup_count=1, item_count=5, Escape=true, popup_closed=true, model_label_stable=true, `project_editor_shape_stable=true`, обе вкладки/URL и оба черновика сохранены. Whitelist leaf-exact распознал только `modes=[Instant]`; **это не значит, что доступен лишь Instant**. Следующий source-only этап — считывать по каждому из 5 пунктов только whitelisted словесные подсказки (`Instant`, `Medium`, `High`, `Pro` и др.), role/checked/submenu, без вывода сырых текстов и без выбора пункта. `model/effort/conversation pin` всё ещё не доказаны, production не переключать.
- **Структура model picker подтверждена на Netcup [#45000201001](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45000201001) SUCCESS / `PROJECT_PICKER_STRUCTURE_INSPECTED`**: отдельно опубликованный source `8a5f0b7ab73995ee70bdfcc6755194df3aad3fb9`, owner request `d853c32a3ab94c3d434463706f3446ede4af95ea`, **1491 CI тест OK (3 skipped)**. Ровно 5 пунктов: `menuitem Instant` (checked=false), `menuitem` (без известных hints), `unknown` (без hints), `menuitemradio GPT-6` (checked=true), `menuitemradio GPT-5.6` (checked=false). По-прежнему точный leaf `modes=[Instant]`, так что **уровень Medium/High не подтверждён**. Один click по проектному закрытому `Instant`, один Escape, popup_closed/model_label_stable/project_editor_shape_stable=true, все вкладки, URL и оба непустых черновика сохранились, model_or_effort_selected=false, browser_send=false. Production `0.3.11a0`, SQLite/controller не переключались. [Справка OpenAI](https://help.openai.com/en/articles/20001354-gpt-6-and-other-models-in-chatgpt) описывает Thinking slider, поэтому модельный `menuitemradio` нельзя считать доказательством effort.
- **Thinking slider подтверждён на Netcup [#45001110607](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45001110607) SUCCESS / `PROJECT_PICKER_EFFORT_STRUCTURE_INSPECTED`**: отдельно опубликованный source `32feae3652da6efd2333b1a3423dbd88c6fe2d8f`, owner request `ee91beeed99a847fb344d625d51d71bc1e8887d8`, **1491 CI тест OK (3 skipped)**. Единственный `role=slider`, horizontal=true, numeric_value_present=true, `effort_hints=[]`; он расположен внутри второго `menuitem`, у которого нет текста. Третий пункт `unknown` без текста/slider; четвёртый `GPT-6` checked=true, пятый `GPT-5.6` checked=false, первый `Instant`. Один click/Escape, оба original URL и draft и количество вкладок до/после идентичны, `browser_send=false`, `model_or_effort_selected=false`, production `0.3.11a0`/SQLite/controller без изменений. **Значение и границы ползунка ещё не прочитаны, mapping Instant/Medium/High не доказан.**
- **Следующая source-only работа:** считывать с единственного уже обнаруженного slider только **ограниченные числа** `aria-valuemin`, `aria-valuenow`, `aria-valuemax` и строго whitelisted близлежащие подсказки, без изменения slider, выбора пункта или чтения raw текста. Один клик по точному trigger и Escape; все два черновика/URL должны остаться неизменными. Нового live-результата до owner-admin Actions нет. Даже успешные bounds не доказывают mapping Medium/High, и `model/effort/conversation pin` пока не включать; старый fail-closed guard сохранять. Рабочие SQLite/controller не затрагивать.
- **Числовые границы Thinking slider подтверждены [#45002674802](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45002674802) SUCCESS / `PROJECT_PICKER_SLIDER_BOUNDS_INSPECTED`**: source `297650cd1558c20a22705c9becd2262247670e49`, owner request `224563f80c7df16eb6626068173be2b3d5bd1819`, **1492 CI теста OK (3 skipped)**. Единственный `role=slider`, horizontal=true, `value_source=aria`, `numeric_min=0`, **`numeric_now=0`**, `numeric_max=2`, ни `effort_hints`, ни `nearby_hints` из whitelist. Кнопка вне меню `Instant`, `GPT-6` menuitemradio checked=true, `GPT-5.6` false. Следовательно при текущем состоянии `Instant` соответствует наблюдаемому slider value 0; **значения 1/2 для Medium/High не проверялись**, slider не сдвигался. Одна операция открытия меню и один Escape; обе вкладки, URL, оба непустых черновика и форма project editor сохранены. `model_or_effort_selected=false`, `browser_send=false`, production `0.3.11a0`/SQLite/controller нетронуты.
- **Точка продолжения:** безопасно спроектировать/протестировать отдельные DOM-аттестации модели (`menuitemradio GPT-6 aria-checked=true`) и текущего уровня (`role=slider aria-valuenow=0`, bounds 0–2, `Instant` trigger), не объявлять доказанными уровни 1/2 и не включать CDP Send. Отдельно требуется conversation pin на конкретный owner chat/project, поскольку проектный landing URL не тождественен conversation ID. Последнее практическое действие — source-only/read-only, а не production deployment. Рабочий release/rollback прежние.
- **Реверсивный mapping-прогон на Netcup [#45006444799](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45006444799) SUCCESS / `SLIDER_MAPPING_HOLD` только из-за отсутствия читаемых меток при открытом меню**: исходник `5649a137852dc13f1d8329f5cfa1925cfe124a0a`, owner request `5973ac0072e4789915b38d782efe5dea9744f1c1`, **1500 CI тестов OK (3 skipped)**. Из доказанного: `GPT-6` checked, slider прошёл значения **0→1→2→0**, `first_arrow_sent=true`, `second_arrow_sent=true`, `home_restore_sent=true`, `slider_restored=true`, `gpt6_after_restore=true`, `trigger_restored=true`, `menu_closed=true`, оба оригинальных URL/вкладки/черновики и форма editor сохранены. `mode_one=unknown`, `mode_two=unknown`, поскольку label читался **до закрытия popup**. Ни Send, ни family model click, ни production/SQLite/controller изменений. Важное: **после проверки состояние полностью восстановлено**, повторное восстановление не требуется.
- **Следующий source-only вариант к review / live ещё НЕ запускали:** тот же `web18_slider_mapping_reversible.py` после шагов slider 0→1 закрывает popup и читает строго whitelist `Instant/Medium/High` у закрытого trigger; только если `Medium`, снова открывает popup, проверяет `GPT-6` checked и slider=1, делает 1→2, закрывает popup и проверяет `High`. В `finally` повторно открывает popup **только для восстановления** `Home`→0, закрывает Escape и подтверждает `Instant/GPT-6`, черновики и URL. При неподтверждённом `Medium` второй ArrowRight не делать; любое неизвестное состояние — `HOLD`, при проблеме восстановления — `SLIDER_RESTORE_UNVERIFIED` и запрет повторного live. Тесты source-only перед owner-admin; production `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Режимы Thinking на Netcup доказаны [#45007281126](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45007281126) SUCCESS / `SLIDER_MAPPING_VERIFIED`**: source `55ce787a1881667597996e0ddbe889f96db90d91`, owner request `4ae2f2ddaabf83e736998d92e656be0fa8d0cd1a`, **1501 CI тест OK (3 skipped)**. После закрытия popup подтверждены **slider 0=Instant, 1=Medium, 2=High**. До второго ArrowRight отдельно перепроверены GPT-6 checked и slider=1. В конце `Home` вернул slider0/Instant, GPT-6 checked=true, popup закрыт, обе исходные вкладки и их URL/непустые черновики и форма редактора сохранены. `browser_send=false`, `model_family_item_clicked=false`, production/SQLite/controller `0.3.11a0` без изменений; rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Работа 22.11.2026 с source-only:** согласованная владельцем вертикаль сообщений отражена в `STAGE2_ARCHITECTURE_SPEC.md` §2.4/2.7 и `IMPLEMENTATION_ROADMAP.md` без новых этапов/пунктов; главному запрещён штатный прямой route к рядовым агентам, peer-сообщения только внутри назначенного проекта, `MessageBus` и проверяемые результаты/QA остаются будущей реализацией этапа 8. Старый противоречивый статус WEB-18 `NO LIVE GPT` в плане исправлен: один Send/ответ ранее были, но полного live adapter E2E нет.
- **Обновлённый исходник CDP:** `evidence_mode=gpt6_thinking_picker` сверяет закрытую точную метку Instant/Medium/High, один выбранный `GPT-6 menuitemradio`, единственный slider `min=0/max=2/now=0/1/2`, закрывает меню Escape и повторно проверяет его закрытие, **не меняет** модель/effort. При drift/HOLD ничего не отправляет. `model_id=gpt-6` не может идти через старый static evidence; существующий draft pinned разговора нельзя перезаписать. Отдельные mock-тесты `tests/test_chatgpt_web_web18_picker_attestation.py`; на Netcup этот код ещё **не запускали**. Полный офлайн-регресс исходника до последнего дополнительного теста: **1506 OK (3 skipped) за 57.2 с**; профильный тестовый набор после дополнительного теста проверить перед публикацией.
- **Точка продолжения WEB-18:** доказать и безопасно привязать один точный URL существующего разрешённого Project conversation (`/g/{project}/c/{uuid}`), не перезаписать старые два черновика. Затем отдельно выполнить fail-closed staged read-only проверку новых DOM-аттестаций; после явного безопасного допуска — один controlled `TaskInbox → CDP → response/ACK`, с отказом от повторного Send при неопределённости. Ни working controller, ни SQLite v14, ни запущенные UI services переключать в рамках source-only шага. `POLICY_GO` по документу провайдера отсутствует; `TECH_GO`/`INTEGRATION_GO` не ставить.
- **Остаётся живой блокер:** `CDPBrowserConfig.conversation_url` требует `/g/{project}/c/{uuid}`; исходная owner-project вкладка — landing с черновиком, **точный conversation pin отсутствует**. До pin и отдельно разрешённого staged live-теста адаптер не активировать. Следующий номер production — только после отдельного решения владельца и preflight/CAS.
- **Новый ограниченный read-only этап к проверке 22.11.2026:** `ops/admin-scripts/web18_sidebar_pin_candidates.py` смотрит только уже присутствующие в DOM `a[href]` на исходной проектной вкладке, при точно двух исходных вкладках и неизменных непустых черновиках. Проверяет только полные same-project `/g/{project}/c/{uuid}`-ссылки, возвращает **число** кандидатов и SHA-256 единственной ссылки, не URL, не название/текст чата; ссылки `/c/{uuid}` без подтверждения проекта считаются лишь unscoped. Нет navigation/click/Send/модельных переключений и записи. Даже **ровно один кандидат — НЕ доказанный conversation pin**, пока не проверена принадлежность нужной переписке. При 0/нескольких кандидатов — `SIDEBAR_PIN_HOLD`; это не блокирует работающий Netcup. **6 специальных mock-тестов PASS; полный локальный регресс 1513 OK, 3 skipped за 54.7 с; compileall/public-source/workflow-boundaries/diff PASS.** Live ещё не заявлен; после публикации нужен отдельный immutable owner-admin read-only прогон и оценка результата.
- **Живой read-only sidebar inventory [#45012337515](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45012337515) SUCCESS / `SIDEBAR_PIN_HOLD` 22.11.2026:** owner-request `8bf4186d415f06f6b1082840f05234b351f3f20b`, source `d0a994c79dae876624afac204c31382cf7d98d7d`; `anchor_count=20`, `scoped_candidates=4`, `unscoped_links=5`, `unique_candidate_sha256=""`, `conversation_pin_verified=false`. Два исходных окна/их URL и два непустых черновика сохранены, форма редакторов прежняя; `browser_click/navigation/send=false`, переписка, browser profile и credentials не читались. **Четыре возможных разговора — нет единственного доверенного pin; выбирать по первому или по порядку запрещено.** GitHub CI [#45012337535](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45012337535): Linux Python 3.11/3.12/3.13 + wheel PASS, Windows Python 3.12 FAIL (исторический POSIX-only `CI-WIN-001`; точное совпадение причины не утверждать без сравнения логов). Production остаётся последняя проверенная `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; core/SQLite не переключались.
- **Следующий блокер:** требуется явно и безопасно установить, какая из 4 ссылок ведёт в ранее разрешённый owner-project тестовый разговор. Возможный новый отдельный read-only шаг — выбор по строго известному названию/маркеру в видимом списке с подтверждением владельца либо предоставленным точным URL; не переходить к Send, не читать содержимое 4 разговоров наугад и не пытаться создавать новый диалог без отдельного решения. WEB-18 остаётся `[ ] PARTIAL`.
- **Новая source-only диагностика title-hint к проверке 22.11.2026:** историческое имя чата `Exact Token Reply` известно из контекста проекта, но **не подтверждено владельцем как имя нужной Netcup-переписки**. Обновлённый `web18_sidebar_pin_candidates.py` сравнивает видимые `title`/`aria-label`/`innerText` только у sidebar-ссылок с точной строкой прямо внутри Chromium; наружу выходит лишь число exact-hint совпадений и SHA-256 уникального same-project URL, **никаких сырых заголовков и URL**. Четыре ранее найденных scoped ссылки остаются различными; title-hint даже при одном совпадении **не даёт `conversation_pin_verified` и не разрешает Send**. **8 профильных тестов PASS, полный regression 1515 OK (3 skipped), `compileall`/public-source/workflow-boundaries/diff PASS.** Дальше отдельный owner-admin read-only прогон и проверка фактов; production/SQLite/controller не трогать.
- **Live exact title hint [#45013134932](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45013134932) SUCCESS / `SIDEBAR_TITLE_HINT_CANDIDATE` 22.11.2026:** source `f573c00eb3381c8664b59e432d72ce1f4746ccd1`, owner request `5eca069c26a4006c3f400d3a98ba374edea1be7a`. Из прежних **4 scoped** разговоров **ровно одна** sidebar-ссылка имеет точное известное название `Exact Token Reply`; `title_hint_matches=1`, `title_hint_candidate_sha256=e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432`, `unique_candidate_sha256=""` для общего списка, `conversation_pin_verified=false`; прочие счётчики: `anchor_count=20`, `unscoped_links=5`. Два original tabs, URLs, обе drafts и формы редакторов сохранены; `browser_click/navigation/send=false`, текст сообщений/credentials/profile не читался. На GitHub runner **1515 тестов OK (3 skipped)** перед SSH, [CI #45013134919](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45013134919) Linux 3.11/3.12/3.13 + wheel PASS, Windows Python 3.12 FAIL (прежний открытый класс проблем `CI-WIN-001`, точный diff ошибки отдельно не диагностировали). **Совпадение названия ≠ доказательство ответа `WEB18_OK_7f4e97d3c218` в этом чате; Send запрещён.** Production/SQLite/core не тронуты, последняя подтверждённая версия `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Следующий WEB-18 safe gate:** только после отдельного шага определить, содержит ли выбранный **по зафиксированному SHA-256** conversation route ранее подтверждённый тестовый ACK, без повторного Send и без чтения/публикации raw приватной переписки. Возможен строго контролируемый read-only просмотр в одноразовой отдельной вкладке при сохранении двух исходных drafts; любая неоднозначность и сбой cleanup → HOLD. До проверки токена/принадлежности это **кандидат**, не закреплённая `CDPBrowserConfig.conversation_url` и не `TECH_GO`/`POLICY_GO`.
- **Новый source-only pinned-ACK gate к live 22.11.2026:** `ops/admin-scripts/web18_pinned_ack_readonly.py` разрешает только exact-title `Exact Token Reply` с ранее подтверждённым SHA-256 `e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432`. Ровно одна временная третья вкладка; внутри Chromium — whitelisted prompt в `user`-сообщении плюс отдельный точный ACK `WEB18_OK_7f4e97d3c218` в `assistant`-сообщении. `finally` закрывает только временную вкладку, затем сверяются обе исходные вкладки/URL/непустые черновики. Наружу только booleans/counters; любой fail/непроверенное закрытие — HOLD без повторного запуска или Send. Специальный mock-набор **8 тестов PASS**. До отдельного owner-admin live результат **не утверждать**; core/SQLite/controller не переключать; `WEB-18 [ ] PARTIAL`.
- Ограничение: boot service зафиксирован на текущем release SHA; после будущего обновления production необходимо пересмотреть эту привязку. OpenAI policy: `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`, независимый `POLICY_GO` не заявлять.

- **Live pinned-ACK [#45014216799](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45014216799) SUCCESS / `PINNED_ACK_HOLD`, 22.11.2026:** source `75b1035ef6d928b5c7d3645eefc2c37e42571e13`, owner request `2bd7a56e2caadd0e457e627da761bd31660ffee9`. Один title+SHA кандидат открылся в третьей временной вкладке (`pinned_candidates=1`, `unique_pinned_title=true`, `url_stayed_pinned=true`, `main_visible=true`), но ограниченная DOM-проверка **в тот момент не увидела** ни prompt, ни отдельный ACK (`prompt_text_nodes=0`, `standalone_ack_nodes=0`, роли user/assistant=false). Это НЕ доказательство отсутствия переписки. `temporary_closed=true`, `after_pages=2`, обе оригинальные вкладки/URL/непустые черновики/редакторы сохранены, `browser_send=false`. Owner-runner до SSH: **1523 теста OK (3 skipped) за 50.9 с**; локально **1523 OK (3 skipped) за 56.8 с**, статические проверки PASS. [CI #45014216781](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45014216781): Linux 3.11/3.12/3.13 + wheel PASS, Windows 3.12 FAIL (причина этого запуска отдельно не установлена). Core/SQLite/controller не меняли; текущий production по последней live-проверке `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Свидетельство владельца, 22.11.2026:** присланный screenshot ChatGPT iOS показывает полный исходный one-message prompt и **отдельный ответ** ровно `WEB18_OK_7f4e97d3c218` в проекте `AI Agent Engine`. Следовательно, `PINNED_ACK_HOLD` нельзя толковать как отсутствие ответа. На скриншоте **не показан URL**; принадлежность именно выбранному на Netcup SHA-кандидату ещё не доказана. **Следующий шаг отдельно:** только одна новая fail-closed read-only диагностика загрузки и DOM **этого же кандидата**, с закрытием временной вкладки и без Send/других разговоров. Фиксированное ожидание 1 секунды и узкий text-node matcher — гипотезы о причине расхождения, не установленный диагноз. `WEB-18 [ ] PARTIAL`, `TECH_GO`/`POLICY_GO`/`INTEGRATION_GO` нет.
- **WEB-18 диагностика загрузки к публикации, 22.11.2026 — SOURCE ONLY:** обновлён `web18_pinned_ack_readonly.py` только для прежнего exact-title/SHA кандидата. Вместо 1-секундной паузы — bounded до 20 с ожидание whitelisted prompt + двух появлений ACK в `document.body.innerText`; затем диагностируются без экспорта текста `main/body` длины, число маркеров, наличие prompt, число `user`/`assistant` DOM-role, `readyState`, challenge title. Повторно сверяется точный URL **после** ожидания; любой redirect/no cleanup → HOLD и запрет повторного запуска. Новых Send/других чатов/credentials/production изменений нет. **11 mock-тестов PASS**, включая timeout, split nodes, redirect while waiting и closure; полный regression и live **ещё не заявлены**. Следующий — один owner-admin read-only запуск после проверок/публикации. Не объявлять ACK или conversation pin по одним счетчикам body без ролей.
- **Live bounded wait [#45016191559](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45016191559) SUCCESS / `PINNED_ACK_HOLD`, 22.11.2026:** source `90c09274c46727b0b7e1297de3eea3aa3c07d2f0`, owner request `cf118a06635720065394420eaff7573241b58b84`. Найден ровно один exact-title/SHA candidate и создана одна временная вкладка. `content_wait_met=true`: браузерный predicate увидел известный prompt и **не менее двух** вхождений ACK **внутри самого Chromium**; после ожидания `url_stayed_pinned=false`, поэтому чтение DOM-role/текста **не выполнялось**, все счётчики остались исходными нулевыми и не означают отсутствия содержимого. Неизвестно, является ли новый маршрут тем же chat ID, global canonical URL или другим URL. `temporary_closed=true`, `after_pages=2`, исходные URL, оба непустых drafts и формы редакторов сохранены, Send/click/model/prod/SQLite/controller изменений нет. Runner **1526 тестов OK (3 skipped) за 59.1 с**; локально **1526 OK (3 skipped) за 57.0 с**, static PASS. [CI #45016191611](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45016191611): Ubuntu 3.11/3.12/3.13 и wheel PASS, Windows 3.12 FAIL (причину этого запуска отдельно не диагностировали). Production последняя проверенная `0.3.11a0`, release rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; `WEB-18 [ ] PARTIAL`, `conversation_pin_verified=false`.
- **Следующая source-only проверка маршрута, 22.11.2026:** тот же bounded owner read-only script теперь классифицирует URL **после** ожидания, сравнивает внутренний chat UUID с заранее разрешённым UUID без печати ID, возвращает только enum (`pinned`/`same_global_conversation`/`same_project_variant`/другой маршрут), SHA-256 только узнаваемого same-conversation URL и флаги. Никаких raw URL/query/fragment. DOM-аттестация допустима только при том же chat ID, а `conversation_pin_verified` по-прежнему требует **точного исходного URL**, стабильности и ролей user/assistant; чужой чат и иной scope → HOLD без чтения. Закрытие временной вкладки в `finally`, запрет повторного Send. Профильные тесты до полного регресса **13 PASS**; live ещё не заявлен. Следующий — одна отдельная owner-admin проверка маршрута после source/тестов; не переключать production.

- **Live same-chat route [#45018815838](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45018815838) SUCCESS / `PINNED_ACK_HOLD`, 22.11.2026:** source `b974741b911a74a7c4929af6bf35c8ea5a2e4195`, owner request `95f127f4b41fc7e4e3fc6fdc993cd531f62e12b9`. Начальный URL `pinned`, конечный `same_project_variant` с **тем же chat UUID в том же проекте**, SHA-256 финального URL `70ee18f0674f7e64c7a25a1b1ac1924eb993ccbae4c62d325dbd1eb5d9d34c2b`; raw URL/UUID не экспортировались. `content_wait_met=true`, `main_visible=true`, `document_ready=true`, `main_chars=312`, `body_chars=709`, `main/body_marker_occurrences=2`, `known_prompt_visible=true`, `prompt_text_nodes=1`, `separate_ack_visible=true`, `standalone_ack_nodes=1`: исходный тестовый запрос и отдельный точный ACK **действительно видны** в том же разговоре на Netcup. Но `user_role_count=0`, `assistant_role_count=0`, `user_role_visible=false`, `assistant_role_visible=false` — DOM не содержит ожидаемых `data-message-author-role`, поэтому **атрибуция ответа к assistant не доказана**, `same_chat_ack_roles_observed=false`, `conversation_pin_verified=false`; canonical project URL ещё не допущен в `CDPBrowserConfig`. `url_stable_for_read=true`, `same_chat_final=true`, `temporary_closed=true`, `after_pages=2`, обе original tabs/URLs/непустые drafts/shapes сохранены. `browser_send=false`, production/SQLite/controller/секреты не изменены. Runner **1528 тестов OK (3 skipped) за 63.3 с**, локально **1528 OK (3 skipped) за 55.7 с**, статические проверки PASS. [CI #45018815874](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45018815874): Ubuntu Python 3.11/3.12/3.13 + wheel PASS; Windows 3.12 FAIL (конкретная причина не диагностирована). Netcup production по последней live-проверке `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. `WEB-18 [ ] PARTIAL`, нет `TECH_GO/POLICY_GO/INTEGRATION_GO`.
- **Следующий узкий gate WEB-18 (ещё НЕ выполнялся):** без изменения уже защищённых вкладок и без Send провести ровно одну fail-closed read-only диагностику **DOM-предков только двух уже известных текстовых узлов** (user prompt и standalone ACK) на том же canonical project chat ID. Возвращать только заранее разрешённые структурные признаки (tag/role/testid/class sanitized, количество message containers, порядок), ни raw сообщений, ни URL/UUID, ни cookie/profile. Если структура позволяет безопасно отличить автора от цитаты/пользовательского текста, отдельно реализовать fail-closed адаптерный matcher и проверить в staged runtime; по одним двум маркерам **не** объявлять `assistant` атрибутированным. После этого отдельно проверить canonical URL pin и затем полный `TaskInbox → CDP → ACK` с запретом автоповтора при неизвестном исходе. Пока другой live шаг/промоут production **не начинать** без нового «Давай».
- **WEB-18 source-only структурная проверка к live 22.11.2026:** `web18_pinned_ack_readonly.py` в уже разрешённом exact-title/UUID project chat после bounded wait и same-chat URL check теперь выполняет **один дополнительный read-only DOM evaluate** только при ровно одном известном prompt-node и одном отдельном ACK-node. Сканирует до 4000 текстовых узлов в `main`, возвращает цепочки **только их предков** (макс. 12 на каждый): enum HTML tag/role/testid family/class family и bounded число детей; никакие raw значения `data-testid`, UUID, class, URL, тексты и cookie не покидают Chromium. Отдельно возвращает `prompt_before_ack` и `same_turn_container`. Любое неизвестное поле/значение/изменение URL/несовпадение узлов — fail-closed; прежние роли `user/assistant` по этим категориям автоматически **не подтверждаются**, `conversation_pin_verified=false` на canonical variant. Профильные **15 mock-тестов PASS**; полный regression и live **ещё не заявлены**. Требуется один отдельный immutable owner-admin read-only run, затем оценка структурных признаков и отдельное решение о matcher. Production `0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Live sanitized DOM ancestors [#45019908752](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45019908752) SUCCESS / `PINNED_ACK_HOLD`, 22.11.2026:** source `f66ab2b08cf8069e39a6c938df362c13e111198b`, owner request `e27540ba169c3b81992c1d75d9457a239c740799`. Ровно тот же разрешённый chat ID (`final_route_class=same_project_variant`, финальный SHA-256 URL `70ee18f0674f7e64c7a25a1b1ac1924eb993ccbae4c62d325dbd1eb5d9d34c2b`), один prompt-node и отдельный ACK-node. `structure_safely_observed=true`, `prompt_before_ack=true`, `same_turn_container=false`; промпт-цепочка содержит whitelist `class_hints=[user]` на нескольких уровнях, reply-цепочка — `markdown` и `prose`; оба в разных DOM-ветвях. Все `role=none`, `testid_hint=none`, `user_role_count=0`, `assistant_role_count=0`: это сильная структурная подсказка, **не окончательное подтверждение ролей**, поэтому `conversation_pin_verified=false`, `same_chat_ack_roles_observed=false`. Вывод только whitelisted enum/счётчики, без raw переписки, атрибутов, UUID и URL. `temporary_closed=true`, `after_pages=2`, обе исходные вкладки/URL/непустые черновики/формы сохранены; `browser_send=false`, prod/SQLite/controller не изменены. Runner **1530 тестов OK (3 skipped) за 64.7 с**; локально **1530 OK (3 skipped) за 53.9 с**, static PASS. [CI #45019908722](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45019908722): Linux 3.11/3.12/3.13 + wheel PASS, Windows 3.12 FAIL (причина не исследована). Production `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Следующий WEB-18 gate (только по следующему «Давай»):** source-only реализовать fail-closed **структурный matcher роли** по реальным контейнерам DOM, с отрицательными тестами на пользовательскую цитату, двойной ACK и дрейф разметки. Не основывать роль только на порядке или одном классе `markdown/prose/user`; требовать совместное независимое доказательство отдельного message-container, его области и роли, иначе HOLD. Затем staged read-only проверка этого matcher и canonical project URL, без изменения production. Только после этого отдельный controlled `TaskInbox → CDP → ACK`, без автоматического повторного Send при неизвестном результате. `WEB-18 [ ] PARTIAL`, `TECH_GO/POLICY_GO/INTEGRATION_GO` нет.
- **WEB-18 role matcher, 22.11.2026 — SOURCE ONLY:** в `web18_pinned_ack_readonly.py` добавлен третий read-only DOM evaluate с ограничением 4000 текстовых узлов и fail-closed `role_match_reason`: единственные known prompt и standalone ACK должны находиться в **разных** `conversation-turn` контейнерах внутри одного `main`, у каждого должен быть единственный явно атрибутированный `data-message-author-role=user/assistant`, ACK — не цитата/код/редактор, оба видимы, prompt раньше ACK. CSS-хинты `user`, `markdown`, `prose` и порядок **не** являются самостоятельным авторством. Любая неоднозначность, duplicate ACK, вложенный author, UI drift, URL-redirect в ходе последней оценки → HOLD; вывод только фиксированные enum/booleans без текста, URL/UUID/секретов. `conversation_pin_verified` и `same_chat_ack_roles_observed` дополнительно требуют `message_pair_verified`, **не** выдаются по canonical redirect. На предыдущем live DOM атрибуты авторов отсутствовали, поэтому **ожидается HOLD**, пока независимая роль не подтверждена; никакого live прогона нового matcher, Send, продакшен-публикации/SQLite не было. Следующий отдельный шаг — staged read-only live-проверка на том же pinned conversation и аттестация реально доступных semantic role signals; при отсутствии — HOLD и новое техническое решение, **не** auto-resend. Текущий Netcup `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; WEB-18 `[ ] PARTIAL`.
- **Проверки новой source-only ревизии:** локально `1548 unittest OK (3 skipped) / 60.849 s`, из них 18 mock bounded pinned ACK и 15 новых JS-matcher scenarios PASS (positive explicit-role, CSS-only rejection, quoted/code ACK, duplicate, hidden, wrong author/order, changed testid). В этой локальной среде реальный Chromium запуск заблокирован системным `socket(): Operation not permitted`, поэтому JS-мatcher выполнялся через изолированный Node DOM test double — **не считать это настоящим browser E2E**. Python compile, Node syntax, `git diff --check`, public-source и workflow-boundary проверки PASS. GitHub owner-admin/Netcup новый прогон **не производился**.
- **WEB-18 staged live matcher [#45026574414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45026574414), 22.11.2026 — SUCCESS / `PINNED_ACK_HOLD`:** отдельный owner-approved readonly request `0a3e0f071512aed0360651b843691b62d845afe7` исполнил исходник `457e284cbd209a0fc1d400f56d1aa094c6c3f2c6` при старом release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. `role_match_reason=NO_TURN`, `role_match_safely_evaluated=true`, `prompt_role_proven=false`, `ack_role_proven=false`, `message_pair_verified=false`, `conversation_pin_verified=false`; найден один известный prompt-node и отдельный standalone ACK-node в той же переписке (`final_route_class=same_project_variant`, hash финального URL `70ee18f0674f7e64c7a25a1b1ac1924eb993ccbae4c62d325dbd1eb5d9d34c2b`), порядок prompt→ACK и отдельные DOM-ветви сохранены, но **нет ожидаемых `conversation-turn`/`data-message-author-role` атрибутов** (`user_role_count=assistant_role_count=0`). Это реальное подтверждение консервативного HOLD, а не отсутствия ответа или завершения WEB-18. `browser_send=false`, временная вкладка закрыта, `before_pages=after_pages=2`, обе исходные вкладки/URL/формы/непустые черновики сохранены; production/SQLite/controller не переключались. Runner до Netcup **1548 unittest OK (3 skipped) за 65.101 s**, boundary/source/wheel PASS. [Offline CI #45026574429](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45026574429): Ubuntu 3.11/3.12/3.13 и wheel PASS, Windows 3.12 FAIL (`pwd`/`fcntl` imports, также 4 failures; **не диагностировали каждый**). Production по последней проверке `0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Следующая отдельная работа WEB-18:** source-only разработать ещё один узкий read-only inventory **независимых семантических признаков реальных контейнеров** (bounded sibling/ancestor control groups и доступные author/turn affordances) только для известных двух узлов, с whitelist enum и негативными тестами; затем отдельная staged live оценка. Не считать `user`/`markdown`/`prose`, последовательность и точный текст подтверждением авторства. Если уникальной независимой роли нет — HOLD и явное архитектурное решение, а не ослабление matcher или auto-resend. Controlled `TaskInbox → GPT → ACK` и `TECH_GO/POLICY_GO/INTEGRATION_GO` впереди. Никакого другого Netcup run без следующего «Давай».
- **WEB-18 semantic controls inventory, 22.11.2026 — SOURCE ONLY:** в старую one-shot read-only `web18_pinned_ack_readonly.py` добавлен следующий строго ограниченный DOM evaluate. Только когда в том же pinned chat UUID найдены ровно один известный prompt и один standalone ACK, скрипт рассматривает не более 24 предков **каждого** узла до их общего родителя (общий контейнер/вся беседа/редактор не сканируются) и не более 48 кнопок на предка. В Chromium по атрибутам `aria-label`/`title` проверяет только фиксированные локальные категории `copy/edit/good/bad/read_aloud/retry/more`; наружу идут лишь whitelisted enum, ограниченное число кнопок/детей, boolean наличия author-атрибута и coarse layout `left/center/right/full/none`, без raw labels, текстов, классов, URL/UUID. Неполная/подменённая структура, новые поля или redirect → HOLD с закрытием временной вкладки и сохранением original drafts. Это **диагностика кандидатов**, не доказательство автора и не изменение действующего `CDPBrowserPort`; существующий строгий matcher по-прежнему `NO_TURN/HOLD` на прошлом Netcup DOM. Следующий шаг при успешной публикации — ровно один новый owner-approved read-only live inventory для двух тех же узлов; не менять production `0.3.11a0`, rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, не делать Send/retry.
- **Source-only проверки semantic inventory:** полный локальный regression `1553 unittest OK (3 skipped) / 57.385 s`, 20 mock pinned ACK + 18 JS DOM scenarios, включая отсутствие raw labels, duplicate ACK и capped controls; Python compile, Node JS syntax, public-source/workflow-boundary и git diff check PASS. Реальный Chromium локально ранее не запустился из-за запрета сокета, JS scenarios исполнялись через Node DOM test double. Live Netcup ещё не запускался.
- **WEB-18 live semantic inventory [#45027941597](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45027941597), 22.11.2026 — SUCCESS / `PINNED_ACK_HOLD` (`NO_TURN`):** owner request `de345ce11b44d767994cbe008833219972e82b01` исполнил immutable source `8864c36b9e64b3630874673cd510bcb5ab921fed` при старом release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. `semantic_safely_observed=true`: у единственного известного prompt десять эксклюзивных предков, первые шесть имеют coarse `layout=right`, у предков 6–9 обнаружены **`edit` + `copy`** (три кнопки, без необработанных подписей). У единственного standalone GPT ACK десять эксклюзивных предков, первые девять coarse `layout=full`, в них **ни одной кнопки**; у обеих цепочек `author_attribute_present=false`, кнопки не обрезались. Это два независимых **структурных признака направления**, но **не достаточное самостоятельное доказательство автора ACK**. Прежние `user` CSS и `markdown/prose` не превращать в role authority. Строгий `message_pair_verified=false`, `conversation_pin_verified=false`, `role_match_reason=NO_TURN`, `same_chat_final=true`, `final_route_class=same_project_variant` и прежний SHA-256 финального URL `70ee18f0674f7e64c7a25a1b1ac1924eb993ccbae4c62d325dbd1eb5d9d34c2b`. `browser_send=false`, `temporary_closed=true`, `before_pages=after_pages=2`, оба оригинальных URL, непустые drafts и editor shapes сохранены; production/SQLite/controller не тронуты. Runner **1553 unittest OK (3 skipped) / 65.259s**. [CI #45027941605](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45027941605): Linux 3.11/3.12/3.13 + wheel PASS, Windows 3.12 FAIL на известных POSIX-зависимостях. Последняя рабочая Netcup `0.3.11a0`; release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- **Решение следующего gate WEB-18:** не ослаблять строгую атрибуцию по одному CSS/геометрии/наличию `Edit`: реальный UI не содержит стабильных авторских атрибутов и ближайшая ветвь ACK не даёт независимых controls. Следующий предлагаемый **source-only** прототип — *temporal send-bound correlation* с атомарной baseline DOM инвентаризацией **до** контролируемого единственного Send, проверкой уникального нового исходящего prompt и единственного нового ответного subtree **после**, стабильности, stop/stream semantics, точного pinned chat ID, одноагентной блокировки и fail-closed для duplicate/quote/redirect/unknown Send. Это ещё **не реализовано, не протестировано на Netcup и не разрешает новый Send**; до отдельного GO policy/технической приёмки `WEB-18 [ ] PARTIAL`, `TECH_GO/POLICY_GO/INTEGRATION_GO` отсутствуют. Не повторять этот read-only тест ради неизменённого DOM; следующий этап только после команды владельца.
- **WEB-18 temporal source-only, 22.11.2026:** добавлен `ai_agent_engine/chatgpt_web_temporal.py` (чистый in-memory контракт `TemporalSendCorrelation`), 19 синтетических unit-тестов `tests/test_chatgpt_web_web18_temporal.py` PASS; полный локальный regression **1572 OK (3 skipped) / 59.380s**, Python compile, public-source, workflow boundaries, `git diff --check` и offline demo PASS. Армирование перед Send допускается только при точном fingerprint заполненного composer, неизменном pinned chat/task/page, исключительном lease и независимо доказанных границах message containers. После логической фиксации попытки отправки — ни одного автоматического повтора; новая unique prompt-ветвь + один response-кандидат, stop→settle, повторная проверка старых message SHA, контекста/lease и неизменных данных; quotes/code/duplicates/redirect/UI drift/unknown send → HOLD. Вывод `CANDIDATE/TEMPORAL_PAIR_ONLY` содержит только SHA/длину, **не текст и не доказанную авторскую роль**. Это отдельный тестовый модуль, не подключённый к CDP/TaskInbox: atomic browser collector, message-boundary attestation и durable pre-click journal отсутствуют. Production `0.3.11a0`, SQLite v14, исходные вкладки и черновики НЕ трогали; откат для live release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Новый live Send/Netcup run не выполнялся. Дополнительно проверены [Terms of Use OpenAI](https://openai.com/policies/terms-of-use/) от 01.01.2026: программное извлечение потребительского ChatGPT Output прямо запрещено; без проверяемого отдельного разрешения `POLICY_GO` отсутствует, использовать Web как unattended provider нельзя. Следующий шаг WEB-18 — policy/technical decision, не «ещё один Send»; весь пункт `[ ] PARTIAL`.

- **WEB-18 single-evaluation DOM collector, 22.11.2026 — SOURCE ONLY:** добавлены `ai_agent_engine/chatgpt_web_temporal_dom.py`, `tests/test_chatgpt_web_web18_temporal_dom.py` и офлайн Node DOM test double `tests/fixtures/web18_temporal_dom_harness.js`. JS собирает снимок целых top-level message containers до первого `await`, затем возвращает только SHA-256 идентичности/содержимого, длины, composer state и stop-visible. Python строго валидирует whitelisted поля и выдаёт `TemporalFrame` нашему `TemporalSendCorrelation`; входной scope привязан к exact ChatGPT Project URL, task и единственному lease. Quote/code/editor, hidden, duplicate/nested turn, отсутствующий author/body, redirect, неизвестные поля/сырые исключения → фиксированный HOLD. Идентичность включает фиксированный author marker для обнаружения role drift; никаких raw сообщений, URL или credential наружу. **13 новых source-only unittest PASS, полный регресс 1585 OK (3 skipped) / 60.584s**, Python compile, Node syntax, public-source/workflow-boundaries PASS; это синтетический JS DOM test double, **не** Chrome/Netcup E2E. Текущий настоящий Netcup UI не имеет требуемых `conversation-turn`/`data-message-author-role`, поэтому такой collector там закономерно HOLD; независимый live boundary attestor и durable pre-click journal остаются будущей работой. `CDPBrowserPort`, TaskInbox, production `0.3.11a0`, SQLite v14, исходные вкладки/черновики не менялись; rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Нет нового Send, нового разрешения OpenAI или `TECH_GO/POLICY_GO/INTEGRATION_GO`. WEB-18 `[ ] PARTIAL`; следующий шаг — архитектурно доказать реальные границы контейнеров и отдельный policy gate прежде live.

Эта записка намеренно короткая; предыдущая история и точные Actions находятся в Git.
