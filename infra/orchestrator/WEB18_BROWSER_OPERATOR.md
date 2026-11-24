# Browser operator — owner-requested general access (24.11.2026)

The owner requested removal of the operator's site/URL allowlists, loopback-only
CDP requirement, original-tab write/close protection, independent ChatGPT host
gate, default callback requirement, and tab count ceiling. The operator now
accepts HTTP(S) pages on arbitrary hosts and ports and HTTP(S)/WS(S) CDP endpoints.
Legacy configuration fields and the protected-host callback remain accepted for
API compatibility but do not restrict these operations.

An explicitly supplied `authorize` or `execute_effect` callback is still honored.
The task orchestrator retains its task identity, RUNNING state, exclusive profile
lease, grants and durable audit. Resource bounds, fresh screenshot tokens,
strict tool schemas and uncertain-effect handling remain operational. This is
an operator behavior change, not a deployment or verification of live ChatGPT
Send/ACK. No Netcup environment changes are part of this work.

Follow-up audit (24.11.2026): the older `CDPBrowserConfig` transport now uses
shared endpoint syntax validation and also accepts remote HTTP(S)/WS(S) CDP.
`ScopedCDPBrowserFactory` permits separate agent conversations on the same
endpoint, with a shared in-flight lock. The route-host binder no longer consults
legacy site/URL allowlists. MCP startup accepts configurations without those
legacy fields. Tests cover these paths without external browser connections.

The audit also examined provider opt-in, exact chat ownership and UI evidence,
profile leases, task grants, OAuth callback and local vision-backend settings.
Those configure distinct integrations or protect attribution/uncertain effects;
they do not reintroduce the removed generic browser site/CDP restrictions.
Netcup administrative scripts retain their exact deployment/version pins;
this source change does not deploy or invoke them.

The historical design below describes the previous behavior and is superseded
by the behavior above.

# WEB-18: универсальный браузерный оператор (source-only, 22.11.2026)

## Продолжение 23.11.2026: защита MCP от повторов и несанкционированной выдачи текста (candidate 0.3.48a0)

После чтения реального `0.3.47a0` выявлены две границы MCP bridge: приватный accessibility snapshot выдавался после одного `EXECUTE_TOOL`, без отдельного egress grant, а ошибки `NAVIGATION_UNCERTAIN` и `ACTION_UNCERTAIN` сами по себе не блокировали следующий MCP вызов. В кандидате `0.3.48a0` для `browser_snapshot` добавлен отдельный `EXTERNAL_REQUEST`, а неопределённые исходы браузерных эффектов безусловно переводят Bridge в fail-closed `BROWSER_OUTCOME_UNCERTAIN`. Для исключений неизвестного типа при мутациях действует тот же запрет. Никакого автоматического повтора нет. Добавлены 4 protocol tests на grant, неопределённый результат и удаление исключений из ответа.

Это только исходники и тесты в изолированной ветке, **не** запуск MCP HTTP listener или использование реального ChatGPT Web; тестирование и публикация main требуют независимой проверки CI. Прежний live 0.3.11a0 и 0.3.47a0 main не менялись в этом шаге.

## Продолжение 22.11.2026: прямые инструменты ChatGPT через MCP (source-only)

Вместо установки дополнительной локальной AI-модели добавлен **другой,
опциональный путь**: `ai_agent_engine/browser_chatgpt_mcp.py` превращает
существующий `TaskBrowserTools` в **17 инструментов MCP** для обычного чата
ChatGPT (custom MCP plugin). Это **не** программный вызов GPT/Responses API,
не браузерная автоматизация самого ChatGPT Web и не постоянный цикл агента.
По документации OpenAI custom MCP plugin работает через web UI ChatGPT с
read/write tools; это конкретный, официальный путь *дать модели инструменты*,
без самостоятельного платного inference API. Источник:
https://developers.openai.com/api/docs/guides/custom-mcp-server

