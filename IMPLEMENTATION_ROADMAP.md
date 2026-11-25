# AI Agent Engine — единый рабочий план (24.11.2026)

**Текущий пункт: 2.12 — проверить готовность разрешённого live-канала.** Старый 7.11/WEB-18 открыт; новая нумерация его заменяет. 10 этапов, 109 прямых задач, 10 исторически принятых групп и 11 завершённых новых задач, 88 открытых задач. Нет третьего уровня или внутренних чек-листов. [Архив прежнего плана](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/IMPLEMENTATION_ROADMAP.md) и [доказательства](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/docs/STATUS_REGISTER.md): старые номера только для истории.

**Один заход:** одна строка = один проверяемый результат, проверка и запись версии/отката. Если доступ, внешняя приёмка или разрешение отсутствуют, фиксировать BLOCKED/PARTIAL, не обещать завершение независимо от обстоятельств. Следующая строка после закрытия или согласованной отсрочки. Не повторять доказанные исторические проверки. Тесты входят в задачу; общая приёмка проверяет интеграцию. Без отдельного согласия не создавать расходы, менять секреты/права, удалять рабочие данные или выкладывать production.

**Архитектура:** обычный GPT → MCP → ядро Netcup → диспетчер только отправки → другой GPT → MCP result → ядро → обратная доставка → MCP receipt. Без извлечения ответов браузером, без платного inference API, без Work/Dots/Codex/SIWC как подмены обычных чатов. Только допустимый интерфейс, без обхода ограничений. Допустимость автономного ввода ещё не подтверждена; офлайн разработка не блокируется. [Технический контракт](./infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md) — справочник, не план.

