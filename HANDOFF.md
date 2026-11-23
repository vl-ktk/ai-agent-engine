# HANDOFF — 2026-11-23 — WEB-18 browser MCP

## Последний результат
- Source `main`: **`0.3.51a0`**, кодовый squash-коммит `6986a914d4c1aaee816a8b132fb40a1110268a8a` из [PR #112](https://github.com/vl-ktk/ai-agent-engine/pull/112). Предыдущий source `242017914c1826a17dc45e0c6aa8a6d0d816a5f6` для проверенного revert (НЕ force push).
- GitHub [CI #45136822090](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45136822090) для PR: MCP v2 **15/15 PASS**, private stdio MCP PASS, реальный disposable Chromium PASS (включая отдельный subprocess), package wheel/build/install PASS; Linux Python 3.11/3.12/3.13 PASS. Windows 3.12 FAIL на старой POSIX-only совместимости (напр. `fcntl`); общий CI status **FAIL**, не называем полностью зелёным.
- Production не менялся, прямой live check не проводился. Последняя **ранее подтверждённая** версия `0.3.11a0`, прежний live rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
- WEB-18 `[ ] PARTIAL`; consumer ChatGPT Web Send/ACK `POLICY_HOLD`.

## Изменения 0.3.51a0
1. `ai_agent_engine/browser_owner_mcp.py`: `bind_owner_browser_session` и `create_inprocess_owner_browser_mcp` используют **уже открытый** `TaskInbox` и `TaskPermissionGate` того же доверенного процесса. Проверяют RUNNING task, assignment, worker, scope, точные URL, приватную lease; lazy browser connect. Не открывают вторую DB, не делают нового grant, не запускают listener и не исполняют browser до доверенного tool call. Отзыв разрешений и окончание task блокируют последующие вызовы.
2. `BrowserMCPBridge` теперь допускает один in-flight MCP tool call. Второй получает `BROWSER_BUSY`, не попадает в очередь; unknown side effect устанавливает `BROWSER_OUTCOME_UNCERTAIN` внутри worker до следующей операции. Отмена тоже блокирует сессию. Протокольный тест доказывает отсутствие второго эффекта.
3. Сохраняется source-only pilot `python -m ai_agent_engine.browser_mcp_pilot --confirm-synthetic-only`: отдельная тестовая SQLite с новыми grants, headless Chromium, только две synthetic HTML route pages. Нет реального пользовательского Chrome/CDP и ChatGPT Web Send.

## Границы и следующий исполнитель
- `controller.py` в текущем исходнике только heartbeat, **не** владелец TaskInbox. In-process binding пока API для доверенного owner-task process, но не развернутый живой transport. Не запускать независимый TaskInbox поверх уже занятой SQLite: `flock` эксклюзивен.
- Реального OpenAI Secure MCP Tunnel нет: `tunnel_id`, runtime ключ и Platform Tunnels permissions отсутствуют/не проверены, ChatGPT custom plugin не подключён. Удалённый auth/owner ingress в процесс единственного DB writer не сделан. Для первой живой приёмки использовать synthetic pilot только после отдельной авторизации Platform/workspace и выбора доверенного host; секреты не записывать в GitHub/чат. Источник: `infra/orchestrator/WEB18_PRIVATE_MCP_TUNNEL.md`.
- Никакого production/Netcup, рабочих вкладок, секретов, платного inference и обхода ChatGPT Web policy в этом шаге. Работа продолжается в WEB-18 до подтверждённого live ChatGPT ↔ MCP ↔ browser с owner consent.