Обязательная опциональная зависимость `ai-agent-engine[chatgpt-mcp]`:
Python MCP SDK `mcp>=2.3,<3`. `create_browser_chatgpt_mcp(factory)` принимает
**только доверенную server-side** фабрику контекстного менеджера уже
разрешённой RUNNING `TaskBrowserTools` с owner/project/task/worker scope,
durable SQLite `EXECUTE_TOOL` и `EXTERNAL_REQUEST` grants, exact HTTPS URL
prefix и общей 0700 browser-profile lease. Инструменты регистрируются без
входа в браузер; фактический Playwright context создаётся и используется
**в одном отдельном потоке**. Все MCP calls к этому браузеру строго
сериализованы. Если ответ HTTP/MCP отменён посреди вызова, исход действия
может остаться неизвестным: сервис блокирует последующие вызовы до
пересоздания доверенной сессии, не повторяет действие автоматически.

15 существующих text-инструментов экспортируются с точными typed schemas,
`browser_observe` возвращает настоящий MCP `image/png` + untrusted AX/tabs,
`browser_visual_click(x,y)` использует только одноразовый screenshot token,
недоступный модели. Перед передачей screenshot **в чат ChatGPT** обязательно
дополнительное durable `EXTERNAL_REQUEST`, даже после разрешённого чтения.
Изменение страницы требует собственного nested `EXTERNAL_REQUEST`.
Результаты кликов не являются проверкой отправки или TaskInbox ACK.
Инструменты не открывают доступ к cookies, storage, произвольному JS,
shell, паролям или приватным URL за пределами owner-approved scope.

**Интеграция на сервере не включена.** Доверенный администратор должен
создать один конкретный task/workspace и гранты, предоставить фабрику
`scoped_task_browser_tools(...)`, привязать её к безопасному lifecycle,
а затем отдельно организовать аутентифицированный MCP endpoint или
Secure MCP Tunnel. `MCPServer.run(transport="streamable-http", host="127.0.0.1",
port=...)` — только пример будущего запуска; этот коммит **не** поднимает
слушатель или публичный URL. Нельзя выставлять браузерный MCP наружу без
OAuth/проверки личности и разделения MCP клиентов. Установка plugin в личном
ChatGPT web UI и разрешённая реальная CDP-сессия остаются отдельной живой
приёмкой. Никаких ChatGPT Send, модели на Netcup, production deployment,
изменений пользовательских вкладок, новых расходов и TaskInbox ACK.

Тесты `tests/test_browser_chatgpt_mcp.py` используют **настоящий Python
MCP v2 client protocol**, fake browser и реальные SQLite/grants; дополнительно
`tests/test_browser_operator_chromium.py` имеет opt-in real disposable
Chromium → MCP PNG → CSS-coordinate click → DOM result → original draft
preservation. В GitHub CI оба теста включены в Ubuntu `package-build` job,
сам SDK тестируется только как необязательная зависимость. WEB-18 всё ещё
`[ ] PARTIAL`, независимый ChatGPT Web `POLICY_HOLD` не изменён.

## Продолжение 22.11.2026: подключение локальной image-capable модели

