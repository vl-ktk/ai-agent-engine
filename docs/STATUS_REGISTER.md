# AI Agent Engine — актуальный реестр статусов

24.11.2026. Единственные задачи и галочки — [IMPLEMENTATION_ROADMAP.md](../IMPLEMENTATION_ROADMAP.md). 10 этапов, 109 прямых задач, 10 исторически принятых групп и 7 новых завершённых задач, 92 открытых. 2.1 [x] OFFLINE PASS: 9 unit-тестов, compileall. 2.2 [x] OFFLINE CHROMIUM PASS: 8/8 тестов, compileall. 2.3 [x] OFFLINE SQLITE PASS: 11/11 тестов, compileall. 2.4 [x] OFFLINE SQLITE PASS: 11/11 новых тестов, 22/22 с routing, compileall. 2.5 [x] OFFLINE HANDLER PASS: 11/11 новых, 33/33 с routing/journal, compileall. 2.6 [x] OFFLINE HANDLER PASS: 12/12 новых, 45/45 с routing/journal/ACK, compileall. 2.7 [x] OFFLINE PASS: 10/10 новых, 55/55 с routing/journal/ACK/result, compileall. Текущий 2.8 [ ].

| Этап | Принято / всего | Статус |
|---|---:|---|
| 1. Готовая основа (историческая приёмка) | 10/10 | В прежнем объёме |
| 2. Диспетчер обычных чатов — текущий этап | 7/22 | PARTIAL, текущий |
| 3. Архитектура и права | 0/8 | Открыт; прежние наработки сохранены |
| 4. Постоянный оркестратор | 0/11 | Открыт; прежние наработки сохранены |
| 5. Единое хранилище секретов | 0/7 | Открыт; прежние наработки сохранены |
| 6. Общение, диагностика и QA | 0/11 | Открыт; прежние наработки сохранены |
| 7. Интеграции и рабочая панель | 0/12 | Открыт; прежние наработки сохранены |
| 8. Память, школа и университет | 0/14 | Открыт; прежние наработки сохранены |
| 9. Пилот и приёмка | 0/9 | Открыт; прежние наработки сохранены |
| 10. Финальный город агентов | 0/5 | Открыт; прежние наработки сохранены |

Последняя документированная база: core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34`. [Rollout #45390685414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45390685414); 1973 теста с 40 optional skips — прежний admin gate. Контракт 2.1: 9 unit-тестов. Порт 2.2: 8 тестов в реальном disposable Chromium 144 на локальной HTML fixture, без сетевых запросов. 2.3: 11 тестов с SQLite in-memory, реальными исходниками MessageBus, реестра и send-only контракта (blob SHA совпадают с main). 2.4: durable journal, file-backed SQLite, аварийный exit после синтетического эффекта, повтор заблокирован. 2.5: correlated mailbox ACK через существующие MCP handlers в тестовой обвязке, file-backed SQLite; host single-agent binding требуется для send-only. SDK/wire и живой chat identity не проверены. 2.6: result/error через message_send с in_reply_to/correlation_id, durable запись в существующую очередь, один terminal результат после ACK, повтор по прежнему request_id. 12 новых offline handler тестов. 2.7: обратная доставка существующего result/error через send-only port, конечный correlated ACK, без новой записи и без повторной отправки после рестарта. 10 offline tests. Полный регресс, wheel и live выкладка не выполнялись.

GPT1 capped, создание замены ACTION_UNCERTAIN, черновик сохранён; полного E2E нет. Legacy worker считывает ответы; контракт send-only, синтетический Chromium-порт и универсальный read-only resolver реализованы; durable claim реализован офлайн; live-порт и интеграция ещё не реализованы. Netcup непосредственно не перепроверялся. [Полный прежний реестр доказательств](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/docs/STATUS_REGISTER.md), [старый roadmap](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/IMPLEMENTATION_ROADMAP.md), [предыдущий HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/HANDOFF.md) сохранены в Git. Старые закрытия сгруппированы без повышения уровня приёмки; открытые работы перенесены в новые прямые задачи.
