# CURRENT_TASK — единственная активная задача разработки

Обновлено: 28.11.2026. Репозиторий: vl-ktk/ai-agent-engine. Документ — оперативная карточка, а не новый генеральный план, CORE или набор ограничений.

## Текущий пункт

**2.20 — Непрерывность задачи при смене обычного чата. PARTIAL.**
Прогресс: 29/121 (23,97%); этап 2: 19/23.
Источник требований и очередности: [IMPLEMENTATION_ROADMAP.md](./IMPLEMENTATION_ROADMAP.md), пункт 2.20.
Источник технической истории: [HANDOFF.md](./HANDOFF.md).
Реестр принятых результатов: [STATUS_REGISTER.md](./docs/STATUS_REGISTER.md).
Правила работы: утверждённый владельцем GPT DEVELOPMENT CORE v3.1 в контексте проекта.

## Цель и критерии завершения

При смене обычного чата логический агент и его незавершённая задача сохраняются, новый чат получает необходимый рабочий контекст и продолжает выполнение той же задачи через существующее ядро и Workers. Целевой автоматический цикл должен работать без ручного копирования контекста владельцем. Используется утверждённая архитектура; конкретные live-операции выполняются в рамках уже согласованных полномочий и доступных интерфейсов.

Приёмка пункта 2.20 — по исходным критериям генерального плана: тот же agent_id, task_id и корреляция; revision ровно +1; сохранены прежний маршрут и исходный черновик; нет потерянных или дублированных задач; проверены scope/срок нового допуска и ограничение прежнего; получен фактический MCP receipt. Не выдавать отдельные исторические live-тесты или синтетические сценарии за подтверждение полного автоматического цикла.

## Фактическая точка остановки

