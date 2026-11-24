# HANDOFF — WEB-18 / 7.11 — 24.11.2026 — SEND-ONLY + MCP callback

## Задача
По поручению владельца обновлён план, **не код**: обычный GPT1 → MCP → Netcup ядро → диспетчер только отправки → обычный GPT2 → собственный MCP callback результата → ядро → диспетчер → GPT1 → MCP receipt. Исключить браузерное считывание ответов из нового канала. [Действующий контракт](./infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md). Предыдущая редакция и полный журнал: [HANDOFF на 0bb5673](https://github.com/vl-ktk/ai-agent-engine/blob/0bb56733550d704ca939c2cdbb53389f89386c28/HANDOFF.md).

## Что уже есть (по предыдущим доказательствам)
- MCP/Netcup MessageBus/TaskInbox SQLite single writer, две route revision 1 ([#45278606195](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45278606195)), точный URL/редактор, Browser Cloud transport, durable dedupe и история. Последний rollout [#45390685414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45390685414) SUCCESS. Core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34`. Предыдущий admin gate: 1973 tests (40 optional skips).
- Код chatgpt_web_cdp.py, chatgpt_web_mail_dispatch.py, chatgpt_web_mail_worker.py, browser_runtime.py просмотрен; legacy worker использует complete → answer.text → SQLite → gpt1 mailbox, направление фиксировано. Новый режим не реализован.
- Последняя попытка реального source turn: GPT1 достиг максимальной длины; нового ответа нет. Создание замены ACTION_UNCERTAIN, без повтора. Существующий черновик сохранён, предложенный backup отклонён review, не переносить и не изменять без отдельного решения. Прежнее тестовое сообщение остаётся по последней записи PENDING/provider_ack=false; не повторять вслепую. Детали/ID в предыдущем HANDOFF.

## Следующая работа
- Начать с контракта send-only и offline теста, исключить вызов legacy browser response read в новом режиме.
- Переиспользовать MessageBus MCP инструменты, связать receipt/result/ACK с исходной задачей, двусторонняя scoped адресация, persistent dispatcher и restart.
- Ротация в том же Project, checkpoint из ядра, CAS/history; проверить реальный обмен двух обычных чатов через допустимый интерфейс и затем третьего агента. Не выдавать синтетический PASS за E2E. WEB-18/7.11 [ ] PARTIAL, WEB-19/20 открыты.
- Не обходить ограничения сервиса или интерфейса; подтверждение допустимости автономного ввода не найдено, ранее заявленное владельцем отдельное разрешение OpenAI независимо не проверено. Offline работу не блокировать общими предположениями.

## Проверки и откат этой редакции
Документационная правка; прежний источник `0bb56733550d704ca939c2cdbb53389f89386c28`, для отката документации — revert нового коммита, без изменения runtime и рабочих данных. Netcup в этой задаче не проверялся напрямую; deployment, secrets, routes, рабочая SQLite и код не менялись. Галочки 11 этапов/169 подпунктов сохраняются. Перед будущим deploy сверить актуальные live версии, тесты и rollback.
