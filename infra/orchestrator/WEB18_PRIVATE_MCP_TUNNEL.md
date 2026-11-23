# WEB-18: приватный MCP stdio и Secure MCP Tunnel — source-only pilot

## Продолжение WEB-18, 23.11.2026: owner TaskInbox binding / 0.3.51a0

`ai_agent_engine/browser_owner_mcp.py` добавляет
`create_inprocess_owner_browser_mcp(inbox, scope, ..., permission_gate, policy,
browser_lock_root, browser_lock_name)` для **уже открытой** доверенным
исполнителем `TaskInbox` / `SQLiteTaskStore`. Не создаёт вторую SQLite DB,
не мигрирует её, не выдаёт разрешения и не открывает порт. Сразу проверяет
конкретного RUNNING task, worker, scope, существующий gate и приватный lease;
при каждом фактическом MCP вызове повторно проверяет состояние задания и
гранты. Реальный browser connect ленивый, исключительно в доверенном
потоке рабочего MCP bridge.

Этот метод предназначен для **in-process** владельца единственного
SQLite writer. Он не делает `controller.py` владельцем TaskInbox:
`controller.py` в исходнике пока только heartbeat. Нельзя подменить это
запуском второго SQL writer из `tunnel-client --mcp-command`. Для live
требуется отдельно спроектированный аутентифицированный owner-only ingress
в процесс, владеющий DB. Никакой consumer ChatGPT Web Send.

Защита MCP bridge: параллельные запросы не ставятся в очередь до
подтверждения предыдущего результата; во время выполнения второй получает
`BROWSER_BUSY`. При неопределённом эффекте рабочий поток немедленно
устанавливает `BROWSER_OUTCOME_UNCERTAIN` до следующего запроса, включая
гонку отмены. Новый тест проверяет, что второй клик не исполнился.
Не считать это доказательством реального Tunnel/owner-CDP.

Версия исходников: `0.3.49a0`. Этот документ **не является отчётом о реальной связке** ChatGPT/Chrome, не разрешает обращение к consumer ChatGPT Web и не включает production.

## Решение

Официальный Secure MCP Tunnel от OpenAI поддерживает запуск приватного MCP server **через stdio** из `tunnel-client`. Входящий сетевой порт не требуется: `tunnel-client` устанавливает исходящее TLS-подключение к OpenAI, получает MCP-вызовы, направляет их в подконтрольный процесс и возвращает результаты. Не нужно писать свой внешний OAuth-сервер только ради транспорта. Но это **не замена** разрешений внутри нашего TaskInbox и разграничения пользователей.

Источники (проверены 23.11.2026):
- https://developers.openai.com/api/docs/guides/secure-mcp-tunnels
- https://developers.openai.com/api/docs/guides/custom-mcp-server
- https://github.com/openai/tunnel-client/blob/master/docs/onboarding.md

В `ai_agent_engine/browser_chatgpt_mcp.py` добавлена экспортная функция
`run_private_browser_mcp_stdio(trusted_session_factory)`, которая создаёт
наш существующий 17-tool `MCPServer` и запускает **только stdio**. Она
**не строит** `trusted_session_factory`: его выдаёт уже доверенный
оркестратор для одного RUNNING task, owner, project, worker, точных URL
prefix, SQLite grants и Chrome profile lease. Модель не может выдать себе grant.

Пример для уже существующего доверенного *приватного* launcher:

```python
from ai_agent_engine.browser_chatgpt_mcp import run_private_browser_mcp_stdio

# Это не публичная конфигурация: фабрику создаёт доверенное ядро после
# проверки assigned RUNNING task и конкретного разрешённого CDP/profile.
factory = trusted_owner_orchestrator_session_factory()
run_private_browser_mcp_stdio(factory)
```

Это API contract, а **не** готовый импортируемый `trusted_owner_orchestrator_session_factory`: под него нужно обеспечить реальную привязку owner TaskInbox и CDP на целевом host. Не выдавать production-ready статус без live evidence.

## Отдельная проверка stdio без доступа к пользователю

`python -m unittest tests.test_browser_chatgpt_stdio -v` при установленном
optional SDK `mcp==2.3.0`. Поднимает **отдельный subprocess**,
синтетический SQLite RUNNING task, fake Chromium с PNG и grant. Проверяет
17 tools, out-of-scope denial, observe/image, click и replay hold.
Фикстура `tests.web18_mcp_stdio_fixture` отказывает в запуске без
`AE_WEB18_TEST_STDIO=1`; она не находит и не трогает настоящий Chrome.

В GitHub CI тест встроен в Ubuntu `package-build`, после MCP in-process
test и до реального disposable Chromium smoke. Этот новый тест доказывает
работоспособность транспорта stdio и интеграции с MCP, **но не**
доказывает подключение по настоящему OpenAI Secure MCP Tunnel.

## Ограничение runtime владельца SQLite