**Целевая схема подключения (решение владельца 24.11.2026):** один общий MCP-плагин ChatGPT для всех GPT-агентов, единое ядро Netcup и единый реестр логических agent_id. Новый агент регистрируется ядром по разрешённому назначению, получает собственную проверяемую identity и scope без создания отдельного плагина/туннеля и без изменения исходного кода. Agent_id стабилен при смене обычного чата; привязка нового маршрута подтверждается штатным способом и CAS, прежняя привязка не получает доступ автоматически. Число агентов не зашито в архитектуру; реальные ресурсы, квоты и допустимые ограничения измеряются, а не обещаются бесконечными. Механизм раздельной авторизации через общий плагин ещё не доказан: один общий owner bearer, самозаявленный agent_id, имя чата или openai/session не являются подтверждённой identity агента. Ядро должно проверять доверенное назначение/привязку и изоляцию на каждом агентском вызове; необходимый поддерживаемый способ выдачи/передачи агентской идентичности подтвердить в 2.12. Не обходить provider login/consent/ограничения. При отсутствии штатного способа — BLOCKED, не подменять схему отдельными плагинами без решения владельца.
    **25.11.2026 — LIVE public MCP rollout PASS:** [Netcup #45573272247](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45573272247) 2200 Linux tests OK (65 skips), actual Caddy validation, local legacy/OAuth and public discovery/auth negatives PASS. Addon ca406a95ee48cd24a7ec9daeda591fe242d8043e, rollback 080cb34c58d276efc0bb1d37d941f615a5ec447a; core unchanged 0e04af007375d82daf8f7d3b36c71abb0c784e0b. All three tunnels active; Chromium inactive, untouched. CI #45573272130 isolated wheel/Keycloak and Linux 3.11/3.13 PASS; 3.12 separate controller heartbeat fixture error, Windows FAIL. No real users or grants yet. New owner-requested profile provisioning candidate uses temporary local Keycloak service admin, root-only profile credentials, exact public PKCE login/refresh for two real logical users, checks signed subject equals created user, stops existing writer only for initial scoped grants, verifies real profile and cross-role denial through public MCP, removes temporary admin; no actual ChatGPT callback or sends. Exact scope agent.mailbox without openid added to real CI fixture; result pending. Keep old plugin. Need actual two ChatGPT profile logins and dispatcher proof; owner must enter existing secret privately in UI, no credentials in chat. 2.12 PARTIAL 21/109.

## 1. Готовая основа (историческая приёмка)

- [x] **1.1.** Базовый Python-движок, MIT, provider contracts и сборка. **Критерий:** Старые 1.7–1.8, 3.1–3.14; принятый offline-каркас.
- [x] **1.2.** Netcup, SSH, firewall, controller и откат. **Критерий:** Старые 4.1–4.14, live PASS.
- [x] **1.3.** Приватные каталоги, SQLite, локальный backup и восстановление. **Критерий:** Старые 4.15–4.24; off-host backup и общий биллинг не доказаны.
- [x] **1.4.** Программное ядро задач: API, DAG, очередь, claim, cancel, audit. **Критерий:** Старые 5.1–5.14; принятый offline объём, не полный автономный E2E.
- [x] **1.5.** Исторические способы входа и матрица GPT/Claude. **Критерий:** Старые 1.1–1.11, 1.13, 1.16, 6.1; личный пилот, не разрешение на фон.
- [x] **1.6.** Контракты исполнителей, файлы, процессы и версии Git. **Критерий:** Старые 6.2–6.14; source/offline и одноразовый live GPT SIWC + Claude Code, не обычные чаты.
- [x] **1.7.** Основы AI-оркестратора, проектного руководителя и памяти. **Критерий:** Старые 7.1–7.6, 7.10; source/offline объём.
- [x] **1.8.** Каркас обычных чатов: identity, model/effort, lifecycle, checkpoint, recovery. **Критерий:** Старые WEB-01…16: source/mock PASS; новый send-only не доказан.
- [x] **1.9.** MCP-туннель и MessageBus на Netcup. **Критерий:** Предыдущий live transport, rollout #45390685414; не межчатовый E2E.
- [x] **1.10.** Регистрация двух адресных обычных чатов и открытие редактора. **Критерий:** Live #45278606195 и #45224932254; сохраняем маршруты.

## 2. Диспетчер обычных чатов — текущий этап

- [x] **2.1.** Выделить send-only контракт и тестовый порт. **Критерий:** Исходящее сообщение → технический receipt, без BrowserTurn/assistant text; unit-тесты. **24.11.2026: OFFLINE PASS**, 9 целевых unit-тестов и compileall; [исходник](./ai_agent_engine/chatgpt_web_send_only.py), [тестовый порт](./tests/test_chatgpt_web_send_only.py). Без live/production.
- [x] **2.2.** Реализовать отправку в тестовом браузере. **Критерий:** Disposable Chromium: точный адрес, ввод и один Send; без чтения ответов и перезаписи чужого черновика. **24.11.2026: OFFLINE CHROMIUM PASS**, 8/8 тестов, compileall. [Порт](./ai_agent_engine/chatgpt_web_send_fixture.py), [тесты](./tests/test_chatgpt_web_send_fixture.py). Только локальный синтетический адрес about:blank; не live.
- [x] **2.3.** Обобщить маршрутизацию на любые зарегистрированные agent_id. **Критерий:** Scoped lookup в обе стороны, отрицательные тесты чужого проекта и неизвестного агента. **24.11.2026: OFFLINE SQLITE PASS**, 11/11 тестов; шесть направлений между тремя агентами, revalidation, изоляция. [Резолвер](./ai_agent_engine/chatgpt_web_send_routing.py), [тесты](./tests/test_chatgpt_web_send_routing.py). Интеграция с live-диспетчером позже.
- [x] **2.4.** Сохранить состояние отправки в SQLite. **Критерий:** Durable claim и UNKNOWN_SEND до эффекта; fault injection без слепого повтора. **24.11.2026: OFFLINE SQLITE PASS**, 11/11 новых тестов, 22/22 вместе с маршрутизацией; реальный exit дочернего процесса, повтор не вызывает порт. [Журнал](./ai_agent_engine/chatgpt_web_send_journal.py), [тесты](./tests/test_chatgpt_web_send_journal.py). Без live/production.
- [x] **2.5.** Подключить MCP-подтверждение получения задачи. **Критерий:** Reuse message_send/receive/ack/status/list, проверка identity/correlation. **24.11.2026: OFFLINE HANDLER PASS**, 11/11 новых тестов, 33/33 с routing/journal. Доверенная однопользовательская привязка agent_id, корреляция и durable ACK. [MCP](./ai_agent_engine/agent_message_mcp.py), [тесты](./tests/test_send_only_mcp_ack.py). Реальная MCP-аутентификация и live-подключение к host ещё не подтверждены; интеграция позже.
- [x] **2.6.** Подключить MCP-возврат результата исполнителем. **Критерий:** Result/error с in_reply_to сохраняется до обратной доставки; dedupe. **24.11.2026: OFFLINE HANDLER PASS**, 12/12 новых, 45/45 вместе с routing/journal/ACK. Один durable terminal result/error после ACK, проверка корреляции и получателя. [Тесты](./tests/test_send_only_mcp_result.py). Без live/production.
- [x] **2.7.** Подключить обратную доставку и конечный ACK. **Критерий:** Одна обратная запись и подтверждение исходным GPT; нет ACK-пингпонга. **24.11.2026: OFFLINE PASS**, 10/10 новых тестов, 55/55 вместе с routing/journal/ACK/result. [Доставка](./ai_agent_engine/chatgpt_web_return_delivery.py), [тесты](./tests/test_send_only_return_delivery.py). Synthetic port; без live/production.
- [x] **2.8.** Связать send-only с ядром в offline fixture. **Критерий:** Синтетический двусторонний цикл; нет вызовов legacy read/complete. **24.11.2026: OFFLINE CHROMIUM E2E PASS**, 5/5 новых, 77/77 локальных тестов этапа 2. [Host](./ai_agent_engine/chatgpt_web_send_host.py), [тесты](./tests/test_send_only_host.py). Реальный Chromium с синтетическими страницами, file-backed SQLite, fake MCP handler transport; без live/production.
- [x] **2.9.** Реализовать восстановление диспетчера после рестарта. **Критерий:** До Send, после неизвестного Send, после callback; очередь сохраняется, дубли исключаются. **24.11.2026: OFFLINE RECOVERY PASS**, 11 новых, 88/88 локальных тестов этапа 2. [Recovery](./ai_agent_engine/chatgpt_web_send_recovery.py), [тесты](./tests/test_send_only_recovery.py). Trusted host enrollment, bounded tick, один retry только NOT_SENT. Без production daemon/live.
- [x] **2.10.** Реализовать checkpoint для смены чата. **Критерий:** Инструкции и необходимый контекст из ядра, стабильные agent/task IDs. **24.11.2026: OFFLINE CHECKPOINT PASS**, 11/11 новых, 99/99 локальных тестов этапа 2. [Store](./ai_agent_engine/chatgpt_web_send_checkpoint.py), [тесты](./tests/test_send_only_checkpoint.py). Durable scoped bootstrap из approved instructions/summary и task metadata; stale check. Смена чата и автоматический источник контекста ещё не подключены.
- [x] **2.11.** Подключить смену чата к реестру. **Критерий:** Synthetic same-Project create, CAS history, без повторного uncertain create. **24.11.2026: OFFLINE ROTATION PASS**, 12/12 новых, 111/111 локальных тестов этапа 2. [Rotation](./ai_agent_engine/chatgpt_web_send_rotation.py), [тесты](./tests/test_send_only_rotation.py). Durable create fence, checkpoint, CAS history и восстановление после сбоя. Только synthetic create port; live не проверен.
- [ ] **2.12.** Проверить готовность разрешённого live-канала через единый MCP-плагин. **Критерий:** Фактический доступ, применимые правила, состояние чатов и черновика; штатная доверенная привязка двух логических агентов через одно существующее подключение (не два отдельных плагина); серверная проверка identity/scope, невозможность самовольной подмены agent_id и доступа к чужому mailbox; доказанный допустимый механизм активации обычного чата. Проверить контракт регистрации через ядро и сохранение agent_id при смене чата (полная живая регистрация третьего агента — 2.20, живая смена — 2.18). Если поддерживаемый способ отсутствует, BLOCKED без обхода. **25.11.2026: PARTIAL / HTTPS LIVE PASS; 21/109.** PostgreSQL 17.12, Keycloak 26.8.2, Caddy 2.11.9 уже установлены; Keycloak local TLS/DB PASS #45505037052. Source HEAD 943136bc4a7c9b7a899afa267b0233744fc32168: Linux 3.11/3.12/3.13, wheel, SDK48 и реальный disposable OAuth fixture PASS #45510993670; Windows FAIL4/73. Серверное #45510993664: listener 23:35:15–23:38:15 UTC, NO_MATCHED_PROBE, PORT_RELEASED, HOLD_EXTERNAL_INGRESS_UNVERIFIED; внешний #45510993646: SSH22 PASS, окно 23:33:43–23:40:46 UTC полностью перекрывает listener, EXTERNAL_TCP443_NOT_VERIFIED. Текущее SCP правило ещё не прочитано, историческая политика SSH/NTP с default DROP — проверяемая гипотеза. Поддерживаемый браузер доступен, Netcup SCP требует личный login/2FA владельца. После входа проверить правило для данного VPS; не переустанавливать компоненты и не повторять ACME до ingress/retry проверки. Общий MCP отвечает IDLE/SHARED_OWNER; one-plugin OAuth identity, стабильное назначение и обычный chat wake не приняты. Предыдущие отдельные pilot transports сохраняются, новые per-agent plugins не создавать. [Доказательства и восстановление](./docs/STAGE2_12_HTTPS_INGRESS.md), [HANDOFF](./HANDOFF.md), [предыдущая история 2.12](https://github.com/vl-ktk/ai-agent-engine/blob/943136bc4a7c9b7a899afa267b0233744fc32168/IMPLEMENTATION_ROADMAP.md). **Обновление 25.11:** owner login восстановлен; actual SCP подтвердил отсутствие443, по отдельному action-time согласию добавлено одно INGRESS TCP443 ACCEPT только на62.83.131.128/32. SSH/NTP/default/egress сохранены. Admin #45513516508 SUCCESS, server+external marker PASS, порт освобождён. Caddy ещё inactive; подготовлен reviewed reuse/retry gate без переустановки и новых Keycloak routes, CI/live TLS pending. Другие задачи не начинались. **25.11.2026 — HTTPS LIVE PASS:** [Netcup admin #45514389515](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389515) at request 058d791b9fdc352d73b204eee13936236abdd5fe: 2194 Linux tests OK (64 skipped); NO_CA_RATE_LIMIT_RECORDED, EXISTING_SERVICE_STARTED, PUBLIC_TRUSTED_IP_TLS_404_PASS, EXISTING_SERVICE_RENEWAL_ENABLED, PASS_REUSED_BINARY_CONFIG_ACCOUNT_AND_STATE. Existing Caddy 2.11.9, public IP TLS via system CA, root/admin/master/agent discovery all 404, local Keycloak and core checked. [CI #45514389567](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389567): Linux 3.11/3.12/3.13 and isolated wheel PASS, Windows FAIL. Server-side trusted IP TLS verified; independent remote HTTPS check still needed (TCP marker had external PASS, web fetch unavailable). HTTPS prerequisite complete, not OAuth or 2.12 acceptance. Candidate realm frontendUrl and re-encrypt proxy renderer/tests now prepared; private master/administration stays local. No public route, credential, or MCP changes in this commit. Exact client/callback still requires actual app management input; one-plugin identity and ordinary-chat wake remain unproved. 21/109. **25.11.2026:** admin [#45517040918](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45517040918) SUCCESS: 2198 tests OK (64 skipped), actual Caddy candidate validation PASS, local Keycloak and HTTPS preserved; CI [#45517040871](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45517040871) Linux/wheel PASS, Windows FAIL. Signed synthetic OAuth profiles on existing runtime writer PASS. Exact realm builder/RFC9207 callback fixture updated, CI pending. Existing plugin 1.0.0 OAuth management fields not exposed by available tools, browser context unavailable; no live realm/client or route activation. Owner clarified use own permitted send-only browser dispatcher, not native MCP Events; supported actual chat activation still needs evidence. 21/109. **25.11.2026 — OAuth realm LIVE PASS:** [Netcup admin #45519131800](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45519131800) 2198 Linux tests OK (64 skips), client secret root-only, realm import/local discovery/public JWKS PASS, master/admin/MCP not exposed. Actual owner-confirmed provided-client setup and callback registered. [CI #45519131792](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45519131792) all Linux/wheel PASS, Windows FAIL. Public /mcp still 404. Added source-only private CLI opt-in on existing runtime writer, separate exact MCP/metadata Caddy routes, no implicit agent grants, CLI HTTP smoke; CI pending. Need live addon inventory, rollout with exact current release/rollback, Keycloak users and verified subject grants, private secret transfer to owner UI, actual two profiles and permitted send-only dispatcher proof. No changes to existing MCP or public MCP routes yet. 2.12 PARTIAL 21/109.
- [ ] **2.13.** Подготовить маршрут вместо переполненного GPT1. **Критерий:** Через допустимый интерфейс подтвердить новый chat и CAS, сохранить старый; черновик не менять без решения. Новый маршрут использует прежний стабильный agent_id и подтверждённую привязку общего MCP; без создания плагина.
- [ ] **2.14.** Подготовить release диспетчера и откат. **Критерий:** Сборка, регрессии, pinned SHA, backup и согласованная конфигурация. Проверка общего MCP binding и отката без нарушения работающего owner connector.
- [ ] **2.15.** Установить и проверить службу доставки на Netcup. **Критерий:** После разрешения на выкладку, health/stop и безопасная тестовая очередь. Единый MCP runtime/реестр, не отдельные службы или плагины для каждого агента.
- [ ] **2.16.** Проверить реальную отправку GPT1 → GPT2. **Критерий:** Один согласованный Send через допустимый интерфейс, receipt через MCP получателя. Оба агента используют один MCP-плагин; receipt подтверждает identity получателя, а не самозаявленный ID.
- [ ] **2.17.** Проверить реальный возврат GPT2 → GPT1. **Критерий:** MCP result → ядро → доставка → MCP receipt GPT1; корреляция с реальным ID предыдущего пункта. Результат и receipt через тот же общий MCP с проверенными идентичностями.
- [ ] **2.18.** Проверить живую смену чата и продолжение задачи. **Критерий:** Same-Project URL, checkpoint и очередь сохранены; MCP receipt. Стабильный agent_id и подтверждённая новая привязка через ядро; старый маршрут сохранён, старое полномочие отозвано/ограничено согласно контракту, без установки нового плагина.
- [ ] **2.19.** Проверить реальное восстановление службы. **Критерий:** Один согласованный рестарт, очередь не потеряна, дублей нет.
- [ ] **2.20.** Проверить третьего агента. **Критерий:** Реальный разрешённый обмен с новым agent_id, без hardcode, разделение scope. Автоматическая регистрация третьего агента через ядро по разрешённому назначению без изменения исходника, нового плагина, туннеля или ручной выдачи конфигурации каждому агенту; проверить отказ незарегистрированному/подменённому identity.
- [ ] **2.21.** Установить применимые лимиты обычной подписки. **Критерий:** Документированное наблюдение доступных квот и отказов без обхода; неизвестные цифры не выдумывать.
- [ ] **2.22.** Принять транспорт обычных чатов. **Критерий:** Реальные receipts, проверки, остаточные риски, версии и решение владельца; не объявлять TECH/POLICY/INTEGRATION GO без оснований. Приёмка именно общего MCP для всех GPT-агентов, динамической регистрации и стабильной идентичности при смене чата; пилот с раздельными плагинами не заменяет этот критерий.

## 3. Архитектура и права

- [ ] **3.1.** Зафиксировать границы ядра и AI-оркестратора. **Критерий:** Схема компонентов, состояния, API и событий. Единый MCP-вход GPT и центральный реестр/маршрутизация логических агентов; отделить provider/account identity от agent identity.
- [ ] **3.2.** Зафиксировать роли и назначение исполнителей. **Критерий:** Владелец назначает; GPT/Claude/Codex равноправны, руководители scoped. Назначение роли/проекта в реестре ядра, не отдельным плагином; логические агенты получают только подтверждённый scope.
- [ ] **3.3.** Зафиксировать источники и владение рабочими областями. **Критерий:** Репозиторий/версия проекта, один писатель на часть, независимые части параллельно.
- [ ] **3.4.** Зафиксировать передачу работы и порядок эскалации. **Критерий:** Handoff, owner grants, cancel/retry/hold, без самовольной смены исполнителя.
- [ ] **3.5.** Зафиксировать контракты приёмки и отката. **Критерий:** События, отчёт, CI/source SHA/rollback, примеры.
- [ ] **3.6.** Проверить допустимость фоновой работы используемых провайдеров. **Критерий:** Реальные условия/лимиты GPT и используемого Claude; заявление владельца о разрешении OpenAI не равно независимой проверке.
- [ ] **3.7.** Проверить refresh/revoke применяемой авторизации. **Критерий:** Только разрешённый credential-flow; неиспользуемые режимы отсрочить по решению владельца. Lifecycle логической идентичности агента при общем MCP: refresh/revoke, смена чата, запрет подмены.
- [ ] **3.8.** Проверить привязку авторизации к Netcup. **Критерий:** Штатный вход/host identity и восстановление без экспорта секретов; GO/NO-GO владельца для конкретных режимов.

## 4. Постоянный оркестратор

- [ ] **4.1.** Сверить production core и task SQLite. **Критерий:** Read-only baseline, актуальная схема, migration/backup/rollback.
- [ ] **4.2.** Проверить миграцию SQLite на отдельной копии. **Критерий:** Integrity, данные, single writer, восстановление.
- [ ] **4.3.** Подключить SharedCapacity к постоянному диспетчеру. **Критерий:** Offline тест общих CPU/provider слотов, ожидания и освобождения.
- [ ] **4.4.** Утвердить численную политику нагрузки. **Критерий:** Измерения сервера и доступных моделей; очередь и квоты.
- [ ] **4.5.** Принять release постоянного task runtime. **Критерий:** Разрешённая выкладка, health, схема, capacity, rollback.
- [ ] **4.6.** Подключить живого проектного руководителя. **Критерий:** Один согласованный проект, scope и рабочая привязка. Регистрация руководителя как логического агента через ядро и общий MCP без нового плагина.
- [ ] **4.7.** Подключить живого главного оркестратора. **Критерий:** Одно поручение, план и назначение через ядро. Оркестратор использует общий MCP и разрешённые назначения в реестре.
- [ ] **4.8.** Подключить назначаемых руководителей направлений. **Критерий:** Reuse старого 7.9/SQLite v16; проверка intake и назначения. Динамическое создание/регистрация назначенных агентов через ядро, без отдельных GPT-плагинов и hardcode численности.
- [ ] **4.9.** Подключить планирование при недоступной модели. **Критерий:** Очередь, пауза/возобновление, без скрытого fallback.
- [ ] **4.10.** Проверить маршрут главный → проектный → исполнитель. **Критерий:** Реальное разрешённое поручение и трасса.
- [ ] **4.11.** Проверить возврат управления и приёмку. **Критерий:** Результат главному и владельцу с version/receipt.

## 5. Единое хранилище секретов

- [ ] **5.1.** Реализовать шифрованное Vault-хранилище. **Критерий:** Синтетические секреты, ключ отдельно, owner scope, persistence и отсутствие plaintext.
- [ ] **5.2.** Реализовать динамические категории и ссылки. **Критерий:** Servers/Services/AI/Projects/Accounts/System и произвольные вложенные категории; ID, move/archive/restore, общие секреты без копий.
- [ ] **5.3.** Реализовать Vault API. **Критерий:** Save/Get/Update/Revoke/List/Manage, scoped access, без значений в отчёте.
- [ ] **5.4.** Подключить Vault к оркестратору. **Критерий:** Явно предоставленные владельцем данные и разрешённые инструменты, без секретов в Git/логах.
- [ ] **5.5.** Подключить разделы для новых проектов. **Критерий:** Owner-approved проект, независимые ACL, отзыв и подтверждение опасного удаления.
- [ ] **5.6.** Проверить шифрованный backup и recovery. **Критерий:** Тестовая копия, owner-held аварийный recovery key, штатный restart без ручного ввода; off-host на разрешённом ресурсе.
- [ ] **5.7.** Принять Vault на Netcup. **Критерий:** Разрешённая выкладка, тестовые значения, scope/no-leak/recovery.

## 6. Общение, диагностика и QA

- [ ] **6.1.** Зафиксировать общий контракт сообщений и артефактов. **Критерий:** ID/roles/status/timestamps/ссылки/SHA, reuse MessageBus.
- [ ] **6.2.** Подключить сообщения и артефакты к задачам. **Критерий:** Корреляция, версии, отмена, scoped workspaces.
- [ ] **6.3.** Подключить реальный producer дефектов. **Критерий:** Reuse старого 7.7; значимый task/test/build/tool failure, точный Git SHA, bounded evidence без непрерывного raw log.
- [ ] **6.4.** Подключить карточку дефекта и адресата. **Критерий:** Expected/actual, воспроизводитель, provenance/checkpoint/история попыток, dedupe.
- [ ] **6.5.** Подключить сборку и QA тесты. **Критерий:** Один тестовый проект, фактический PASS/FAIL, CI и точная версия.
- [ ] **6.6.** Реализовать цикл исправление → повторная QA. **Критерий:** До трёх содержательных попыток, ранняя остановка без прогресса.
- [ ] **6.7.** Подключить кризисного специалиста. **Критерий:** Reuse старого 7.8; один одобренный специалист, одна узкая попытка, исходный исполнитель сохраняется.
- [ ] **6.8.** Подключить уведомление и решение владельца. **Критерий:** Доставленное уведомление, HOLD после кризисной неудачи, без бесконечных переназначений.
- [ ] **6.9.** Проверить конфликтующие и параллельные правки. **Критерий:** Изолированные workspaces, merge/rebase/lock, не затирать чужие версии.
- [ ] **6.10.** Проверить отмену и сетевой отказ в QA. **Критерий:** Fault injection, recovery, no duplicate.
- [ ] **6.11.** Принять реальный дефект через QA. **Критерий:** Воспроизведение, фикс, CI, версия, отчёт.

## 7. Интеграции и рабочая панель

- [ ] **7.1.** Принять управляющий MCP для статусов и запуска задач. **Критерий:** Reuse существующего MCP; scoped read/write и тест владельца. Переиспользовать один общий GPT MCP, проверять доверенную per-agent identity на операциях.
- [ ] **7.2.** Подключить клиент разрешённых MCP. **Критерий:** Discovery, schema validation и отрицательный тест прав.
- [ ] **7.3.** Подключить GitHub к проектным задачам. **Критерий:** Scoped доступ, тестовый исходник и версия.
- [ ] **7.4.** Подключить выбранную Netcup/Cloudflare интеграцию. **Критерий:** Один согласованный сервис за заход; без новых расходов/прав.
- [ ] **7.5.** Создать каркас панели владельца. **Критерий:** Авторизация, выбор проекта и навигация.
- [ ] **7.6.** Подключить поле поручения и очередь. **Критерий:** Реальный запрос ядру, task ID, список состояний.
- [ ] **7.7.** Подключить карточку задачи и события. **Критерий:** Исполнитель, ошибки, результаты, source/CI, синхронизация.
- [ ] **7.8.** Подключить подтверждения владельца. **Критерий:** Точный grant/approval, отмена и audit.
- [ ] **7.9.** Проверить панель на смартфоне. **Критерий:** Удалённый вход и основной сценарий.
- [ ] **7.10.** Проверить iPad/ПК и отзыв сессии. **Критерий:** Responsive QA, revoke, scope.
- [ ] **7.11.** Проверить безопасность панели. **Критерий:** RBAC/no-leak/reconnect/negative tests.
- [ ] **7.12.** Принять сквозной цикл из панели. **Критерий:** Владелец → ядро → главный → исполнитель → результат/CI/SHA → приёмка; только после PASS и решения владельца разработка через собственную систему.

## 8. Память, школа и университет

- [ ] **8.1.** Зафиксировать уровни памяти. **Критерий:** Системная, проектная, агентная, задачная; provenance, сроки и scope.
- [ ] **8.2.** Подключить сохранение проверенных результатов. **Критерий:** Версия, источник, checkpoint, артефакты, restart.
- [ ] **8.3.** Подключить память ошибок и решений. **Критерий:** Причины/фиксы, redaction, без секретов.
- [ ] **8.4.** Подключить поиск релевантного опыта. **Критерий:** Проверка поиска и фильтрации доступа.
- [ ] **8.5.** Создать общую библиотеку проверенных методов. **Критерий:** Owner-scoped публикация, provenance, без утечки закрытых проектов.
- [ ] **8.6.** Подключить метрики качества и ресурсов. **Критерий:** Успехи, ошибки, попытки, время и стоимость из проверяемых событий.
- [ ] **8.7.** Реализовать предложения улучшений. **Критерий:** Evidence и owner approval до изменения правил.
- [ ] **8.8.** Реализовать тест и откат улучшений. **Критерий:** Before/after regression и rollback.
- [ ] **8.9.** Создать AI School на доступном Instant. **Критерий:** Проверяемые задания, навыки и результаты; не обещать бесконечные запросы.
- [ ] **8.10.** Подключить проверку ученических решений. **Критерий:** Независимый PASS/FAIL, сохранение проверенных уроков.
- [ ] **8.11.** Подключить счётчик семейств ошибок. **Критерий:** Три содержательные подтверждённые неудачи суммарно, не дубли/retry, scoped ID.
- [ ] **8.12.** Создать AI University. **Критерий:** Разрешённая карточка после порога, доступное высокое рассуждение.
- [ ] **8.13.** Подключить возврат проверенного решения. **Критерий:** Университет → проверка → библиотека/школа/проект; не менять правила/production автоматически.
- [ ] **8.14.** Проверить границы обучения. **Критерий:** Память и инструкции не fine-tuning; обучение весов только по отдельному решению и бюджету.

## 9. Пилот и приёмка

- [ ] **9.1.** Выбрать безопасный пилотный проект. **Критерий:** Утверждённый источник, scope и критерии.
- [ ] **9.2.** Проверить пилотный план и выполнение. **Критерий:** Одно поручение через принятую панель, рабочий артефакт.
- [ ] **9.3.** Проверить QA и приёмку пилота. **Критерий:** Реальный тест, SHA и verdict владельца.
- [ ] **9.4.** Проверить выбранные интеграции пилота. **Критерий:** Реальные разрешённые MCP-вызовы.
- [ ] **9.5.** Проверить восстановление пилота. **Критерий:** Рестарт, отказ сети/модели, конфликт; без потери и дублей.
- [ ] **9.6.** Проверить итоговую безопасность. **Критерий:** Секреты, права, изоляция и актуальный аудит.
- [ ] **9.7.** Проверить расходы и реальные лимиты. **Критерий:** Доступные счета/метрики, owner budget, без скрытых платежей.
- [ ] **9.8.** Принять порядок production release и rollback. **Критерий:** Проверенный откат, решение владельца, только подтверждённый режим.
- [ ] **9.9.** Подключить следующий проект по шаблону. **Критерий:** Один проект за заход, свой scope/источник/приёмка, повтор по поручению.

## 10. Финальный город агентов

- [ ] **10.1.** Утвердить визуальную схему города. **Критерий:** После рабочей панели и пилота.
- [ ] **10.2.** Создать интерфейс города и персонажей. **Критерий:** Навигация и отображение утверждённых ролей.
- [ ] **10.3.** Подключить реальные события и анимации. **Критерий:** Event-driven, reconnect, без выдуманных статусов.
- [ ] **10.4.** Подключить просмотр задач и общение через персонажа. **Критерий:** Scope, реальное поручение, receipt и журнал.
- [ ] **10.5.** Принять город поверх системы. **Критерий:** Сквозной тест и решение владельца; ядро не дублируется.

## Ведение плана

[x] — доказано в указанном объёме, [ ] — не завершено. PARTIAL/BLOCKED/DEFERRED записывать рядом с единственной строкой и в HANDOFF. До выкладки сверить версию повторно, проверить результат и сохранить исходник/rollback. В конце захода обновлять текущий пункт, HANDOFF и реестр статусов. Порядок меняет только владелец.
