# HANDOFF — 2026-11-23 — WEB-18 browser MCP

**WEB-18, 23.11.2026 — candidate 0.3.51a0 SOURCE ONLY; branch `web18/inprocess-owner-mcp-race-0.3.51a0`, CI pending.**
Исходный source `main` `242017914c1826a17dc45e0c6aa8a6d0d816a5f6` (`0.3.50a0`). Следующая доработка: `ai_agent_engine/browser_owner_mcp.py` позволяет доверенному коду создать MCP для *существующего* `TaskInbox` и `TaskPermissionGate` без второго SQLite writer; заранее проверяет RUNNING/worker/scope/policy/profile root, затем при каждом вызове повторяет durable проверки. Это **in-process** API, не подключение `controller.py`, который сейчас только heartbeat, и не реальный OpenAI tunnel. Не создаёт OAuth, listener, новый grant или CDP.
Убрана опасная очередь параллельных MCP команд: `BROWSER_BUSY` на второй запрос до результата первого; неопределённая мутация устанавливает session HOLD **в рабочем потоке до следующей команды**. Дополнительные regression tests на отсутствие queued второго вызова, отсутствие второго DB writer, owner/worker/TaskState и revoked grants. Полный CI пока не подтверждён; исходники только branch.
Production и Netcup не тронуты. Последняя ранее подтверждённая live `0.3.11a0`, live rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, текущий live read отсутствует. Без авторизованной связки ChatGPT Plugins + Platform Tunnel + процесса владельца DB WEB-18 остаётся `[ ] PARTIAL`; consumer ChatGPT Web Send/ACK = `POLICY_HOLD`. Следующее действие: CI, проверка main, PR merge при успешных Linux/Chromium, обновление handoff фактическими результатами.

## Статус
- **Последние исходники в main:** `0.3.50a0`, кодовый коммит `b5b3d392370daabc6e375703fff1d1805c512617`. Предыдущий source commit (ориентир для revert) `0ae6d07b13deb27763de4a6ae1a3c7e0828dec63`. Историю старых handoff см. в Git.
- **Production НЕ менялся:** последняя ранее подтверждённая версия `0.3.11a0`, rollback release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Текущая live версия непосредственно не перечитывалась.
- **WEB-18:** `[ ] PARTIAL`. Consumer ChatGPT Web Send/ACK остаётся `POLICY_HOLD`.

## Что реализовано
- Playwright/CDP `BrowserOperator`: 17 безопасных операций, точные URL-prefix, защита оригинальных вкладок, snapshot/PNG/one-shot визуальный клик, проверка hash/TTL, durable task grants.
- `browser_chatgpt_mcp.py`: MCP v2 tools с приватным PNG и отдельным egress-разрешением; single worker thread, запрет повтора после неизвестного эффекта. В `0.3.49a0` добавлен runner по stdio.
- `0.3.50a0`: **запускаемый synthetic-only pilot** `python -m ai_agent_engine.browser_mcp_pilot --confirm-synthetic-only` (Linux + Chromium + optional packages `chatgpt-mcp,web`). Отдельная временная SQLite RUNNING задача с тестовыми grants, приватная lease, новый headless Chromium, две route-fulfilled synthetic HTML-страницы, любые остальные page requests abort. Не подключает реальные owner БД/CDP/браузер/сайты. Сохраняет исходный тестовый draft и не подтверждает TaskInbox ACK.
- Принят [PR #111](https://github.com/vl-ktk/ai-agent-engine/pull/111). [CI #45135097873](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45135097873): MCP stdio → **отдельный реальный Chromium** → PNG → клик → DOM-result PASS, Linux 3.11/3.12/3.13 PASS, wheel/build PASS. Windows FAIL: существующая несовместимость POSIX/`fcntl`; общий workflow **FAIL**, не объявлять полностью зелёным.

## Не сделано и следующие шаги
1. Нет `tunnel_id`, Platform Tunnels permissions/runtime key, реального `tunnel-client`, установленного custom MCP plugin в ChatGPT. Нужна явная настройка/подключение владельцем в ChatGPT web, без публичных входящих портов; ничего платного не запускать.
2. Нет настоящего owner-specific factory, live CDP и общего controller ingress. **Нельзя запускать второй TaskInbox на живой БД:** `SQLiteTaskStore` держит эксклюзивный POSIX `flock`. Для первой внешней приёмки используйте только synthetic pilot через Secure MCP Tunnel; потом проектируйте интеграцию внутри единственного процесса-держателя DB.
3. Не делать Send/ACK на consumer ChatGPT Web и не менять рабочие вкладки, секреты, production/Netcup без отдельной проверки и разрешений. Все результаты synthetic smoke не считать подтверждением автономной работы подписки.
4. Инструкция и риски: `infra/orchestrator/WEB18_PRIVATE_MCP_TUNNEL.md`. Сверить GitHub main и эту записку перед следующими изменениями.