В существующем ядре `SQLiteTaskStore` требует **эксклюзивный
POSIX `flock`** на реальную БД задач. Два независимых процесса
`TaskInbox` **не могут безопасно открыть одну и ту же базу** одновременно.
Следовательно, нельзя запускать `tunnel-client --mcp-command` с новой
копией работающего TaskInbox поверх production. Для первого приватного
stdio-теста используются **новые одноразовые SQLite и браузер**.
Для реального owner-пилота доверенный factory должен владеть *своим*
тестовым изолированным task store, либо MCP endpoint должен жить **внутри
уже действующего owner-controller процесса**, используя тот же Inbox и
подтверждённую задачу. Последний вариант требует отдельного IPC/HTTP
owner-only ingress и тестов, здесь **не реализован**.
Никаких попыток перехватить `flock`, открыть live DB параллельно,
перезапустить работающий controller или мигрировать рабочие данные.

## Следующий уровень теста: исполняемый disposable Chromium pilot (0.3.50a0)

В package есть отдельный **демонстрационный** MCP-сервер:

```bash
python -m ai_agent_engine.browser_mcp_pilot --confirm-synthetic-only
```

Ему нужны Linux, установленный Chromium или Google Chrome, а также
опциональные Python-пакеты `ai-agent-engine[chatgpt-mcp,web]`.
Без явного `--confirm-synthetic-only` CLI отказывает в запуске.
Этот модуль не запрашивает реальные owner credentials/task IDs,
не открывает реальный Chrome CDP, не принимает путь до рабочей БД.
При старте **внутри одного процесса** создаются исключительно
временная `TaskInbox` с SQLite, `OwnerScope("synthetic-owner")`,
синтетическая RUNNING задача, конкретные `ActionGrant`, отдельный
приватный browser lease и новый headless Chromium. Весь HTTP(S)-трафик
страниц Chromium через Playwright `context.route("**/*")` либо
отдаёт **только** две фиксированные HTML-страницы
`https://example.com/project-a/{original,new}`, либо запрещается.
Нет доступа к рабочим сайтам/сессиям и автоматической отправки ChatGPT.

Полный CI сценарий `tests.test_browser_chatgpt_stdio_chromium` запускает
именно этот CLI в **дочернем процессе через настоящий MCP stdio**,
проверяет 17 tools, защиту оригинальной вкладки, запрет других URL,
настоящий PNG из Chromium, визуальный клик, повторный HOLD,
DOM-result `Clicked once`, закрытие только управляемой вкладки
и сохранение исходной. Внутри пилота дополнительно проверяются
сохранность исходного черновика, единственный оставшийся оригинал
и отсутствие TaskInbox ACK. Сценарий opt-in только на disposable
Linux CI runner с `AE_WEB18_CHROMIUM_SMOKE=1`.

Такой CLI подходит для **первой ограниченной проверки OpenAI Tunnel ↔
реальный ChatGPT ↔ MCP ↔ Chromium**, но это всё ещё *синтетические данные*.
Он не является реальным owner-specific factory, не интегрирован в работающий
controller и не доказывает наличие доступа/прав OpenAI Platform. Привязку
к рабочим аккаунтам не делать до отдельной review/authorisation.

## Дальнейшая настоящая настройка (не выполнена)

1. На правильном *личном Platform organization / ChatGPT workspace* проверить разрешения `Tunnels Read+Manage` на создание и `Tunnels Read+Use` на запуск. Проверить, доступна ли вкладка `Add custom MCP server → Tunnel`.
2. На изолированном, согласованном хосте создать owner-specific
   `trusted_session_factory` для одного тестового RUNNING task и
   браузерного CDP; не открывать реальные ChatGPT consumer tabs.
3. Создать tunnel_id в OpenAI Platform tunnel settings и ограниченный runtime API key `Tunnels Read+Use`. Ключ требует доступа к OpenAI Platform, **но не является вызовом платного inference API**. Стоимость/плановые права не подтверждены; расходы не разрешены.
4. Доверенный оператор запускает `tunnel-client help quickstart`, затем
   `tunnel-client init` с `--sample sample_mcp_stdio_local`,
   `--tunnel-id` и `--mcp-command` (приватный Python launcher), потом
   `tunnel-client doctor --profile <profile> --explain` и
   `tunnel-client run --profile <profile>` по документации. Не вшивать
   токены в репозиторий, параметры запуска, историю команд или артефакты.
5. В ChatGPT **web** открыть Plugins → Add custom MCP server → Tunnel,
   выбрать привязанный tunnel и подтвердить подключение. Приёмка:
   `browser_tabs`, `browser_open_tab` на одноразовой странице, PNG
   `browser_observe`, `browser_visual_click`, после — проверка DOM и
   отсутствия TaskInbox ACK/ChatGPT Web Send.
6. Запись owner evidence, release SHA, CI и rollback, только после этого
   принимать решение о следующем шаге. Сессия ChatGPT управляет MCP tools
   в одном разговоре; это **не** автономный круглосуточный агент.

## Границы безопасности

- Только доверенный процесс / stdio канал; никакого публичного listener.
- Нет передачи cookies, произвольного JS, секретов, паролей, shell или storage.
- Обязательные durable `EXECUTE_TOOL` / `EXTERNAL_REQUEST` grants и URL scope.
- Защита owner draft tabs, lease, одноразовый screenshot token.
- Если действие неизвестно/отменено, `BROWSER_OUTCOME_UNCERTAIN`, без повтора.
- Доступ к consumer ChatGPT Web остаётся под независимым `POLICY_HOLD`.
- Не использовать новый source-only вариант в production до отдельного поручения.
