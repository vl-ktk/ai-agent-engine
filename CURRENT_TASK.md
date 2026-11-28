# CURRENT_TASK — единственная активная задача разработки

Обновлено: 28.11.2026. Репозиторий: vl-ktk/ai-agent-engine. Документ — оперативная карточка, а не новый генеральный план, CORE или набор ограничений.

## Текущий пункт

**2.21 — Восстановление незавершённой задачи диспетчера после рестарта. OFFLINE PASS; live pending.**
Прогресс: 30/121 (24,79%); этап 2: 20/23.
Источник требований: [IMPLEMENTATION_ROADMAP.md](./IMPLEMENTATION_ROADMAP.md), 2.21. История: [HANDOFF.md](./HANDOFF.md). Реестр: [STATUS_REGISTER.md](./docs/STATUS_REGISTER.md). Утверждённый GPT DEVELOPMENT CORE v3.1.

## Цель и критерии

Переиспользовать durable journal/recovery 2.4/2.9; проверить fixture до отправки, UNKNOWN_SEND и после callback; для live на текущей версии после 2.14 и допустимого согласованного сценария зафиксировать IDs и состояние одной незавершённой безопасной задачи, выполнить один разрешённый рестарт службы, считать очередь/журнал/health, восстановить обработку без слепого повтора. Закрытие: тот же task ID, один корректный terminal result, ноль дублей, сохранённая очередь и рабочие MCP; UNKNOWN_SEND не повторяется без доказательства NOT_SENT. Не рестартовать завершённую цепочку ради галочки. Восстановление всего плана относится к 4.9; job runtime — 7.17.

## Фактическая точка остановки

- 2.20 принят в scope offline + реальной owner-operated смены чата на .77, без ручного копирования контекста владельцем. Реальный task/correlation msg_2f6bf4051b684322adfe74566c9fb97b, gpt1 revision 2→3, generation 2, actual Workers result 240, replay RESULT_RECORDED. Подробные доказательства и ограничения в HANDOFF. Не повторять смену чата, не создавать новых чатов ради 2.21.
- Production Netcup .77 addon d56118d6de2d3743cd98a1da1c480a12b5bd40c2, rollback .76 8ea0c666fc40115834307874a660b8d1a93cb82a, core 0e04af007375d82daf8f7d3b36c71abb0c784e0b. Activation #46147668243 ACTIVATED_PASS, CI #46146662177 4/4, 2418 tests OK (87 skipped).
- Owner browser task for 2.20 ended. Verify fresh status before live action. No restart or new assignment for 2.21 yet. Earlier evidence reconciliation on 2.21 was read-only, not an acceptance.
- Next: reconcile existing journal/recovery fixtures and prior restart receipts against 2.21; determine exact remaining live gap and permitted restart interface. Use existing owner-admin/recovery channel, don't add new components, don't repeat tests or restart completed work. No restart without a suitable unfinished scoped test and required owner authorization. No blind retry of unknown operations.

## 28.11.2026 — аудит перед началом 2.21

- 2.9 уже реализован и принят OFFLINE 24.11.2026 (commit f1508d4df2e06a14912e3085097925368993ead1, durable SendRecovery); не разрабатывать повторно. Свежая сверка фактического журнала Python 3.11 CI #46146662177 job 140984135226 на активном релизе .77: test_restart_before_first_send_and_submitted, test_unknown_fence_before_send_is_not_replayed, test_callback_durable_then_reverse_and_complete, test_correlated_round_trip_survives_restart_without_duplicate_delivery, test_crash_restart_keeps_unknown_fence_and_grant, test_recovery_admits_once_and_resumes_after_reopen, test_chain_recovery_between_cycles_uses_existing_review_receipt и test_event_replay_after_progress_before_ack_has_no_duplicate — все ok. Offline требования 2.21 покрыты, повторные тесты/код не нужны.
- Исторические реальные restart-операции: commits de55e994f8cf1ff4eadf0f322f5446eedc286956 / b8f6d5c517966818d3ef88ba17a5cd75be0d0f00 (web18_guarded_restart_acceptance.py: конкретный owner browser task, состояние HOLD, PID/health/tabs, не результат Workers); e459279db163e2976417d7ef680ae486b046a899 (web18_upgrade_mail_mcp.py: legacy message_send/receive/ack/reply через service restart, не новый capability-only dispatcher). Это проверенные источники исторических сценариев, не доказательство actual Workers terminal result после рестарта текущей версии; новых исторических live receipts не найдено. Последняя .77 activation #46147668243 восстановила health без тестового pending assignment; 2.20 новый тест был создан после активации. Нельзя засчитывать эти разрозненные доказательства за полный 2.21.
- Fresh owner MCP status IDLE. Только оставшийся live acceptance: одно тестовое незавершённое capability assignment, зафиксировать IDs/состояние до и после одного отдельно разрешённого рестарта ae-web18-browser.service, подтвердить health, тот же task/correlation/один actual Workers result и отсутствие duplicate dispatch. Не перезагружать VPS, не менять код или конфигурацию ради приёмки; сохранить остальные задачи. Никакого нового рестарта/назначения в этом аудите. Не закрывать 2.21 до доказательства либо решения владельца об изменении критерия.

## Порядок работы с карточкой

- При продолжении или новом чате прочитать эту карточку, соответствующий пункт ROADMAP, актуальный HANDOFF и при необходимости STATUS_REGISTER. Сверить код/ветку/CI и факты; при расхождении восстановить состояние по доказательствам, не считать карточку выше утверждённого плана.
- Самостоятельно подобрать релевантные инженерные Skills и инструменты, использовать существующие решения и выполнить следующий конкретный технический шаг. Обычные внутренние решения в утверждённом scope не требуют дополнительных согласований.
- Не менять цель, критерии, архитектуру, очередность или набор постоянных компонентов без решения владельца. Не вводить новые произвольные ограничения. Существующие требования к разрешениям, безопасности, секретам и production остаются без изменений.
- После содержательного рабочего прохода обновить эту карточку: фактический результат, доказательство, остаток и следующее действие. История и детальные доказательства остаются в HANDOFF/STATUS_REGISTER, не дублировать их целиком.
- До подтверждённого выполнения критериев 2.21 не переходить к 2.22 или другим пунктам, даже независимым. Изменить очередность может только владелец. Если дальнейшее выполнение невозможно, сообщить конкретный блокер, не имитировать продвижение.
- После завершения пункта отметить его в ROADMAP и STATUS_REGISTER, записать доказательство в HANDOFF и заменить содержимое CURRENT_TASK на следующий пункт утверждённой очереди.
- Краткий отчёт владельцу: **Сделано / Проверено / Осталось / Прогресс**. Не считать число коммитов, тестов или обновлений документов процентом завершения.