**Предыдущее доказательство теперь реально получено:** [GitHub CI
#45064129507](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45064129507),
source `529d087f6095fd19d4959146bc7099e4da5f7504`:
`Build and exercise isolated wheel` **SUCCESS**, в нём шаг
`Run real Chromium E2E with synthetic, locally fulfilled pages` **SUCCESS**.
Ubuntu Python 3.11/3.12/3.13 **SUCCESS**, Windows Python 3.12 **FAIL**
(совместимость Linux-only механизмов остаётся неразрешённой; конкретный
новый fault нового vision-кода не установлен). Никакой Netcup/production
browser при этом не запускался.

`ai_agent_engine/browser_local_vision.py` реализует настоящий **wire-format
adapter** для поддерживающего images локального OpenAI-compatible
`POST /v1/chat/completions` (например, vLLM/совместимый Ollama).
Он подставляется напрямую как `planner` существующему `BrowserVisualAgent`:

```python
from ai_agent_engine.browser_local_vision import (
    LoopbackVisionConfig, LoopbackVisionPlanner,
)
from ai_agent_engine.browser_visual_agent import BrowserVisualAgent

# tools — уже выданный доверенным оркестратором TaskBrowserTools;
# порт — локальный vision-capable сервер, не потребительский ChatGPT.
planner = LoopbackVisionPlanner(
    LoopbackVisionConfig(model="owner-approved-local-vision", port=11434),
    goal="Разрешённое владельцем действие на конкретном тестовом сайте")
result = BrowserVisualAgent(tools, planner, max_turns=8).run()
# result.status == REPORTED_NOT_ACKNOWLEDGED; TaskInbox ACK не выполнен.
```

Это **пример API**, не утверждение, что модель с таким именем установлена.
Никаких внешних endpoint'ов, redirect, HTTP proxy, API keys, токенов,
платных сервисов и credential export: `HTTPConnection` идёт только на
`127.0.0.1:{owner_config_port}`, ответ ограничен 16 KiB (настраиваемый
безопасный верхний предел), запрос — 12 MiB, default 30 s.
Новая модель должна быть настроена отдельно владельцем/локальным
администратором, API отвечает pin-моделью; это **не доказательство
подлинности локальных весов**. Можно использовать доверенный loopback
tunnel, но это отдельная настройка, не выполнявшаяся здесь.

Правила: task `EXTERNAL_REQUEST` теперь обязательно требуется и **до
самого инференса**, поскольку PNG с приватным содержимым покидает
worker в сторону локального сервиса; затем `EXECUTE_TOOL`+отдельный
`EXTERNAL_REQUEST` для browser action. JSON решения: точный
`{"tool":"browser_...","arguments":{...}}` либо
`{"final_text":"..."}`; строгий whitelist параметров, не допускаются
unknown fields, дубли ключей, неверный model, truncated output,
некорректные координаты/типы или model hallucinated screenshot token.
Только одну попытку model call и одну browser action на итерацию.
Предыдущее действие подаётся обратно лишь по **имени попытки**, без
логов приватных значений/изображений. Данные страницы помечены untrusted.

Для реалистичной задержки локальной модели screenshot TTL изменён с
10 до 90 секунд (владелец может выбрать 5–180); обязательная повторная
проверка **тех же PNG bytes SHA-256 непосредственно перед click**
сохраняется, любой drift ⇒ HOLD. Это не гарантирует атомарного клика на
странице с невидимыми overlay/асинхронными событиями и не доказательство
выполнения конечного действия.

Обновлённый real Chromium E2E использует **fake loopback-compatible
vision backend**: настоящий PNG → JSON-формат мультимодального запроса →
поддельный ответ модели → настоящий Chromium mouse.click. Это тест
транспорта, **не** inference реальной модели. Для запроса реальной
мультимодальной модели и owner-CDP/Netcup нужны отдельные пригодный
локальный runtime и разрешённая изолированная сессия. ChatGPT Web
`POLICY_HOLD` и WEB-18 `[ ] PARTIAL` не меняются.

## Продолжение 22.11.2026: визуальный цикл и настоящий Chromium smoke

`ai_agent_engine/browser_visual_agent.py` добавляет ограниченный (1–20
итераций) цикл `VisualObservation → VisualDecision → action` **в существующий
`TaskBrowserTools`**, не создавая второй TaskInbox/агентный backend.
Из доверенной сессии `visual_observe()` возвращает приватные PNG **bytes**,
SHA-256, screenshot token, фрагмент untrusted AX и inventory scoped вкладок.
Первое наблюдение может не иметь выбранной вкладки; планировщик должен
явно открыть/выбрать нужную. Структурная информация не подменяет картинку.
Сама библиотека **не вызывает LLM**: vision-capable планировщик передаётся
доверенным приложением, текущий text-only `core.Agent` по-прежнему не
декодирует PNG. Расходы/внешние provider вызовы отсутствуют.

Планировщик может выбирать любые из 16 actionable/observable browser tools,
кроме `browser_screenshot` (снимок доставляется вне tool-result). Для
`browser_visual_click` он передаёт **только координаты x/y**: screenshot_id
подставляет ядро из единственного последнего observation. Проверяются
точная схема/типы, state+assignment до и после observation, durable
`EXECUTE_TOOL` на каждый read/action, отдельный `EXTERNAL_REQUEST` вокруг
каждого browser-эффекта; прежний Linux profile `flock` обязателен.
При отказе нет автоповтора; после final/planner failure кадр отзывается.
`VisualRunResult.REPORTED_NOT_ACKNOWLEDGED` означает лишь заявление модели,
**не** подтверждённое выполнение, сетевую доставку или TaskInbox ACK.

Исправлена погоня за координатами: viewport PNG снимается в **CSS pixels**,
и прямо перед mouse.click после grant браузер повторно снимает скриншот
той же viewport, сверяет SHA-256, URL, размер и 10-секундное окно. Любое
изменение, включая анимации/мигающий курсор, → `STALE_VISUAL_TARGET` и
**ни одного click**. Это намеренно fail-closed и может мешать динамическим
сайтам, пока не появится иной безопасный reobserve механизм. Protected
ChatGPT hosts теперь не раскрываются даже в `browser_tabs` без отдельного
policy gate. Никаких cookies/profile export, JS eval от модели, загрузок,
автоматического Send или непрозрачного replay.

`tests/test_browser_operator_chromium.py` — **отдельный настоящий Chromium
E2E** в disposable headless browser, с real Playwright context, real
SQLite/grants, original synthetic textarea и временной управляемой вкладкой.
HTTPS `https://example.com/project-a/…` обслуживается исключительно
`context.route().fulfill`, остальные browser-context запросы abort.
Проверяется image→coordinate click, one-shot semantics, сохранение
исходного черновика, запрет cross-project URL, закрытие только временной
вкладки и отсутствие TaskInbox ACK. Тест запускается только при
`AE_WEB18_CHROMIUM_SMOKE=1`, на GitHub Ubuntu в существующем
`ci.yml` package-build job (Google Chrome runner, optional Playwright
1.62.0). Это **не** test owner CDP / Netcup / ChatGPT Web, не live
автономная интеграция. В локальной executor sandbox Chromium IPC
ограничен, поэтому там не делаем повторную попытку обхода ограничений.

До первого подтверждённого GitHub Actions run реальные Chromium результаты
помечаются **PENDING**. Фактический локальный регресс и SHA фиксируются
в `HANDOFF.md` после завершения тестов/публикации. WEB-18 `[ ] PARTIAL`,
`POLICY_GO/TECH_GO/INTEGRATION_GO` отсутствуют. Production прежняя
`0.3.11a0`, rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

## Продолжение 22.11.2026: настоящий цикл Agent → Browser (source-only)

`ai_agent_engine/task_browser_tools.py` подключает 15 семантических/текстовых
операций реального `BrowserOperator` к уже существующему `Agent`/`ToolRegistry`
и **конкретной RUNNING задаче** в `TaskInbox`. Для одного Chrome профиля
требует общий между процессами **0700 каталог-lease** и Linux `flock`;
второй worker получает `BROWSER_BUSY` ещё до подключения к Chrome.
Профиль/credentials не создаёт и не читает. Переподключение после завершения
task или смены assignment — HOLD.

Схема: доверенный `TaskInbox` назначает worker и выдаёт только нужные гранты
`EXECUTE_TOOL` (для **любого** вызова) и `EXTERNAL_REQUEST` (вторая durable
проверка **вокруг внешнего эффекта**). `scoped_task_browser_tools` берёт
эксклюзивную lease, подключает `TaskBrowserTools.registry()` к существующему
Agent; `Agent` сам ограничивает до 20 шагов и отдаёт `AgentResult`, **но не
делает TaskInbox ACK**, пока не утверждена отдельная процедура проверки.

В дополнение к exact host появился `BrowserPolicy.allowed_url_prefixes`:
можно ограничить browser worker одним каталогом проекта внутри того же
GitHub/другого домена. URL редирект за пределы prefix — `OUT_OF_SCOPE`,
скрытой смены проекта нет. Для scoped task **prefix обязателен**.

Текстовый Agent не умеет интерпретировать PNG как изображение через
существующий `Tool.execute -> str`. Поэтому `browser_screenshot` и
`browser_visual_click` остаются в 17-tool низкоуровневом API для будущего
image-capable драйвера, но не выдаются 15 текстовым инструментам Agent.
Нельзя называть данный тест рабочим visual AI-agent.

`tests/test_task_browser_tools.py` проверяет synthetic model → два
browser tools → реальные grant/audit в SQLite, двойное право на внешние
действия, post-task отказ, project URL boundary, отсутствие визуальных
инструментов в текстовом интерфейсе и exclusive browser lease. Это
**реальный programmatic integration тест существующего ядра**, но fake
Chrome и fake модель, не Netcup/ChatGPT E2E. **9 новых тестов,
весь репозиторий 1728 OK (4 skipped), wheel 0.3.44a0 собран**.
Deployment не выполнялся. WEB-18 `[ ] PARTIAL`.

**Владелец поручил выбрать максимально полный готовый подход**, а не
продолжать узкий DOM-поиск в одном ChatGPT-диалоге. В рамках текущего 7.11
технологический базис — существующие Python Playwright/CDP и owner Chromium,
с совместимым tool surface по образцу Playwright MCP. На production новый
оператор **не** включён. Старые WEB-18 correlator/Send gates не ослаблены.

## Рассмотренные upstream варианты

| Upstream | Полнота управления | Соответствие текущему коду | Решение |
|---|---|---|---|
| [Playwright MCP](https://github.com/microsoft/playwright-mcp) | AX snapshots, screenshot, clicks, forms, tabs, navigation; CDP/extension | У нас уже Python Playwright и CDP, добавление Node-сервера не создаёт нового механизма управления | **Выбрана семантика инструментов и оригинальный Playwright**; отдельный MCP возможен позже, если нужен MCP-клиент |
| [Browser Harness](https://github.com/browser-use/browser-harness) | Подключение к текущему owner Chrome, целый браузер, persistent login, MCP/CLI | Полезный готовый вариант, но сам по себе не связывает результат с TaskInbox, и local Chrome 144+ consent не переносит сессию на VPS | **Второй кандидат** для будущего owner-local attachment |
| [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp) | DevTools, tab/page, snapshot, performance, CDP | Дублирует native CDP и добавляет Node-sidecar | Альтернативный диагностический транспорт |
| [Browser Use](https://github.com/browser-use/browser-use) | AI agent loop, browser state, visual actions, cloud/desktop | Собственный LLM-runner потребует нового execution/cost/approval контура | Прототип AI planning только при выделенном budget/approval |
| [agent-browser](https://github.com/vercel-labs/agent-browser) | CLI, компактные snapshot refs, мышь/вкладки, браузер | Новый Rust/Node runtime и независимый Chrome без текущих scope guarantees | Не добавлять вторую параллельную сессию сейчас |
| [Stagehand](https://github.com/browserbase/stagehand) | `act`/`observe`/`extract` с LLM | LLM observations не равны verified external effect; дополнительные расходы | Reference для гибкого поиска элементов |
| [Crawl4AI](https://github.com/unclecode/crawl4ai) | Массовое чтение страниц, JS render/crawl | Не инструмент интерактивного multi-tab браузера | Не подходит как основной оператор |
| [OpenAI Computer Use](https://developers.openai.com/api/docs/guides/tools-computer-use) | Скриншот → координаты мыши/клавиатура/скролл | Платный API, запрещён без отдельного выбора; у нас есть Playwright screenshot+mouse | Visual fallback реализован локально без вызова API |

Это анализ **документированных возможностей**, не конкурентный benchmark на
Netcup. У Browser Harness опубликован собственный benchmark, но он не доказывает
безошибочную работу нашего TaskInbox либо ChatGPT Project.

## Source-only интеграция

`ai_agent_engine/browser_operator.py`: `BrowserOperator`/`BrowserPolicy`,
`connect_existing_chrome()`, `browser_tool_definitions()`,
`task_permission_browser_runner()` и строгий `tool_call()`.
Это отдельный провайдер-нейтральный слой поверх уже
установленного optional `playwright`, **не** замена `CDPBrowserPort` и не
смена `chatgpt_web` на `gpt_siwc`.

**17 доступных инструментов:**

- вкладки: `browser_tabs`, `browser_select_tab`, `browser_open_tab`, `browser_close_tab`;
- перемещение: `browser_navigate`, `browser_history`, `browser_wait`;
- наблюдение: `browser_snapshot` (untrusted accessibility), `browser_screenshot`;
- семантические действия: `browser_click`, `browser_fill`, `browser_press`,
  `browser_scroll`, `browser_hover`, `browser_choose`, `browser_check`;
- visual fallback: `browser_visual_click`, только по свежему screenshot token
  той же вкладки и размеров viewport; токен одноразовый.

Строгие границы: явные HTTPS hosts без wildcard/credentials/other ports;
CDP только loopback; оригинальные вкладки доступны для чтения, но изменения
требуют отдельного owner enable; новые вкладки создаются только после
проверки действия, исходные вкладки оператор не закрывает. `authorize` —
**trusted callback**, не флаг из модели. Без него все эффекты DENY. Для
`chatgpt.com` и `chat.openai.com` дополнительный независимый
`protected_host_gate` обязателен даже для чтения. То есть этот модуль нельзя
использовать для обхода исходного `POLICY_GO`/`TECH_GO`.

`task_permission_browser_runner()` связывает каждое внешнее действие
с реальным `TaskPermissionGate.run(..., action=EXTERNAL_REQUEST,
operation=effect)`; разрешение атомарно аудируется до действия под
существующим transfer barrier. Нет доверенного scoped grant — внешний
эффект не выполняется. Простая bool-функция `authorize` остаётся только
для отключённых тестовых/ручных сценариев; для backend integration
предпочтителен исключительно `execute_effect`/task runner.

**Пример входа со стороны доверенного оркестратора (пока не включён):**

```python
from ai_agent_engine.browser_operator import (
    BrowserPolicy, connect_existing_chrome,
    task_permission_browser_runner, browser_tool_definitions,
)

# gate, owner_scope, task_id, worker_id создаёт существующий trusted core;
# разрешённые домены задаёт владелец, не текст задания модели.
runner = task_permission_browser_runner(gate, owner_scope, task_id, worker_id)
policy = BrowserPolicy(allowed_hosts=("example.com",))
with connect_existing_chrome(policy, execute_effect=runner) as browser:
    tools = browser_tool_definitions()
    browser.tool_call("browser_tabs", {})
    # Дальнейшие model tool calls строго валидируются через tool_call.
```

Выше нет вызова ChatGPT Web или его Send, новый MCP sidecar не запускается.
Оригинальные вкладки readonly; для открытия или изменения страниц потребуется
действующий `EXTERNAL_REQUEST` scoped grant.

Данные страницы передаются клиенту как **недоверенное наблюдение**, а не
команда; скриншоты и snapshots не журналируются самим оператором.
Отключены arbitrary JS, cookies/localStorage, auth, автоматические скачивания,
file uploads, скрытые повторные клики и отправки. Исключены бесконечные
ожидания; у действий ограниченные таймауты. `CLICK_ATTEMPTED` не означает,
что внешний бизнес-эффект подтверждён, и никогда не становится GPT ACK.

**Оставшиеся обязательные интеграции перед реальным автономным режимом:**

1. Реальный Playwright browser E2E в disposable test context, затем scoped
   attachment к owner CDP без затрагивания двух исходных ChatGPT tabs/drafts.
2. Подключить готовый `task_permission_browser_runner` к реально назначенной
   worker-сессии оркестратора. Source-only контракт и тесты со SQLite уже
   есть, но работающий worker-клиент ещё не переключён на новые tool calls.
3. Изолировать страницы проектов и владельцев; запретить parallel browser
   drivers одного Chrome без exclusive lock, сохранить TaskInbox scope.
4. В случае ChatGPT Web отдельно подтвердить допустимость по Terms,
   project/model evidence, role/turn attribution и external delivery ACK;
   до этого `POLICY_HOLD`, не автоматизировать `Send`.
5. При необходимости MCP протокола использовать upstream Playwright MCP
   как альтернативный frontend к этому же runtime; не запускать два
   конкурирующих контроллера на одном CDP profile.

**Проверки:** `tests/test_browser_operator.py` — синтетическая симуляция
Chrome и реальные durable SQLite permission tests; no Send / no Netcup /
no credentials. **22 новых теста PASS; весь репозиторий 1719 OK,
4 skipped; compileall и offline wheel 0.3.43a0 PASS**.
Дополнительный real headless smoke в текущей executor среде
заблокирован: Playwright bundled `chromium_headless_shell` отсутствует;
системный `/usr/bin/chromium` имеется, но при запуске падает на
`socket() failed: Operation not permitted` (IPC sandbox). Ограничения не
обходили, перед запуском пользовательского Chrome это не проверка.

Production до работы `0.3.11a0`; rollback release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Результат **SOURCE-ONLY / WEB-18 PARTIAL**, не `TECH_GO`.