- [Draft PR #257](https://github.com/vl-ktk/ai-agent-engine/pull/257), ветка dev/2-20-capability-checkpoint, проверенный head `38461be6e78d45a936c1e5113203f41ae2b6772d`. Не слито в main, не развёрнуто на сервере; независимое ревью не проведено.
- [CI #46140924919](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46140924919): 4/4 success, Python 3.11 — 2413 tests, 82 skipped; 74 MCP SDK tests и 2+2 disposable Chromium tests — PASS. Проверен scoped checkpoint context через task_read в тестовом successor, stable task/correlation и receipt; контекст чужой задачи не возвращается.
- Реализованы и проверены checkpoint текущих durable assignments, route CAS, сохранение истории, защита от дублирования, продолжение задачи без ранее выданного допуска и отдельно восстановление явно отозванного ручного допуска, scoped выдача контекста через Workers. Это offline/SDK acceptance, не live acceptance всего 2.20.
- Историческое реальное создание successor и bootstrap: [345a21c](https://github.com/vl-ktk/ai-agent-engine/commit/345a21c18caa5649070a6d791a5875dc608cabe5). Историческая реальная смена маршрута и отдельные результаты: [2e3cc5f](https://github.com/vl-ktk/ai-agent-engine/commit/2e3cc5fbce564b120d8bc700a24e165859475e61). Эти отдельные результаты не повторять без конкретной необходимости.
- Последняя документированная рабочая версия Netcup: 0.3.75a0, rollback 0.3.74a0; актуальное состояние проверять непосредственно перед live-действием. Последнее наблюдение owner runtime — IDLE. Не считать это новой проверкой здоровья всего сервера.

## Последний рабочий проход — интеграция owner dispatch

- 28.11.2026: в действующем owner MCP `browser_dispatch_capability_task` ранее вызывался обычный dispatch (expected_generation=0); после проверенной ротации ранее отозванный вручную допуск блокировал продолжение, хотя синтетический механизм это уже поддерживал.
- RED: [50d6f69](https://github.com/vl-ktk/ai-agent-engine/commit/50d6f6968eead2fedf3709134f49396578ff42d6), [CI #46142126301](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46142126301), wheel job 140970152883: 75 tests, 1 error, новый тест `test_protocol_rotation_continues_revoked_manual_grant` фактически получил CAPABILITY_DISPATCH_HOLD. Это конкретный разрыв в owner/Workers протоколе, а не повтор старого fixture.
- В существующей ветке PR #257 кандидат [1a9072b](https://github.com/vl-ktk/ai-agent-engine/commit/1a9072b38a1561f0eb0dc07e27474e4c5e2c0098): общий scoped lookup текущего successor checkpoint, проверка совпадения evidence с отозванным generation в той же транзакции, вызов checkpointed dispatch только из существующего owner browser path. Обычный dispatch и запрет повторов сохранены. Добавлен отрицательный тест изменения generation после ротации. Без новых таблиц, MCP tools, библиотек или изменения прав.
- [CI #46142249268](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46142249268) для точного нового head: шаг Verify actual MCP browser protocol with real SQLite grants (job 140970549712) завершён success; полная матрица 4/4 success подтверждена повторным чтением CI, обе новые MCP regression проверки прошли. Проверено чтение исходников и diff, независимое ревью не проведено. Локальный git checkout недоступен (DNS github.com), использован GitHub MCP и CI. Production не изменён; не выполнялись live browser operations, выдача допусков реальным задачам или deployment.
- Исторический фактический способ создания successor ([345a21c](https://github.com/vl-ktk/ai-agent-engine/commit/345a21c18caa5649070a6d791a5875dc608cabe5)) — отдельные разрешённые owner-directed действия в UI, а не live implementation SyntheticCreatePort. Автоматический захват актуального рабочего контекста по-прежнему отсутствует; готовый checkpoint_id требуется в owner rotation. Официальный MCP Events не документирует активацию обычного чата (https://developers.openai.com/plugins/build/mcp-events); не подменять архитектуру Work/dots и не автоматизировать обход подтверждений.
- Следующее конкретное действие: проверить точный новый CI (включая положительный и отрицательный owner/Workers regression), исправить измеренный дефект если есть, затем подключать существующий механизм capture к разрешённому реальному handoff/созданию successor. Полная приёмка 2.20 и независимое ревью ещё открыты.

## 28.11.2026 — capture при существующей owner rotation

- Используется уже подтверждённая owner-directed смена чата Netcup; не считать создание чата отсутствующей возможностью. Существующая `browser_rotate_registered_chat` принимала только заранее созданный checkpoint_id. Новый opt-in `handoff` передаёт проверенный вызывающей стороной контекст (instructions/summary/task_context) с source_sha256 прямо в существующую операцию. Внутри прежнего leased browser path и writer lock проверяется выбранный successor, сохраняется текущий checkpoint через SendCheckpointStore.capture, затем существующий route CAS/rotation journal. Ответ возвращает checkpoint_id; следующий штатный dispatch и Workers task_read используют существующую привязку. Режим готового checkpoint_id сохраняется. Новый плагин, таблица, браузерный механизм, изменение прав не добавлены.
- RED [d64420e](https://github.com/vl-ktk/ai-agent-engine/commit/d64420eef1de25a9c5a2d24c721a6de6d43c2007), [CI #46143247329](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46143247329), wheel job 140973634213: 77 tests, один error по ожидаемой причине INVALID_TOOL_CALL (без заранее сохранённого checkpoint существующий owner tool не принимает handoff).
- Кандидат [7d0af0b](https://github.com/vl-ktk/ai-agent-engine/commit/7d0af0b951eb9d78f551f8c999d1b8f644b457e1), [CI #46143329548](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46143329548): шаг Verify actual MCP browser protocol with real SQLite grants (job 140973922729) завершён success; полная матрица 4/4 success подтверждена. Изменены browser_runtime.py, browser_chatgpt_mcp.py, task_browser_tools.py и test_browser_runtime.py. Новый тест использует тот же task/correlation, ранее отозванный допуск, checkpoint capture внутри owner MCP, реальный SDK Worker receipt; тестовый браузер disposable. Полный GREEN предыдущего кандидата подтверждён.
- Граница реализации: вызывающий trusted owner orchestration передаёт готовый структурированный handoff; автоматическое получение свежего контекста непосредственно из работающего чата и единый сценарий реального Netcup ещё не подтверждены. Не повторять историческое создание или регистрацию ради отдельной проверки. Независимое review и deployment не выполнены.
- Следующее действие: проверить exact head CI, затем использовать уже имеющийся механизм owner-directed creation/selection вместе с capture/rotation/dispatch на текущем approved scope; получить реальный receipt. Не считать отдельные исторические live-тесты за единый сценарий.

## 28.11.2026 — handoff из результата самого агента

- Переиспользованы существующие Workers task_submit/task_collect и result_digest. Агент возвращает структурированный рабочий контекст в отдельном служебном назначении, исходная задача не завершается. Owner-оркестратор передаёт существующему browser_rotate_registered_chat только handoff.receipt_task_id и одобренный result_digest как source_sha256, без ручного копирования контекста.
- RED [f3731bc](https://github.com/vl-ktk/ai-agent-engine/commit/f3731bc39bd763b1cde9af814751299c120367c8), [CI #46143554070](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46143554070): job 140974575676, 78 tests, 1 error INVALID_TOOL_CALL в новом test_protocol_rotation_uses_agent_handoff_receipt; остальные ранее проверенные пути не заменяются.
- Кандидат [600a969](https://github.com/vl-ktk/ai-agent-engine/commit/600a96910978677723ad376c6c68f772b43ebee9), [CI #46143634185](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46143634185): 4/4 success; 2417 tests OK (86 skipped), 78 SDK MCP tests and 2+2 Chromium tests PASS. Существующий owner rotation получает durable result на том же writer, сверяет recipient/peer, тип result, точную одобренную контрольную сумму, исходную revision, затем сохраняет текущий checkpoint через существующий capture и CAS. При неверной сумме HANDOFF_RECEIPT_DENIED, маршрут не изменяется. Нет новых инструментов Workers, прав, плагинов или таблиц.
- Тест проверяет реальный SDK Worker task_submit → owner task_collect → rotation по receipt ID/digest → owner dispatch → Worker task_read/task_submit → итоговый receipt, без копирования handoff в параметры ротации. Браузер в тесте disposable. Не считать это live-обменом.
- Следующее действие: подтвердить CI на точном head, review интеграции, затем использовать существующий разрешённый Netcup create/select path и scoped live-приёмку. Автоматическое инициирование служебного handoff при наступлении лимита чата ещё не проверено. Production не изменён.

## 28.11.2026 — подготовка реального релиза, без новых функций

- Последний функциональный head 600a969: все 4 CI jobs success, прочитаны журналы wheel job 140974887850 (78 MCP tests и 2+2 Chromium tests) и Python 3.11 job 140974888129 (2417 tests, 86 skipped). Browser runtime фактически ответил IDLE. Не повторять уже пройденные offline регрессии отдельными задачами.
- [PR #257](https://github.com/vl-ktk/ai-agent-engine/pull/257) переведён в ready for review. Авторское ревью зарегистрировано комментарием #6097737159, независимый ревьюер недоступен; независимое одобрение не заявляется.
- Release candidate 0.3.76a0 [05f0a76](https://github.com/vl-ktk/ai-agent-engine/commit/05f0a7692afc5fb339cf765ed606ab32d27963c5), [CI #46143898562](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46143898562). Только pyproject.toml и два существующих stage/activate скрипта обновлены до новой версии и предыдущего активного SHA 06d3976debc1dbf91cbc9b2391c38036c262e06d; при откате активации восстанавливаются точные исходные байты unit только если они изменились. Не менялись функциональные файлы, workflow, права, секреты или транспорт.
- После GREEN release CI выполнить merge pinned head и один owner-admin stage request (immutable parent SHA, SHA256 точного ранее committed скрипта), прочитать STAGED_PASS; затем отдельная штатная активация с сохранением rollback, затем live-приёмка 2.20. Не менять main во время owner-admin job: workflow проверяет точный SHA main. Не повторять запрос, если результат неизвестен. Не обходить owner actor gate. Доступный GitHub MCP не перечисляет push-triggered runs без ID; публичный API проверен и недоступен через web. Production до подтверждённого ACTIVATED_PASS считать 0.3.75a0.

## 28.11.2026 — релиз 0.3.76a0 слит в main

- Release CI #46143898562 первоначально выявил одну ошибку test_version_matches_the_package_version: старый VERSION скрипта acceptance. Исправлены только version guards существующих acceptance/diagnose/composer/session скриптов. Итоговый head a599adbbfa6e73f0a60931c05de0ed98ed6a5794, [CI #46144060894](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46144060894): 4/4 success, Python 3.11 job 140976141152 — 2417 tests OK (86 skipped). Функциональный код не изменён относительно 600a969.
- PR #257 merged=true, merge SHA 1f436c5abe0871b51702549309a9762649d52597. Owner runtime IDLE. Авторское ревью было выполнено; независимого ревью нет.
- Следующее: единственный stage request существующего owner-admin канала для 0.3.76a0 с ожидаемым core 0e04af007375d82daf8f7d3b36c71abb0c784e0b и OLD addon 06d3976debc1dbf91cbc9b2391c38036c262e06d. После запроса не менять main до окончательного результата. Не считать запрос установкой. Затем separate activate и live acceptance.

## 28.11.2026 — 0.3.76a0 ACTIVE на Netcup

- Stage request c51de39b76f54ba8ad208af893bb76d0, commit fe4f434ce1dca5862c2d213689226844fc8799a0, [run #46144577218](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46144577218), job 140977680164 SUCCESS: STAGED_PASS, source 8ea0c666fc40115834307874a660b8d1a93cb82a, прежняя active .75 не изменена до активации.
- Activation request b7eb69f4452d48a78d78f67a0ea610d3, commit b66461baa7a6a78405d06a7158e69b22715b954d, [run #46144837878](https://github.com/vl-ktk/ai-agent-engine/actions/runs/46144837878), job 140978478502 SUCCESS. Actual ACTIVATED_PASS 2026-11-28T12:30:39Z: version 0.3.76a0, addon 8ea0c666fc40115834307874a660b8d1a93cb82a, rollback 06d3976debc1dbf91cbc9b2391c38036c262e06d, core 0e04af007375d82daf8f7d3b36c71abb0c784e0b. Routes preserved, config/credentials/browser grants unchanged, worker connector/reusable delivery enabled. Post-activation owner runtime responds IDLE.
- Live acceptance not yet performed. Connected owner MCP still advertises the old four-argument browser_rotate_registered_chat schema, without checkpoint_id/source_sha256/handoff. Do not invoke old route-only rotation in place of checkpoint-aware acceptance. Refresh the connector tool schema via its supported interface before live scenario. No new deployment needed merely for cached schema. Do not create test assignments or rotate an existing route until the checkpoint-aware interface is usable. No new functionality.

## Что осталось

1. Связать существующий механизм выбора/создания successor с capture актуального рабочего checkpoint и дальнейшим dispatch/continuation. Проверенный вариант ротации принимает уже созданный successor; автоматическое создание и получение актуального checkpoint из реальной незавершённой задачи ещё не доказаны. Не создавать второй механизм ротации или передачи контекста.
2. Провести ревью именно этой интеграции, устранить конкретные дефекты, проверить совместимость и необходимые тесты. Не добавлять повторные fixture-тесты ради отчёта.
3. Выполнить один согласованный сквозной live-сценарий 2.20 на Netcup после приёмки и разрешённой выкладки, проверить реальные идентификаторы, прежний маршрут, отсутствие дублей и MCP receipt. Не закрывать пункт на основании offline PASS. Не повторять неопределённые внешние действия вслепую.

**Следующее действие:** проверить доступность обновлённой схемы owner MCP, затем выполнить один owner-approved live scenario 2.20 с сохранением незавершённого task_id и actual Workers receipt. Релиз активирован, не повторять выкладку без выявленного дефекта.

## Порядок работы с карточкой

- При продолжении или новом чате прочитать эту карточку, соответствующий пункт ROADMAP, актуальный HANDOFF и при необходимости STATUS_REGISTER. Сверить код/ветку/CI и факты; при расхождении восстановить состояние по доказательствам, не считать карточку выше утверждённого плана.
- Самостоятельно подобрать релевантные инженерные Skills и инструменты, использовать существующие решения и выполнить следующий конкретный технический шаг. Обычные внутренние решения в утверждённом scope не требуют дополнительных согласований.
- Не менять цель, критерии, архитектуру, очередность или набор постоянных компонентов без решения владельца. Не вводить новые произвольные ограничения. Существующие требования к разрешениям, безопасности, секретам и production остаются без изменений.
- После содержательного рабочего прохода обновить эту карточку: фактический результат, доказательство, остаток и следующее действие. История и детальные доказательства остаются в HANDOFF/STATUS_REGISTER, не дублировать их целиком.
- До подтверждённого выполнения критериев 2.20 не переходить к 2.21 или другим пунктам, даже независимым. Изменить очередность может только владелец. Если дальнейшее выполнение невозможно, сообщить конкретный блокер, не имитировать продвижение.
- После завершения пункта отметить его в ROADMAP и STATUS_REGISTER, записать доказательство в HANDOFF и заменить содержимое CURRENT_TASK на следующий пункт утверждённой очереди.
- Краткий отчёт владельцу: **Сделано / Проверено / Осталось / Прогресс**. Не считать число коммитов, тестов или обновлений документов процентом завершения.

