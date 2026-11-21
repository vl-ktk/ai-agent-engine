# HANDOFF — 21.11.2026 / WEB-18: ЧАТ ПРОЕКТА СОЗДАН, ОТВЕТ GPT НЕ УДОСТОВЕРЕН

**СВЕЖЕЕ СОСТОЯНИЕ ПЕРЕДАЧИ (факты):** проект AI Agent Engine на существующем Netcup подтверждён однозначно по ID и реальной странице с `-slug/project` в [owner-run #44923340638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923340638). [#44923901414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923901414) показал модельный UI `Instant`, **пустой** видимый редактор и ноль сообщений. Первый smoke [#44924434346](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924434346) завершился `HOLD_DRAFT_NOT_SENDABLE` **без нажатия Send**. Диагностика [#44924886637](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924886637) доказала, что тестовый текст вводится точно, редактор внутри формы, есть ровно **одна** активная кнопка с aria-меткой Send, но старый селектор её не находил; черновик очищен. После исправления единственного селектора [#44925253764](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44925253764) вернул `send_clicked_once=true` и `conversation_route=true` в нужном проекте, **но** `ack_matched=false`, по прежним DOM-селекторам `assistant_count=0/user_count=0` даже через ограниченное ожидание. **Повторной отправки не было и не разрешать до атрибуции.** [#44926068337](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44926068337) `SUCCESS` (16:44 UTC) проверил этот разговор **без отправки и навигации**: `main_chars=294`, `test_prompt_visible=true`, `marker_occurrences=2`, один редактор, ошибок/challenge нет, route остаётся conversation внутри проекта. Поскольку известный тестовый prompt содержит маркер **один раз**, второй маркер в транскрипте — сильное свидетельство GPT-ответа, но `data-message-author-role` отсутствует, поэтому точная атрибуция DOM assistant/user пока не проверена. Корректно: `WEB-18 [ ] PARTIAL / LIVE SEND ONCE / ACK APPEARED TWICE / ROLE ATTRIBUTION PENDING`; не общий integration GO.

**Контур сохранён:** production `0.3.11a0`, неизменный release и rollback id `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; рабочая task SQLite v14 не мигрировалась, core не переключался, платный API не использован. Последний локальный regression **1383 OK (3 skipped)**. Все browser-действия происходили на рабочем Netcup с ранее ручным входом владельца; куки и полный текст GPT не выводились. OpenAI permission по утверждению владельца `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`; независимый `POLICY_GO` не ставить. Прежде чем закрыть WEB-18 или начинать WEB-19: структурно атрибутировать второй ACK отдельному assistant элементу без второго send; исправить реальный `BrowserPort` для project URL со slug, model/effort/rotation/recovery, проверить миграцию/rollback; никаких повторов при неизвестном delivery.

---

# ПРЕДЫДУЩИЙ HANDOFF — 21.11.2026 / WEB-18: РЕАЛЬНЫЙ CHROMIUM НА NETCUP, ВХОД ВЛАДЕЛЬЦА, ПРОВЕРЕН РЕДАКТОР

**Текущая передача задачи:** WEB-18 продолжается **на существующем рабочем Netcup**. Владислав лично сообщил 21.11.2026: «Я уже зашел и подключил гпт». Это подтверждение сделанного им ручного шага, но не независимое удостоверение его авторизации со стороны ChatGPT. Запись владельца о ранее полученном разрешении OpenAI сохраняется: `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`; текст и область действия документа не представлены. WEB-17 удалён владельцем; WEB-19/20 ещё не начинать.

**Факты сервера, полученные в живых owner-admin проверках 21.11:** [#44918527119](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44918527119) `SUCCESS`: Chromium active, одна вкладка `chatgpt.com`, CDP localhost `127.0.0.1:9222`, но старые селекторы редактора не совпали. [#44919322204](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44919322204) `SUCCESS`: приложение ChatGPT загрузилось, никаких признаков login/challenge route, присутствует один элемент редактирования. [#44919860599](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44919860599) `SUCCESS`: этот элемент видимый `DIV[contenteditable=true][role=textbox]` / ProseMirror внутри form; модель имеет один управляющий элемент; в sidebar есть **6 проектных ссылок**, включая ссылку на текущий AI Agent Engine. Проверки намеренно не читали credentials, cookie, тексты сообщений и **не отправляли** ничего ChatGPT. Статус последней диагностики `LOGIN_NOT_VERIFIED` означает отсутствие независимого authentication/response proof, не ошибку загрузки приложения.

**Код:** исходный non-mock CDP transport `ai_agent_engine/chatgpt_web_cdp.py` (опциональный, `enabled=False`) обновлён в [source 549e081](https://github.com/vl-ktk/ai-agent-engine/commit/549e081a64e3ed146f0b850e328e46f48a5f7e36): добавлена guarded fallback-локализация единственного `contenteditable`, кнопка отправки проверяется **после** ввода, при pre-send ошибке draft очищается, дублирующей отправки и Enter fallback нет. **1355 тестов локально PASS (3 skipped)** после этого исходника. `0.3.42a0` ранее был установлен только в **неактивный** серверный release `0c17f72b97ea53c9d2b07409b36b70e8f5c482c4`; свежая правка transport **ещё не выложена** в эту копию. Рабочая система всё ещё `0.3.11a0` / symlink `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (rollback ID), task SQLite **v14**, три production unit active по последним owner-admin checks; production core не переключался.

**Проектная вкладка:** проверенный [owner-run #44920474394](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44920474394) `SUCCESS` реально открыл **отдельную** вкладку по ранее подтверждённой ссылке проекта и сохранил главную вкладку, `project_route_verified=true`, но `project_editor_visible=false`, `PROJECT_TAB_NOT_READY`. [#44920974268](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44920974268) `FAIL` был вызван слишком узким guard точного *корневого* URL; ошибка наступила **до инспекции UI**, а не доказывает логин/сетевую проблему. [Source 65ec328](https://github.com/vl-ktk/ai-agent-engine/commit/65ec328203e0264e1dfd2c32cc5a86a390c7bcd9) расширил только read-only recognition до цельного ID проекта в пути; однократный повтор [#44921337830](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44921337830) должен быть проверен по логам после завершения. Никаких ChatGPT send/click на кнопки чат-отправки не было.

**Следующая работа:** после фактического UI-инвентаря выбрать/создать новый **пустой** тестовый чат внутри AI Agent Engine, затем зафиксировать exact Project conversation URL, реальную model/effort UI pin, scoped Playwright runtime в **неактивной** версии, **один** разрешённый live send/response и отказоустойчивость с проверкой SQLite v14→v17/rollback перед переключением рабочего core. `WEB-18 [ ] PARTIAL / NO LIVE GPT RESPONSE`; нет оснований заявлять `TECH_GO`, `POLICY_GO`, `INTEGRATION_GO` или завершение. Секреты/профиль не копировать, платный API не покупать. Ещё есть локальные **неотправленные** файлы screen-video-restore, их не выполнять без доказанной необходимости: после ручного входа VNC black-screen не мешал read-only CDP.

---

# АРХИВ HANDOFF — 21.11.2026 / РАННЕЕ NETCUP READINESS

**Подтверждение Владислава 21.11.2026:** владелец прямо сообщил, что разрешение на намеченное подключение ChatGPT через браузер **уже было получено ранее**, и поручил считать этот вопрос решённым в рабочем плане, продолжить WEB-18 непосредственно на действующем Netcup, без отдельного тестового сервера и без платного API. **Эта запись подтверждает заявление и волю владельца;** в переданных исходниках нет текста/идентификатора/сферы действия разрешения самого OpenAI, поэтому нельзя приписать ему конкретные условия или выдать независимо проверенный `POLICY_GO`. Право владельца на работы на собственном сервере подтверждено; статус разрешения провайдера — `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`.

**Фактически выполненная новая работа WEB-18:** source [f4ae730](https://github.com/vl-ktk/ai-agent-engine/commit/f4ae7306208f551c32d1f2d49e869d7f1aa67bc4) — проверяемый read-only `ops/admin-scripts/web18_netcup_readiness.py` и пять unit tests; единичный owner-request [e9afc19](https://github.com/vl-ktk/ai-agent-engine/commit/e9afc1981afe0f5decefe042741a576ab8e263b0) исполнен на **рабочем Netcup**: [Actions #44912163882](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44912163882) `SUCCESS`, фактический маркер `WEB18_NETCUP_READINESS_PASS`. Все три службы active, текущий release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, SQLite task `v14`, `quick_check=PASS`, установленный резервный хук соответствует reviewed v14–v17, **один существующий** snapshot успешно verified и восстановлен в отдельный временный каталог. **Production unchanged:** нет изменений SQLite, сервисов, release, секретов, нет browser ChatGPT send и платного API. Локально **1321 tests OK (3 skipped)**, новая пятёрка PASS; полный GitHub Linux suite прошёл внутри admin workflow. Предыдущий live release одновременно rollback ID; новый production release не создавался. WEB-18 остаётся `[ ] PARTIAL / NO LIVE GPT`, WEB-19 не начинать.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-18 ПЕРВАЯ ПРОВЕРКА

**Решение владельца:** удалить WEB-17 из действующего плана и перейти прямо к WEB-18 на **рабочем Netcup**, без промежуточного отдельного тестового хоста. Номера WEB-18…20 не перенумерованы; после удаления остаётся 19 внутренних WEB-пунктов, из них 16 закрыты только как source/offline/mock. **Source baseline/rollback перед этой документационной правкой:** GitHub `main` после status-запроса `7befaa81cd8f02a41900d86b54dc903124a52cb5`. Код `0.3.41a0` не менялся и не выкладывался на сервер.

**Фактически сделано:** через [GitHub Actions Netcup read-only #44911287445](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44911287445) **LIVE PASS**: все три `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` активны, `/opt/ai-agent-engine/current` указывает на `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (контроллер `0.3.11a0` по предыдущему release-манифесту). До этого опубликованы WEB-02…16 только в GitHub. Тестовый `ChatGPTWebConfig` выключен по умолчанию и принимает лишь внешнюю реализацию `BrowserPort`; **реального browser driver с логином/ответом ChatGPT нет**. Последний документированный Netcup TaskInbox SQLite v14, source v17; текущая schema и backup на VPS этим read-only запросом заново **не проверялись**. Новый серверный релиз НЕ создавался, SQLite/секреты/сервисы Netcup не менялись.

**WEB-18 `[ ] BLOCKED / NO LIVE SEND`:** действующие [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/) запрещают программное извлечение Output и обход защит; автоматическая подача задач/получение ответов с обычной ChatGPT-подписки из нашего VPS не получила исключения. [Официальная справка о биллинге](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform) подтверждает, что ChatGPT и API — отдельные продукты. Owner permission для нашей системы не заменяет permission провайдера. Не запускали настоящий браузерный запрос, `TECH_GO`/`POLICY_GO`/`INTEGRATION_GO` нет; общая Windows CI-WIN-001 известна, новых WEB18 unit или server rollout не заявлять. [Точный протокол WEB-18](./infra/orchestrator/CHATGPT_WEB_WEB18_LIVE_BLOCKER.md). Перед разрешённой Netcup выкладкой требуется отдельно подтверждённый способ real delivery, свежая проверка backup, совместимости SQLite и live rollback. Не переходить к WEB-19 без разрешения блокера.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-16 OFFLINE MOCK PASS → следующий WEB-17

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline/rollback перед WEB-16:** `2aac70eda003a0cee3c22e031ef40373dd40a05d` (при новых чужих коммитах только адресный revert изменений WEB-16 source/docs, без force reset). [GitHub исходный commit `6d3fcec313bb339200f2dbdf29b918eeb2b25811`](https://github.com/vl-ktk/ai-agent-engine/commit/6d3fcec313bb339200f2dbdf29b918eeb2b25811), source `0.3.41a0`, Git tree `7c033e5eea832b9c7000f36dd86c559e3d23accc` и 4/4 blob SHA совпали с локальным commit. **Не** серверный релиз: последний *документированный*, не перепроверенный live Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14 и production не менялись.

**WEB-16 [x] только SOURCE/OFFLINE/MOCK:** [интеграционный протокол](./infra/orchestrator/CHATGPT_WEB_WEB16_ACCEPTANCE.md) связывает реальный один TaskInbox v17, два owner-approved проектных плана/команды, два отдельно зарегистрированных web агента (`engine/agent_a/thinking/High` и `other/agent_b/instant/Instant`), WEB-03/04 identity/Project gates, WEB-08 instructions, WEB-09/10 context pressure/rotation, WEB-11 pinned checkpoint/memory, WEB-12 TaskPermissionGate + SharedCapacity, WEB-13 metadata-only delivery/ACK, WEB-14 scoped fault guard и WEB-15 отдельную приватную очередь с cold start. 8 новых интеграционных Linux tests проверяют обе успешные доставки, параллельность без межагентного блокирования, запрет чужого project/agent/model/effort/receipt, CAPTCHA HOLD только виновного агента, `IN_FLIGHT` unknown HOLD после restart, создание нового mock-чата и WEB-11 JSON handoff, восстановление проверенной WEB-10 истории после restart и явную отправку/ACK. Выявленный при интеграции пробел закрыт: `WebRecoveryCoordinator.dispatch_next` принимает только явно предоставленный `handoff_receipt` для ротированной той же задачи, проверяет его до `IN_FLIGHT`/delivery ticket и передаёт на повторную WEB-11 сверку; без receipt — отказ **до** BrowserPort. Не вводились автоматические retry, fallback, изменение TaskInbox schema, cookies, live драйвер или выдача новых прав.

**Проверки:** 8/8 новых WEB-16 Linux tests PASS; полный локальный regression **1316 OK (3 skipped)**, повтор на финальном source, `compileall`, wheel `ai_agent_engine-0.3.41a0-py3-none-any.whl` SHA-256 `ec6cb19927fbc5242832d2686457184ce586c12c1fce2d1a0722be0b2d5c8b8c`, diff check PASS. [GitHub CI #44910201321](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44910201321): Ubuntu 3.11/3.12/3.13 и isolated wheel **PASS**; Windows 3.12 общий **FAIL** по прежней CI-WIN-001 (4 failures, 44 errors, 238 skipped, 8 новых WEB-16 Linux-only skipped). **Вся матрица не зелёная.** Наследуемые WEB-13/15 тесты включают настоящий `os._exit(37)` посреди mock BrowserPort; новый WEB-16 проверяет cold restart существующих SQLite. Browser/Project/membership/модель/effort/лимиты/память — только доверенные mock-ports, **не настоящая подписка ChatGPT**; Netcup/production и платные API не трогали, `TECH_GO`, `POLICY_GO`, `INTEGRATION_GO`, `LIVE_PASS` отсутствуют.

**Что осталось:** WEB-01…16 `[x]` строго в offline/mock объёме — **16/20**; WEB-17…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. Основные 169 прямых подпунктов/86 ранее `[x]` без изменений. **Следующий только WEB-17 по новой команде владельца:** актуальная нормативная и техническая оценка законности и официально поддерживаемого канала real ChatGPT (обычная подписка против Chat/Work/Codex/SIWC/API), результат `POLICY_GO` либо `POLICY_HOLD`. Не начинать WEB-18 live E2E без отдельного разрешения и требуемых gates; не утверждать реальную persistence browser login или гарантии exactly-once внешнего действия.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-15 OFFLINE MOCK PASS → следующий WEB-16

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline/rollback перед WEB-15:** `46f16a0d7f7b0483ac4edafee5ea8264208d1483` (если появятся чужие изменения, откатывать только адресно свои WEB-15 source/docs, не делать force reset). [GitHub исходник `84e3d034d563f8924a7363e61ebf91531fd17f63`](https://github.com/vl-ktk/ai-agent-engine/commit/84e3d034d563f8924a7363e61ebf91531fd17f63), Python source `0.3.40a0`, tree `bd962e755b78857094a6cfc060a847dbafb69205` и все пять blob SHA совпали с локальным commit. **Не** Netcup release: последний документированный controller `v0.3.11a0` и release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая SQLite v14 не трогалась; актуальную live-версию VPS в WEB-15 не измеряли.

**WEB-15 [x] только Linux/offline/mock:** новый opt-in `SQLiteWebRecoveryQueue` (отдельная приватная SQLite schema1, `0700/0600`, `flock`, `O_NOFOLLOW`, integrity/foreign-key validation) хранит метаданные агентов/логических профилей и до 128 FIFO-ссылок на существующие задачи без копий промпта, ответа или секретов: scope, `TaskInbox` ID, verified checkpoint ID/revision/SHA-256, request SHA, durable fault, `PENDING/IN_FLIGHT/COMPLETED/HOLD`. `WebRecoveryCoordinator` перед enqueue сверяет WEB-12 owner/project/pin/права и WEB-11 свежий trusted checkpoint; после cold restart снова сверяет исходную задачу и возобновляет только доказанно **неотправленную** задачу или *pre-send* `DEFERRED` capacity, требуя заново зарегистрированные сессии/модель/разрешения. `IN_FLIGHT` при неизвестном результате, неподтверждённый ACK, повреждённая запись, drift или WEB-14 fault → durable HOLD без второй внешней отправки. Guarded WEB-14 fault теперь может сохраняться в SQLite до установки in-memory HOLD. [Протокол](./infra/orchestrator/CHATGPT_WEB_WEB15_RECOVERY.md). **Это восстановление логической очереди, не авторизованной сессии браузера/cookies**; нет реального ChatGPT BrowserPort, живого автоматического входа и exactly-once внешнего эффекта. SQLite TaskInbox v17 и отдельный WEB-13 journal не мигрировались.

**Проверки:** 16/16 новых Linux unit PASS, включая настоящий `os._exit(37)` прямо внутри mock BrowserPort и проверку отсутствия повторной отправки после restart, восстановление несделанной задачи/ACK, durable fault, конфликт checkpoint/request, locked/corrupt DB, FIFO/capacity/concurrency. Полный локальный regression **1308 OK (3 skipped)**, `compileall`, wheel `ai_agent_engine-0.3.40a0-py3-none-any.whl` SHA-256 `202ea983138cc3d9a99f1fa93cb04bd298a2abcb88de99efd48507d7e879acf8`, staged diff check PASS. [GitHub CI #44908451926](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44908451926): **Ubuntu Python 3.11/3.12/3.13 и isolated wheel PASS**, общий Windows Python 3.12 **FAIL на прежней CI-WIN-001** (4 failures, 44 errors, 230 skipped; все 16 WEB-15 Linux-only тестов skipped). Общая CI-матрица НЕ зелёная. Реальный ChatGPT/Netcup/production, платные API, секреты и рабочие БД не менялись, `POLICY_GO`/`TECH_GO`/`INTEGRATION_GO` нет.

**Что осталось:** WEB-01…15 `[x]` только в строго подтверждённом offline/mock объёме — **15/20**; WEB-16…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. Общие 169 прямых подпунктов/86 ранее `[x]` без изменений. **Следующий только WEB-16 по новой команде владельца:** сквозная offline-приёмка WEB-02…15 на mock browser с 2 агентами/2 проектами, ротацией и проверкой recovery/изоляции, CI+отчёт. Нельзя заявлять реальный браузерный доступ/допустимость подписочной автоматизации или production readiness.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-14 OFFLINE MOCK PASS → следующий WEB-15

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline/rollback перед WEB-14:** `3ee8ed40d5dc5e26ec3f592c6827f0b65071ef3a` (при новых чужих коммитах только адресный revert своих WEB-14 source/docs, без force reset). [GitHub source `34bdebbe0ece050a918b96d998ede6f4da9c411f`](https://github.com/vl-ktk/ai-agent-engine/commit/34bdebbe0ece050a918b96d998ede6f4da9c411f), Python `0.3.39a0`, 5/5 blob SHA и точный Git tree `cac5758992421a51c86f5c1c5beccd97f0326f8d` совпали с локальной сборкой. **Не** Netcup production. Последний только документированный Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14 не изменялась.

**WEB-14 [x] только offline/mock:** `WebFaultCode` закрывает `AUTH_REQUIRED/SESSION_EXPIRED/RATE_LIMITED/TIMEOUT/UI_DRIFT/CAPTCHA/ANTI_BOT/WRONG_PROJECT/WRONG_MODEL/INVALID_RESPONSE/UNKNOWN_SEND`. Доверенный injected mock BrowserPort возвращает строго типизированный `WebPortFault`; чужая строка/исключение/поддельный тип → `UNKNOWN_SEND`. `GuardedBrowserPort` не проксирует методы login/CAPTCHA/model switch, не делает ни одного retry; `WebFaultGuard` закреплён за одним owner/project/agent/profile/mailbox, после первого инцидента sticky `HOLD`, sanitized metadata-only snapshot, `retry_after_seconds` без права повтора. Только когда guard **реально привязан** к BrowserPort в `WebAgentSessionRegistry`, новый WEB-13 `WebIdempotentDispatcher(..., fault_guard=...)` отказывает **до** выдачи delivery ticket/capacity. Fault после browser call оставляет durable WEB-13 `ACTIVE`/`RUNNING` и слот для ручной reconciliation без второй отправки. Guard **in-memory**, не durable across restart; именно WEB-15 должен закрыть эту границу. [Протокол](./infra/orchestrator/CHATGPT_WEB_WEB14_FAILURE_HOLD.md). Существующая SQLite TaskInbox v17 и sidecar WEB-13 schema1 не мигрировались.

**Проверки:** 13/13 новых unit PASS (9 cross-platform, 4 Linux-only), в том числе 11 закрытых кодов, 20 concurrent calls→1 BrowserPort call, злонамеренная подмена exception, HOLD в момент получения нормального ответа, cross-scope/непривязанный guard, интеграция с WEB-13 lease/ACK. Полный regression локально **1292 OK (3 skipped)**, `compileall`, wheel `ai_agent_engine-0.3.39a0-py3-none-any.whl`, staged diff check PASS. [GitHub CI #44905071753](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44905071753): **Ubuntu Python 3.11/3.12/3.13 и wheel PASS**; общий Windows 3.12 **FAIL** лишь на прежней CI-WIN-001 (4 failures, 44 errors, 214 skipped), при этом **9 новых WEB-14 Windows tests PASS**, 4 Linux-only skipped. Общая CI матрица не зелёная. Нет live ChatGPT, реальной проверки auth/CAPTCHA/quotas, платного API, Netcup или production deploy; нет `POLICY_GO`, `TECH_GO`, `INTEGRATION_GO`.

**Что осталось:** WEB-01…14 `[x]` строго в ограниченном source/offline/mock объёме — **14/20**; WEB-15…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. Счётчик 169 прямых подпунктов/86 ранее `[x]` без изменений. **Следующий только WEB-15 по новой команде владельца:** durable agent/session/task/checkpoint/message queue, инспекция после crash и контролируемая reconciliation без дублирования внешнего эффекта. WEB-16 — интегральная offline-приёмка. Не заявлять настоящую устойчивую сессию ChatGPT, настоящие quota/интерфейс, обходимость CAPTCHA или живой доступ через обычную подписку.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-13 OFFLINE MOCK PASS → следующий WEB-14

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline/rollback до WEB-13:** `3db9044bc36af5f176093d781a07d3b73dda315a` (после новых чужих коммитов — адресный revert своих WEB-13 source/docs, не force reset). GitHub **source commit:** [`4b3350c10408ce1b5cf1b2252e7f52480d70d4d4`](https://github.com/vl-ktk/ai-agent-engine/commit/4b3350c10408ce1b5cf1b2252e7f52480d70d4d4), `0.3.38a0`, побайтно совпали 5 blob SHA и Git tree `b67d72890f37ea86805fff86d213bb14c2e5ee7d`. Это GitHub **исходник**, не серверный релиз. Последний *документированный*, не переизмеренный live Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; рабочая task SQLite v14 не затронута.

**WEB-13 [x] только Linux/offline mock:** opt-in `WebIdempotentDispatcher` связывает проверенный WEB-12 task/owner/pin/request/permission/model/capacity с **существующим** durable `TaskDeliveryManager` (SQLite v17, без миграции), плюс **отдельный** приватный sidecar journal v1 (0700/0600 + flock). Stable scoped correlation ID, raw token только в существующем delivery manager, в sidecar только token/request SHA-256, attempt 1–5, lease deadline, status `ACTIVE/DEFERRED/EXHAUSTED/VERIFIED/ACKED`, response SHA. Нет prompt/answer/secret в журнале. Только доказанный *до отправки* capacity отказ даёт bounded retry; неизвестный BrowserPort эффект, crash, expired lease и разрыв между SQLite commit → HOLD без второго запроса. Проверенный `TaskExecutionResponse v1` хешируется в sidecar **до** `SUCCEEDED`, затем `TaskDeliveryManager` ACK; crash до ACK не создаёт новую попытку. Два файла SQLite не атомарны вместе; **не заявлять exactly-once**, есть требование ручной reconciliation. [Протокол и гарантии](./infra/orchestrator/CHATGPT_WEB_WEB13_DELIVERY.md). Старый прямой `WebCoreTaskAdapter.execute` сам по себе не имеет WEB-13 durable wrapper; реальный WEB UI не подключён.

**Проверки:** 15/15 новых Linux unit PASS, включая настоящий `os._exit(37)` дочернего процесса внутри mock BrowserPort + повторный runtime/SQLite без второй отправки, double-delivery, безопасные capacity retries/lease/ACK-failure, секретность журнала; полный локальный regression **1279 OK (3 skipped)**; `compileall`, wheel `ai_agent_engine-0.3.38a0-py3-none-any.whl`, staged diff check PASS. [GitHub CI #44903904629](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44903904629): **Ubuntu 3.11/3.12/3.13 и wheel PASS**; Windows 3.12 общий **FAIL** на уже существующей CI-WIN-001 (4 failures, 44 errors, 210 skipped), все 15 новых WEB-13 Linux-only tests skipped, новых WEB-13 Windows failures нет. Общая CI-матрица **не** зелёная. Не использовались реальный ChatGPT, Netcup, production, платные API/секреты; `TECH_GO`, `POLICY_GO` и `INTEGRATION_GO` отсутствуют.

**Что осталось:** WEB-01…13 `[x]` строго в подтверждённом offline/mock объёме — **13/20**; WEB-14…20 `[ ]`; 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. Основные 169 прямых подпунктов/86 ранее закрытых не менялись. **Следующий только WEB-14 по новой команде владельца:** fault-injection auth/session expiration/rate-limit/timeout/UI drift/CAPTCHA/wrong project/model → безопасный HOLD без обхода защит. WEB-15 — durable recovery/reconciliation, WEB-16 — интегральная offline приёмка. Нет доказанного лимита обычной ChatGPT подписки, живого browser driver или разрешённого автоматического доступа.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-12 OFFLINE MOCK PASS → следующий WEB-13

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline/rollback перед WEB-12:** `f2adc93e50b98de917ff80d69deebf617fb6edc6` (при чужих коммитах только адресный revert изменений WEB-12). **Python source `0.3.37a0`**, не Netcup production. Последний документированный Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; приватные рабочие БД не трогали.

**WEB-12 [x] только Linux/offline mock:** `WebCoreTaskAdapter` связывает существующий durable `TaskInbox` + `OwnerScope` + pinned `SpecialistPin(provider=chatgpt_web)` с точной `TaskExecutionRequest v1`, WEB-08 instructions, `TaskPermissionGate.run(EXTERNAL_REQUEST)` и `SharedCapacity`. Взаимодействие `chatgpt_web` использует **тот же GPT pool** (`ProviderBudget('gpt')`, private SQLite schema **v17 без миграции**); чужой/mutated request, роль, неутверждённый provider, отсутствующий/revoked grant, нехватка слотов — отказ до mock BrowserPort. Подтверждённый mock ответ → строгий `TaskExecutionResponse v1` с `provider=chatgpt_web`, только текстом и без артефактов, затем `SUCCEEDED`/release. Неопределённый результат/сбой → task `RUNNING` и slot сохраняются до ручной recovery, без скрытого retry. [Контракт и ограничения](./infra/orchestrator/CHATGPT_WEB_WEB12_CORE_BRIDGE.md). **WEB13** ещё требуется для durable delivery identity/lease/ACK; реальный `ProjectMemoryStore`→WEB11 пока тоже не подключён.

**Проверки:** 17/17 новых WEB-12 Linux unit PASS, полный локальный regression **1264 OK (3 skipped)**, `compileall`, wheel `ai_agent_engine-0.3.37a0-py3-none-any.whl`, `git diff --check` PASS. [GitHub source commit `077e28f6def193d0060e56e3273f442568d4a9c1`](https://github.com/vl-ktk/ai-agent-engine/commit/077e28f6def193d0060e56e3273f442568d4a9c1): все 11 blob SHA и Git tree совпали с локальным commit. [CI #44902277270](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44902277270): **Ubuntu 3.11/3.12/3.13 и wheel PASS**; Windows 3.12 общий **FAIL** лишь на прежней CI-WIN-001 (4 failures, 44 errors, 195 skipped), WEB-11 19/19 Windows tests PASS, **17/17 новых WEB-12 unit skipped** по Linux-only; новых Windows падений нет, общая матрица не зелёная. Никакого live ChatGPT/Netcup/платного API, `POLICY_GO`/`TECH_GO` нет.

**План:** WEB-01…12 `[x]` только в подтверждённом offline объёме — **12/20**; WEB-13…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. Основные 169 подпунктов/86 ранее `[x]` не изменились. **Следующий только WEB-13 по новой команде владельца:** correlation/delivery ID, task lease, ACK, bounded retry и crash/double-delivery тест. Нет живого реального browser driver, доказанного лимита обычной ChatGPT подписки или новой политики разрешения.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-11 OFFLINE MOCK PASS → следующий WEB-12

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Baseline и rollback перед WEB-11:** `0b348d823846928196397cd5d0f2df3dea168020` (при чужих изменениях только адресный revert коммитов WEB-11). **Python source `0.3.36a0`**, не серверный релиз. Последняя документированная, не перепроверенная live версия Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; рабочая SQLite v14 не менялась.

**WEB-11 [x] только offline mock:** `WebChatHandoff` принимает WEB-10 `WebRotationReceipt` только при точной `COMMITTED` записи в SQLite-журнале и том же активном новом mock-чате. В той же FIFO повторно проверяются WEB-08 проектные инструкции + grant; затем owner-pinned свежий checkpoint (`owner/project/agent/task/checkpoint`, revision, SHA-256, verified/current) и до пяти approved memory facts (точные ID/revision/SHA-256). В `BrowserPort` отправляется ограниченный data-only JSON с текущей задачей и состоянием, **без** полного chat transcript и hidden reasoning. Чужой/устаревший/ложный scope, неподтверждённая память или ошибка mock-порта блокируют отправку. [Протокол WEB-11](./infra/orchestrator/CHATGPT_WEB_WEB11_HANDOFF.md). Реальные `ProjectMemoryStore`/TaskInbox/lease/ACK, ChatGPT UI и серверный restart ещё не интегрированы; текстовый эвристический фильтр не является формальной DLP-гарантией.

**Проверки локально:** 19/19 новых WEB-11 unit PASS; полный regression **1247 OK (3 skipped)**, `compileall`, wheel `ai_agent_engine-0.3.36a0-py3-none-any.whl`, `git diff --check` PASS. **GitHub source:** [commit `468c91e8150aa32bbd77de35c84d63dedf17306d`](https://github.com/vl-ktk/ai-agent-engine/commit/468c91e8150aa32bbd77de35c84d63dedf17306d), 11/11 blob SHA и точный tree SHA совпадают с локальным Git. [CI #44900933638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44900933638): Ubuntu 3.12/3.13 + wheel **PASS**, Ubuntu 3.11 в этом запуске отменён обновлением docs; [повторный CI #44901368899](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44901368899) на том же исходном коде: Linux 3.11/3.12/3.13 и wheel PASS; **19/19 новых Windows unit PASS**, общий Windows job **FAIL** на ранее известной CI-WIN-001 (4 failures, 44 errors, 178 skipped). Общая матрица не зелёная. Нет `POLICY_GO`/`TECH_GO` или live-доступа.

**Статус:** WEB-01…11 `[x]` лишь в узком offline/mock объёме — **11/20**; WEB-12…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. 169 прямых подпунктов/86 ранее закрытых не менялись. **Следующий только WEB-12 по новой команде владельца:** интеграция с TaskInbox/TaskPermissionGate/SharedCapacity и provider-neutral контрактом. Netcup, production, секреты, реальные проекты и платные API не тронуты.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-10 OFFLINE MOCK PASS → следующий WEB-11

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Git source baseline/rollback до WEB-10:** `d804ea5ffcae03ead914965458ca233d787ab31d` (при чужих коммитах только адресный revert своих изменений). **Исходный Python `0.3.35a1`**, не Netcup production. Последняя *документированная*, но не перепроверенная live версия Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14; VPS/рабочие БД не трогали.

**WEB-10 [x] только offline mock:** `WebAutomaticChatRotator` принимает последнюю проверенную WEB-09 оценку `ROTATE`/`EMERGENCY` и безопасно инициирует chat handoff, сохраняя owner/project/agent/task/checkpoint, exact Project membership, FIFO, прежний/new `conversation_id` и stable `rotation_id`. `ProjectChatManager.rotate_idempotent` **требует** injected mock `create_or_get_chat` без fallback; `SQLiteWebRotationJournal` сохраняет PREPARED/COMMITTED и цепочку. Параллельные дубли и retry возвращают тот же receipt; сбой до/после mock side effect и перед SQLite commit восстанавливается через тот же ключ без второго создания. Реальный дочерний Python process принудительно завершён `os._exit(37)` после mock create, новый runtime по SQLite восстанавливает переход и не создаёт второй чат. WEB-10 **не исполняет** заблокированную задачу повторно; TaskInbox/lease/ACK и полноценный серверный restart — WEB-12/13/15. [Протокол WEB-10](./infra/orchestrator/CHATGPT_WEB_WEB10_ROTATION.md).

**Проверки:** 17/17 новых WEB-10 unit PASS, повторный полный локальный regression **1228 OK (3 skipped)**, `compileall`, wheel `0.3.35a1`, `git diff --check` PASS. GitHub source: [основной commit `cf7dbf7`](https://github.com/vl-ktk/ai-agent-engine/commit/cf7dbf79062f9c57014791f55fc29ff46a222e8d), [Windows test-fixture fix `16d9fde`](https://github.com/vl-ktk/ai-agent-engine/commit/16d9fdebadc849f39ff0d30b789879f6e9dc6ea7), все blob SHA и Git tree локальных commits совпали. [Первый CI #44898591465](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44898591465) показал 17 новых WinError 32 (fixture cleanup), исправлено явным `closing`. **Повторный [CI #44898972473](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44898972473)**: Ubuntu Python 3.11/3.12/3.13 + wheel **PASS**; **17/17 новых WEB-10 Windows unit PASS**; общий Windows **FAIL** лишь на старой CI-WIN-001 (4 failures, 44 errors, 178 skipped). Общая матрица не зелёная. Ни автоматического реального Web ChatGPT, ни официального idempotency contract/лимитов подписки не подтверждено.

**Статус плана:** WEB-01…10 `[x]` строго в source/offline рамках — **10/20**; WEB-11…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`; 169 прямых подпунктов и ранее 86/169 без изменений. **Следующий только WEB-11 [ ] по новой команде владельца** — scoped checkpoint/state/instructions/memory при смене чата без полного архива/чужих данных. Нет расходов, секретов, новых платных API, реального UI или Netcup публикации.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-09 OFFLINE MOCK PASS → следующий WEB-10

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Git source baseline/rollback до WEB-09:** `ea881a5fdfea5900a58e016748708be3ec0e2c22` (при чужих правках только адресный revert собственных commits). **Новый исходный Python `0.3.34a0`**, не Netcup production. Последняя **документированная**, не live-перепроверенная версия Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14; VPS/БД не трогали.

**WEB-09 [x] только offline mock:** `WebContextMonitor` с pinned per-agent `TrustedAgentContextPolicy`, независимым `ScopedContextUsageSource` и exact/bounded/unknown evidence верифицирует активный `ProjectChatManager` mock conversation, owner/project/agent/ChatGPT Project/profile/mailbox/current/verified в агентной FIFO после WEB-04/06/07/08, **до** BrowserPort. Процент от консервативной верхней границы (учитывает полный system/user текст и reserve): 60% `WARN` (допуск + статус), 75% `ROTATE` (запрет до будущего WEB-10), 90% `EMERGENCY` (запрет); неизвестная/ложная/старая/регрессирующая оценка `HOLD` или fail-closed. Нет точного токен-счётчика веба, гарантии отсутствия лживого правдоподобного mock proof, автоматической ротации, persistent состояния или живой авторизации. [Протокол WEB-09](./infra/orchestrator/CHATGPT_WEB_WEB09_CONTEXT_PRESSURE.md).

**Проверки:** 15/15 новых unit, полный локальный regression **1211 OK (3 skipped)**, `compileall`, wheel `ai_agent_engine-0.3.34a0-py3-none-any.whl`, `git diff --check` PASS. GitHub source [commit `23634b0bdda26111307baeb05cbe6016221df29e`](https://github.com/vl-ktk/ai-agent-engine/commit/23634b0bdda26111307baeb05cbe6016221df29e): все 10/10 blob SHA и точный Git tree совпали. [CI #44897250136](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44897250136): Linux 3.11/3.12/3.13 и wheel PASS; **общий Windows FAIL** (4 failures, 44 errors, 178 skipped) по старому CI-WIN-001; все **15/15 WEB-09 Windows unit PASS**. Не объявлять всю матрицу зелёной.

**Статус плана:** WEB-01…09 `[x]` строго в source/offline рамках — **9/20**. WEB-10…20 `[ ]`, 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`; 169 прямых подпунктов и прежние 86/169 без изменений. **Следующий только WEB-10 [ ] по новой команде владельца** — автоматическая ротация mock-чата внутри того же проекта, exact lineage/task/agent, crash/retry и отсутствие дублирующих эффектов. WEB-11…20 без новой команды не начинать. Нет новых расходов, реальных ChatGPT/Netcup-операций или платных API.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-08 OFFLINE MOCK PASS → следующий WEB-09

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Git source baseline / rollback до WEB-08:** `84501d99996039f6fab6015280c9e0290e6e04c7` (при чужих последующих изменениях только адресный revert своих commit). **Новый исходный Python `0.3.33a0`**, не Netcup production. По последней документальной проверке Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14; VPS сейчас не проверялся и не менялся.

**WEB-08 [x] только offline mock:** добавлен `WebInstructionBootstrap` с owner-approved `TrustedAgentInstructionPolicy` и injected scoped mock `ScopedInstructionSource` + `InstructionGrantVerifier`; на каждом turn свежий snapshot с точной принадлежностью, revision, SHA-256, role, current/verified и отдельным mock grant proof; mismatch/старые или чужие инструкции/ошибка — отказ без отправки. WEB-04 membership → WEB-06 model → WEB-07 effort → WEB-08 source+grant проверяются в одной per-agent FIFO до `BrowserPort.complete`. Legacy inline instructions запрещены для WEB-08, grant не создаётся текстом инструкции. Подробности: [WEB-08](./infra/orchestrator/CHATGPT_WEB_WEB08_INSTRUCTIONS.md). **Не** фактический серверный ProjectMemoryStore/TaskPermissionGate, ChatGPT UI, live adapter или доступ к лимитам подписки.

**Проверки:** 23/23 новых WEB-08 unit PASS, полный локальный regression **1196 OK (3 skipped)**, `compileall`, diff check и wheel `ai_agent_engine-0.3.33a0-py3-none-any.whl` PASS, файл instructions присутствует в пакете. GitHub source [commit `54d4333df853b4291ab4f8121e8f20e98b982530`](https://github.com/vl-ktk/ai-agent-engine/commit/54d4333df853b4291ab4f8121e8f20e98b982530): 10/10 точных blob SHA и Git tree совпали, `main` подтверждён. [CI #44895009301](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44895009301): Ubuntu Python 3.11/3.12/3.13 и wheel **PASS**; общий Windows **FAIL** (4 failures, 44 errors, 178 skipped) по старому CI-WIN-001 (`fcntl`/`pwd`/`grp`), все **23 WEB-08 Windows unit PASS**. Общая матрица не зелёная.

**План:** WEB-01…08 `[x]` строго в документированных source/offline рамках — **8/20**, WEB-09…20 `[ ]`; 169 прямых подпунктов и прежние 86/169 без изменений. 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`, обычный ChatGPT allowance не подтверждён. **Следующий только WEB-09 [ ] по новой команде владельца** — предупреждение/ротация контекста по регулируемым 60/75/90% при неизвестном точном счётчике, безопасная деградация. Не начинать WEB-10…20 без новой команды. Нет новых расходов, секретов, изменения Netcup, рабочих БД или публикации real ChatGPT.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-07 OFFLINE MOCK PASS → следующий WEB-08

**Единственный источник:** `vl-ktk/ai-agent-engine/main`. **Git source baseline перед WEB-07 / rollback:** `246bfe80191c891632cb0af0b21807b597ec7f68` (откат только адресным revert изменений WEB-07, без перезаписи чужих commit). **Исходный Python `0.3.32a0`**, это не Netcup production. По последней документальной проверке Netcup controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14; в WEB-07 состояние VPS не проверялось и не менялось.

**WEB-07 [x] только offline mock:** в `chatgpt_web_reasoning.py` добавлены per-model/ChatGPT Project immutable каталоги effort, per-agent policy и `ReasoningSelectionEvidence`; `WebAgentModelRegistry` обеспечивает task override/default и **обязательное** сочетание допустимых модели и reasoning effort, fresh WEB-04 membership, WEB-06 model proof, WEB-07 effort proof в **одной FIFO до BrowserPort.complete**. При неизвестном/чужом/mismatch/отказе селектора — fail-closed без silent fallback и повторной отправки. Документация: [WEB-07](./infra/orchestrator/CHATGPT_WEB_WEB07_REASONING_SELECTION.md). **Нет** реальной автоматизации ChatGPT, доступных UI-режимов/подписочных квот, live browser profile, long-term persistence или policy approval.

**Проверки:** 22/22 новых WEB-07 unit PASS; полный локальный regression **1173 OK (3 skipped)**; `compileall`, `git diff --check` и wheel `ai_agent_engine-0.3.32a0-py3-none-any.whl` PASS (reasoning module включён). GitHub исходный [commit `5a77e015ebbd9d37638493cff30c42b79f5b1a53`](https://github.com/vl-ktk/ai-agent-engine/commit/5a77e015ebbd9d37638493cff30c42b79f5b1a53): все 9/9 blob SHA и точный Git tree проверены, `main` подтверждён. [CI #44894136371](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44894136371): Ubuntu 3.11/3.12/3.13 и wheel **PASS**; общий Windows **FAIL** (4 failures, 44 errors, 178 skipped) по прежнему CI-WIN-001 (`fcntl`/`pwd`/`grp`), все **22 WEB-07 Windows unit PASS**. Общая матрица не зелёная.

**План:** WEB-01…07 `[x]` только в доказанном source/offline объёме — **7/20**, WEB-08…20 `[ ]`; прямые 169 подпунктов и ранее выполненные 86 не изменены. 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. **Следующий только WEB-08 [ ] по новой команде Владислава:** versioned project instructions + trusted scoped bootstrap, роль/grant и отказ при чужой/устаревшей ревизии. Не переходить к WEB-09…20 одновременно. Нет новых затрат, изменений секретов, рабочих БД, Netcup, подписок или ChatGPT UI.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-06 OFFLINE MOCK PASS → следующий WEB-07

**Единственный источник:** `vl-ktk/ai-agent-engine/main`. **Git baseline/source rollback до WEB-06:** `44e2904dc9f5f40784298a09936063d57a1daaf9` (откат только адресным revert при чужих новых изменениях). **Новый Python source `0.3.31a0`**, это не Netcup production. **Netcup не трогали:** последняя записанная версия controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, SQLite v14; текущий live VPS не проверялся.

**WEB-06 [x] строго offline mock:** `ai_agent_engine/chatgpt_web_models.py` предоставляет `TrustedProjectModelCatalog`, `TrustedAgentModelPolicy`, `WebAgentModelRegistry` с моделью по умолчанию и разрешённым выбором для отдельной задачи. При регистрации обязательны WEB-04 trusted project binding и разрешение выбранных моделей как в проектном, так и в provider catalog. WEB-06 `run` вызывает свежий mock selector proof с точными project/agent/profile/mailbox/model внутри той же FIFO после membership proof, до browser-turn. Unknown/not-allowed/mismatch/error — отказ без silent fallback и без отправки, политика pinned. [WEB-06 контракт и тесты](./infra/orchestrator/CHATGPT_WEB_WEB06_MODEL_SELECTION.md). **Нет** живой UI модели, уровней рассуждений WEB-07, обычного ChatGPT allowance, авторизации, live ChatGPT.

**Проверки:** 18/18 новых unit PASS, общий regression **1151 OK (3 skipped)**, `compileall`, diff check, wheel `ai_agent_engine-0.3.31a0-py3-none-any.whl` PASS (с `chatgpt_web_models.py`). GitHub source commit [`cf34882087d95a314f27b99fff0e7f1e4826ef72`](https://github.com/vl-ktk/ai-agent-engine/commit/cf34882087d95a314f27b99fff0e7f1e4826ef72): 10/10 blobs и точный Git tree проверены. [CI #44891594867](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44891594867): Ubuntu 3.11/3.12/3.13 и wheel PASS, общий Windows FAIL (4 failures, 44 errors) на прежнем CI-WIN-001; все 18 новых WEB-06 Windows tests PASS. Не считать общий CI зелёным.

**План:** WEB-01…06 [x] в доказанных source/offline рамках, **6/20**, WEB-07…20 [ ]; 169 прямых задач/86 ранее закрытых без изменений; 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 `POLICY_HOLD`. **Следующий только WEB-07 [ ]**, по новой команде владельца: reasoning effort и точный отказ при неподтверждённом уровне. Не начинать WEB-08…20.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-05 OFFLINE MOCK PASS → следующий WEB-06

**Источник истины:** `vl-ktk/ai-agent-engine/main`. **Source baseline/rollback перед WEB-05:** `99069ed33b9894987dfad202a5e80353cccb22c2` (при новых чужих коммитах только адресный revert). **Новый исходный пакет:** `0.3.30a0`, **не** production. **Netcup не трогали:** последний записанный controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite v14; живой VPS не проверялся.

**WEB-05 [x] только offline mock:** `ai_agent_engine/chatgpt_web_chats.py` добавляет `ProjectChatManager` и отдельный `ScopedProjectChatPort`. Один активный conversation на агента, `create_initial/rotate`, цепочка predecessor/next, история со scope проверкой. `WebAgentSessionRegistry.scoped_project_operation()` требует повторный WEB-04 membership proof и удерживает отдельную per-agent FIFO до завершения chat creation. Нет root fallback: mock-port получает точный доверенный `chatgpt_project_id`, его ответ обязан совпадать с проектом и логическими профилем/почтой; malformed/duplicate чужой ID/error не изменяют active/history. Порты агентов разделены и не могут переиспользоваться. **НЕТ** live ChatGPT chat/UI/авторизации, persistence/restart, передачи содержания старого чата и фактической работы через подписку. [Спецификация и тесты WEB-05](./infra/orchestrator/CHATGPT_WEB_WEB05_CHAT_LIFECYCLE.md).

**Проверки:** 17/17 новых unit PASS; полный локальный regression **1133 OK (3 skipped)**; wheel `ai_agent_engine-0.3.30a0-py3-none-any.whl`, `compileall`, diff check PASS. GitHub исходный commit [`c2047e9b59246e47e05178c67bae3636fc8371c6`](https://github.com/vl-ktk/ai-agent-engine/commit/c2047e9b59246e47e05178c67bae3636fc8371c6), 10/10 blob SHA + точный tree проверены. [CI #44889580956](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44889580956): Ubuntu 3.11/3.12/3.13 и wheel PASS; общий Windows FAIL по старому CI-WIN-001 (4 failures, 44 errors), но **все 17 новых WEB-05 Windows tests PASS**. Общий CI не зелёный.

**Статус:** WEB-01…05 [x] в source/offline границах **5/20**, WEB-06…20 [ ]; глобальные 86/169 ранее закрытых и 7.11 `[ ] PARTIAL` неизменны, 7.12 HOLD, WEB-17 `POLICY_HOLD`. **Следующий только WEB-06 [ ]** по новой команде владельца: выбор доступного model ID для агента/задачи и отказ неподдерживаемого без fallback. Не начинать WEB-07…20.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-04 OFFLINE MOCK PASS → следующий WEB-05

**Единственный источник:** `vl-ktk/ai-agent-engine/main`. **База/source rollback до WEB-04:** `ae6f027411c83c90af8569e57776abd02bc211a0` (при чужих последующих изменениях только адресный revert). **Исходная Python-версия:** `0.3.29a0`, это не production. **Netcup не трогали:** по последней зафиксированной проверке controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite `v14`; live VPS на WEB-04 не проверялся.

**Сделан только WEB-04 [x] в offline mock:** `ai_agent_engine/chatgpt_web_projects.py` вводит доверенное неизменяемое сопоставление `(owner_id, project_id) → chatgpt_project_id`, запрет дублирования/перепривязки. `WebAgentSessionRegistry` при переданных `project_registry + project_verifier` требует известный project при регистрации и *свежий* exact-scope `ProjectMembershipEvidence` перед **каждым** mock browser-turn (owner, internal/external project, agent, profile/mailbox, строго bool True). Wrong/missing/foreign/error — fail-closed **до** `BrowserPort.complete`. WEB-03 mock-only режим оставлен для старых тестов, его нельзя принимать за real project verification. [WEB-04 спецификация и границы](./infra/orchestrator/CHATGPT_WEB_WEB04_PROJECT_MEMBERSHIP.md). **Нет реального UI membership, чатов, login, account automation, cookie/token/платного API.**

**Проверки:** 14/14 новых unit PASS, `python -m unittest discover -s tests -q` **1116 OK, 3 skipped**, `compileall`, `git diff --check`, wheel `ai_agent_engine-0.3.29a0-py3-none-any.whl` с включённым модулем PASS. Из-за отсутствующего локально `python -m build` wheel собран `pip wheel --no-deps --no-build-isolation` с установленным `setuptools==84.2.1`; это не ошибка source. **GitHub WEB-04:** исходный commit [`bcad9ace81a0f97e0aa2c7e5198692bb8b0cf31e`](https://github.com/vl-ktk/ai-agent-engine/commit/bcad9ace81a0f97e0aa2c7e5198692bb8b0cf31e); 10/10 blob SHA и tree SHA точно проверены, `main` подтверждён. [CI #44885546675](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44885546675): Ubuntu Python 3.11/3.12/3.13 + wheel **PASS**; **общий Windows Python 3.12 FAIL** по ранее известному CI-WIN-001 (4 failures, 44 errors). Все **14 новых WEB-04 тестов на Windows PASS** по логам. Матрица целиком **красная** по старой ошибке.

**Статус плана:** WEB-01…04 [x] в своих доказанных границах, **4/20**, WEB-05…20 [ ]; основные 169 задач, прежние 86/169 `[x]` без изменений. 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 policy `HOLD`, ordinary ChatGPT allowance не подтверждён. **Следующий только WEB-05 [ ]**, после новой команды владельца: scoped mock ChatManager, agent→active conversation, создание в своём ChatGPT Project и predecessor/next, отрицательные тесты. WEB-06…20 не начинать одновременно.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-03 OFFLINE MOCK PASS → следующий WEB-04

**Единственный источник:** `vl-ktk/ai-agent-engine/main`. **Git baseline / source rollback до WEB-03:** `62fc0f060268cd033baf2371505d74b27946bc32` (при новых чужих commit откатить только WEB-03, не перезаписывать ветку). **Новая source Python-версия:** `0.3.28a0`, не Netcup production. **Production не трогали:** последняя записанная версия controller `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая SQLite `v14`; live VPS не перепроверяли.

**Текущий WEB-03 [x] закрыт строго как offline mock:** `ai_agent_engine/chatgpt_web_sessions.py` фиксирует доверенные `owner_id/project_id/agent_id/role/instructions` и отдельные *логические* SHA-256 `profile_key`/`mailbox_key`. Для каждого агента создаёт эксклюзивный `ScopedBrowserPort` (обязательное совпадение обоих ключей) и FIFO очередь, раздельную от других агентов. Смена scope и повторное использование порта запрещены, чужие owner/project/agent IDs отвергаются до вызова браузера; декларативные action names **не дают** реальных grants. Новые задачи одного агента выполняются последовательно, другого — параллельно; при ошибке очередь освобождается. **Нет** реальных вкладок/профилей Chrome, аутентификации, durable mailbox, ChatGPT Project binding и live модели. Протокол: [WEB-03](./infra/orchestrator/CHATGPT_WEB_WEB03_SESSIONS.md).

**Проверки:** 14/14 новых unit PASS, в том числе реальный параллельный threading mock с двумя агентами, FIFO и fault/recovery queue; `python -m unittest discover -s tests -q`: **1102 OK, 3 skipped**; `compileall`, `git diff --check` и wheel `ai_agent_engine-0.3.28a0-py3-none-any.whl` PASS. Старые SIWC/GPTTaskExecutor/TaskInbox/SharedCapacity/TaskPermissionGate не менялись; никакого ChatGPT login/cookies/web/paid API/Netcup. Общая CI Windows-проблема CI-WIN-001 из предыдущего шага остаётся открыта, не выдавать общую матрицу за зелёную без её результата на новом коммите.

**GitHub WEB-03:** code source commit [`04f8ab543b16b08bc2a9d355bde1cb93e1d61f72`](https://github.com/vl-ktk/ai-agent-engine/commit/04f8ab543b16b08bc2a9d355bde1cb93e1d61f72), опубликованные 9/9 Git blobs и точный tree SHA подтверждены. [CI #44884522475](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44884522475): Ubuntu Python 3.11/3.12/3.13 **PASS**, isolated wheel **PASS**, **Windows Python 3.12 FAIL** по известному [CI-WIN-001](./docs/KNOWN_ISSUES.md) (`fcntl`/`pwd`/`grp`, POSIX-only функции; 4 failures + 44 errors). Все **14 новых WEB-03 тестов Windows PASS** по job log. Общая матрица остаётся **красной**, Windows-совместимость не объявлять готовой.

**Статус плана:** WEB-01/02/03 [x] в своих границах, **3/20**, WEB-04…20 [ ]; глобальные 169 задач и прежние 86/169 завершённых неизменны. 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 policy `HOLD`; ни одного разрешённого живого обычного ChatGPT запроса нет. **Следующий строго WEB-04 [ ]**, только по новой команде владельца: trusted `project_id`→`chatgpt_project_id`, mock проверка membership/cross-project refusal. Не начинать WEB-05…20 одновременно.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-02 SOURCE/OFFLINE PASS → следующий WEB-03

**Источник:** `vl-ktk/ai-agent-engine/main`. **Базовый Git SHA до WEB-02 / source rollback:** `376f3c27382186b01debcbbf3a6a8d6d95c50445` (при будущих изменениях откатывать адресно, не переписывая чужой `main`). **Новая исходная версия Python-пакета:** `0.3.27a0` (не production release). **Netcup НЕ трогали:** из последней записи production controller `v0.3.11a0`, релиз/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая SQLite `v14`; текущий live статус не перепроверялся.

**Текущий пункт WEB-02 [x] выполнен только как source/offline:** `ai_agent_engine/chatgpt_web.py` содержит сменяемый `ModelRouter` provider `chatgpt_web`, `ChatGPTWebConfig(enabled=False)` и абстрактный `BrowserPort`; без реального CDP/HTTP/login, чтения credentials и web-запросов. Регистрируемые модели явные. Disabled route отвергается до создания mock, отсутствующий driver или неподтверждённый ответ — fail-closed; скрытых повторов и tool calls нет. Действующие `gpt_siwc`, `GPTTaskExecutor`/TaskInbox/SharedCapacity/TaskPermissionGate не менялись. Документация: [WEB-02](./infra/orchestrator/CHATGPT_WEB_WEB02_ADAPTER.md).

**Реальные проверки:** 12/12 WEB-02 unittest PASS; полный локальный `python -m unittest discover -s tests -q`: **1088 OK, 3 skipped**, exit 0; `compileall`, `git diff --check` и сборка wheel **`ai_agent_engine-0.3.27a0-py3-none-any.whl` PASS**, архив содержит `chatgpt_web.py`. Никаких ChatGPT, личных cookies/tokens, paid API или Netcup/live/production вызовов. **Это не готовая многоагентная Web ChatGPT система**, не полный WEB-16 OFFLINE_PASS и не POLICY_GO.

**GitHub после WEB-02:** исходники опубликованы commit [`f120938823ca89b6c43ddfb0b0fc83a412202576`](https://github.com/vl-ktk/ai-agent-engine/commit/f120938823ca89b6c43ddfb0b0fc83a412202576), проверены 9/9 точных Git blob SHA. [CI #44882782277](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44882782277): **Ubuntu Python 3.11/3.12/3.13 PASS**, isolated wheel **PASS**; **Windows Python 3.12 FAIL** по известному [CI-WIN-001](./docs/KNOWN_ISSUES.md) (`fcntl`/`pwd`/`grp` и другие POSIX-допущения, 4 failures + 44 import/runtime errors); **все 12 новых WEB-02 тестов на Windows PASS**. Поэтому общий CI **не зелёный**; Windows-совместимость вне текущего WEB-02, проблему не закрывали.

**Далее строго WEB-03 [ ]** по новой команде владельца: стабильный `agent_id`, отдельная session/profile/queue и изоляция двух агентов на mock browser; не начинать WEB-04…20 одним заходом. Основные 169 и 86/169 выполненных не менялись; WEB checklist **2/20 [x]**, 18/20 [ ]; 7.11 `[ ] PARTIAL`, 7.12 HOLD, WEB-17 policy остаётся `HOLD`.

---

# АРХИВ HANDOFF — 21.11.2026 / WEB-01 SOURCE REVIEW COMPLETE → следующий WEB-02

**Единственный источник:** [`vl-ktk/ai-agent-engine/main`](https://github.com/vl-ktk/ai-agent-engine/tree/main). **База текущей source-правки:** `06e30efb347f344b084788a3850bfddaecaf0681` (откат изменений WEB-01 при отсутствии последующих зависимых commit). Production **не меняли**: согласно предыдущему HANDOFF контроллер `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite `v14`; **текущий live Netcup не проверяли**.

**Выполнен только WEB-01 [x]:** проверены публичные pinned исходники [Octo-Lex/ChatGPT-Web2API](https://github.com/Octo-Lex/ChatGPT-Web2API/tree/497527dceabfa3f95961e23c291e618c5570f1ac) и [cromat/chatgpt-web-session-proxy](https://github.com/cromat/chatgpt-web-session-proxy/tree/753d7d8c5f0fa3fe5f342839b016dfb18b781b0b): архитектура, версии, лицензии, runtime/development dependencies, сессии, проекты, model/effort, ошибки, тестовые примеры и текущие условия OpenAI. Итог: [`infra/orchestrator/CHATGPT_WEB_WEB01_REFERENCE_REVIEW.md`](./infra/orchestrator/CHATGPT_WEB_WEB01_REFERENCE_REVIEW.md). Решение: **свой Python adapter + mock browser**, переиспользовать идеи scoped sessions/queue/guards; не переносить неофициальные `backend-api`/access tokens, общий MCP SSE tab, prompt-based tool effects или fail-open выбор модели.

**Проверки:** read-only сравнение GitHub файлов, manifest/LICENSE/README и исходников, сверка с provider/task contracts движка и официальными правилами OpenAI, контроль статусов roadmap/реестра. **Не выполнялось:** установка/сборка чужих проектов, unit/CI/E2E, личный ChatGPT web/проверка Chat-лимитов, доступ к cookies/секретам, Netcup/production deploy. **WEB-01 — source review, не OFFLINE/LIVE/POLICY PASS.**

**Далее строго WEB-02 [ ]** после новой команды владельца: создать **отключённый по умолчанию** `chatgpt_web` Python provider adapter + абстракцию mock-browser, совместить с текущими provider contracts, сохранить `gpt_siwc`, проверить unit PASS при mock вызове и отключённом флаге. Не начинать WEB-03…20 одновременно. **7.11 [ ] PARTIAL**, 7.12 HOLD; checklist **1/20 WEB [x], 19/20 [ ]** при прежних **86/169** основных задач. Live/policy и разрешение на автоматизацию — отдельный gate WEB-17+, текущий `POLICY_HOLD`.

---

# АРХИВ HANDOFF — 21.11.2026 / исходная постановка ChatGPT Web First

**Детализация по команде владельца 21.11.2026:** внутри текущего 7.11 теперь есть исполняемый чек-лист **WEB-01…WEB-20**, все `[ ]`. Первый следующий шаг — **WEB-01: углублённый разбор двух референсов**; затем последовательно WEB-02…16 offline, WEB-17 policy, WEB-18…19 только при допустимости/отдельном одобрении, WEB-20 итоговый gate. 169 старых основных подпунктов и их статусы не менялись; 7.11 остаётся `[ ] PARTIAL`. Точное текущее состояние в [roadmap](./IMPLEMENTATION_ROADMAP.md) и [реестре](./docs/STATUS_REGISTER.md). Предыдущий Git head для отката этой документационной поправки: `869f15a4dea7bbb10a28589e038be91dd61c06ba`. Production `v0.3.11a0` / release `0e04af007375d82daf8f7d3b36c71abb0c784e0b` / task SQLite `v14` **по последнему HANDOFF**, живой сервер этой записью не проверяли и не меняли. Код адаптера и live вызовы не выполняли.

**Контроль полноты статусов (21.11.2026):** [docs/STATUS_REGISTER.md](./docs/STATUS_REGISTER.md) — 86/169 закрытых по документированным тестам, 83 открытых; отдельно незавершённый Secure Vault 7.7A, частичные 7.7/7.8/7.9/7.11, source-only [x] 7.10 и unverified ordinary Web ChatGPT. Реестр различает source/offline/isolated live/production. Отчёт о реальном Netcup — по последним подтверждениям предыдущих HANDOFF, в этой документационной операции live повторно не проверялся. Источник для отката этой записи `b1bea8c94bbc03832d7ea7657cf7a03647e73452`.

**Новая команда владельца:** обновить план так, чтобы **первым выполняемым действием текущего 7.11 стала разработка `chatgpt_web`**, а дальнейшие зависимые архитектурные функции и этапы оставались `HOLD` до проверяемого подключения. Эта команда **документационная**: код, live браузер/подписка, production и секреты не трогать. Подробности и критерии в [infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md](./infra/orchestrator/CHATGPT_WEB_FIRST_GATE.md) и [IMPLEMENTATION_ROADMAP.md](./IMPLEMENTATION_ROADMAP.md). Все 11 глобальных этапов и 169 основных подпунктов сохранены.

**Следующий конкретный подшаг после отдельной команды на реализацию:** исходники на актуальном `main`, новая отключённая по умолчанию реализация `chatgpt_web` через существующие provider contracts, mock browser, role/project/chat registry, TaskInbox/SharedCapacity/TaskPermissionGate, версионируемые инструкции/effort, rotation и fail-closed тесты. Доказать OFFLINE PASS. Затем отдельное owner-решение и проверка текущих условий допустимости до любого live/automated web ChatGPT; `TECH_GO` без `POLICY_GO` не разблокирует зависимые функции. Запрет подменять обычный Chat лимитами SIWC/Codex/Work и платным API без явного нового решения.

**Девять обсуждённых архитектурных тем:** постоянная идентичность чатов в том же проекте; приблизительные пороги и смена чата; атомарный перенос; server+versioned-memory; project instructions/model effort; роли и единое ядро; project isolation и разрешённая shared knowledge; durable MessageBus; отказоустойчивость и GO/HOLD. Школа на доступном Instant и университет только после трёх независимых подтверждённых содержательных неудач (в школе/проектах суммарно), без обучения весов. Это требования будущих частей 7–11, **не объявлены реализованными**. Не считать обсуждение подтверждением фактических лимитов ChatGPT или официальной совместимости стороннего web bridge.

**Фактическое состояние без изменений:** `7.11 [ ] PARTIAL`, `7.12` не начинать; Netcup production core `v0.3.11a0`; release/rollback ID `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite `v14`. Исходный Git commit до документального обновления: `6d3e8f88f392914927f884423f4942034db3ad5f` (rollback документации при отсутствии конкурирующих изменений). Проверки в этом шаге: только документальные/структурные, не build, не live, не deploy.

---

# HANDOFF — 20.11.2026 / решение владельца: веб-ChatGPT adapter в текущую разработку

**Поручено только зафиксировать в действующем плане.** На текущем 7.11 владелец выбрал направление `chatgpt_web` как приоритет для следующей source-only/offline разработки. Референсы: Octo-Lex/ChatGPT-Web2API и cromat/chatgpt-web-session-proxy; использовать только как образцы, не считать готовым production API. Первый шаг после новой команды: отключённый по умолчанию provider adapter с mocked browser, отдельными агентными сессиями и проверкой TaskInbox/SharedCapacity/TaskPermissionGate, без реального ChatGPT-вызова. Риск неофициальной автоматизации и точный лимит обычного Chat/Instant не сняты; любой live-тест и эксплуатация — отдельное решение владельца. Сохранить официальный SIWC, не трогать токены, cookies, Netcup, production SQLite, GitHub Actions owner jobs.

**Состояние до и после этой документационной правки:** источник до правки `5dbbaba06c59e340d7fe8c83e3c7490fcb32ec88`; live core `v0.3.11a0`, release/rollback `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite `v14`. 7.11 `[ ] PARTIAL`; 7.12 не начинать. Никаких тестов моделей или production-выкладки по этому решению не выполнено.

---

# HANDOFF — 20.11.2026 / 7.11, изолированный Netcup GPT+Claude E2E LIVE PASS

**Источник на входе:** GitHub `vl-ktk/ai-agent-engine/main`
`86c8bce1d62cc84cbf6a0ba90924e0aa5e2679ea` (source rollback перед
этой исключительно документационной правкой). Владелец просил фиксировать
все повторяемые причины и сразу добавлять защиту. `docs/KNOWN_ISSUES.md`
содержит запись AE-711-001 с подтверждённым исправлением временного
root-owned source после [PR #106](https://github.com/vl-ktk/ai-agent-engine/pull/106).

**Реальная приёмка:** [Netcup OFFLINE #44807319708](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44807319708)
вернул `OFFLINE_PASS`, runtime файлы читаются и пакет доступен. Затем
строго однократный [owner LIVE #44808394097](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44808394097)
вернул `LIVE_PASS`: один настоящий GPT и один личный Claude Pro,
CPU wait/provider rolling quota, отсутствие delivery на ожидании,
durable disposable SQLite v17, без автоматических повторов и paid API
fallback. Секреты и модельные ответы в журнал не выводились.

**Netcup production БЕЗ изменений:** controller core **v0.3.11a0**,
release/rollback id `0e04af007375d82daf8f7d3b36c71abb0c784e0b`,
рабочая task SQLite **v14**, systemd без перезапуска, backup hook v14–v17
ранее верифицирован. Числа из disposable acceptance `cpu_slots=1`,
GPT `1 параллельно, 2/300 секунд`, Claude `1 параллельно, 1/300 секунд`
относятся **только к тесту**, production-policy не утверждена.

**Остаётся:** 7.11 **`[ ] PARTIAL`**, 7.12 не начинать. Для полного
закрытия: отдельное owner-approved решение о численных production-лимитах
и изменении рабочей SQLite v14→v17; source-интеграция единого SharedCapacity
в постоянный trusted Netcup dispatcher, бэкап/restore/rollback, test release,
повторная проверка live версии непосредственно до выкладки. Миграция
working task DB и production promotion не делались и не являются
автоматическим следствием пройденного isolated E2E.

---

# HANDOFF — 20.11.2026 / 7.11, причина импорта подтверждена, fix source-only

**Источник на входе:** GitHub `vl-ktk/ai-agent-engine/main`
`79a694389d6a1ae4b6ea90ad95baebb47322ed07` (source rollback до этой
правки). Владелец разрешил фиксировать повторяемые проблемы и сразу
закрывать их причины и регрессионные проверки. Новый реестр:
`docs/KNOWN_ISSUES.md`.

**Подтверждение:** [Netcup owner run #44805647740](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44805647740)
вернул `missing_module=ai_agent_engine.task_stage7_11_acceptance`,
`runtime_file_readable=false`, `runtime_package_traversable=false`:
нечитаемый root-owned каталог временного пакета для `ae-runtime`.
Никаких вызовов моделей, обновления OAuth, live SQLite или сервисов.
Live controller core **v0.3.11a0**, неизменный release/rollback id
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, рабочая task SQLite v14,
backup hook проверен на совместимость v14–v17.

**Изменение в этой source-правке:**
`ops/admin-scripts/stage7_11_capacity_live_acceptance.py` после копирования
разрешённого пакета во временную директорию рекурсивно назначает владельцем
**только этой копии** точные uid/gid `ae-runtime`, без изменения источника,
production, modes и секретов. Обновлён его вызов в offline diagnostic.
Два регрессионных теста проверяют рекурсивное владение и отказ от uid 0;
старый symlink guard сохранён. После GitHub CI запускать только изолированную
**OFFLINE** диагностику на Netcup, убедиться в `OFFLINE_PASS`, затем отдельным
решением повторить не более одной live GPT+Claude acceptance. Не путать
исправление чтения пакета с приёмкой 7.11 целиком. `7.11 [ ] PARTIAL`,
7.12 не начинать.

---

# HANDOFF — 20.11.2026, 7.11 / Python import probe must never fail before receipt

**Источник при принятии:** GitHub `vl-ktk/ai-agent-engine/main`
`7715c25e2eb886a749d25e986116c9094acf11eb` (source rollback до этой
правки). Source-only PR #104 `154d47f10fceb35112e7514e39941365c725588c`
прошёл Linux 3.11/3.12/3.13 + wheel CI; Windows остался с прежними POSIX
ошибками. Owner one-shot [run 44804634344](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44804634344)
**PASS в выполнении диагностики**, но ребёнок вернул **пустой stdout**,
отчёт `ProcessUnavailable`, `missing_module=unknown`. Значения
`private_package_visible=false` и `source_file_readable=false` в этом
случае — **заглушки по умолчанию, не фактическое доказательство прав**.
`model_calls=false`, `oauth_refresh=false`, рабочая БД и службы без изменений.

**Текущая правка:** обернуть все проверки `find_spec`/пути в перехват ошибок
внутри одноразового subprocess; до запуска Python независимо проверить
`/usr/bin/test -r` исходного файла и `-x` пакета от имени `ae-runtime`,
вывести только два boolean. Если Python упадёт при introspection, безопасный
JSON всё равно должен объяснить тип исключения. Локальные тесты офлайн,
без вызовов моделей. После source CI — только одно новое owner offline-only
задание, затем исправить строго установленную причину отдельной правкой.
`7.11 [ ] PARTIAL`, 7.12 не начинать. Production release/rollback id
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, core 0.3.11a0,
рабочая task SQLite v14; никаких production изменений.

---

# HANDOFF — 20.11.2026, этап 7.11 / уточнение отсутствующего Python-модуля

**Источник:** `vl-ktk/ai-agent-engine/main` `4de869831bc3c886c040a937d56ca29863d95263`
до этой source-правки; source rollback — этот SHA. Source-only PR #103
`adae6d17590592cf9f139f7a34305bd47a758942` прошёл Linux CI
3.11/3.12/3.13 и wheel (Windows — прежние POSIX-ошибки). Его безопасная
one-shot Netcup диагностика [run 44803116314](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44803116314)
**успешно выполнилась**, но вернула для исходной 7.11 OFFLINE-проверки
`ModuleNotFoundError`, `function=unknown`, `source=unknown`, `line=0`.
Это ещё **не** доказательство названия отсутствующего модуля; такое имя
предыдущая диагностика намеренно не выводила. `model_calls=false`,
`oauth_refresh=false`, рабочая SQLite и службы без изменений.

**Текущая source-правка:** та же offline-only диагностика дополнительно
ограниченно выводит `missing_module` (проверенное синтаксическое имя
модуля), boolean доступности приватного исходника и boolean доступности
пакетного import; пути/секреты/текст моделей не выводятся. Тесты
`tests/test_stage7_11_offline_env_diagnose.py`. После CI исполнить ровно
одну owner-request диагностику, определить конкретную проблему окружения
и править её отдельным reviewed PR. `7.11 [ ] PARTIAL`; к 7.12 не
переходить. Live core `0.3.11a0`, неизменный release/rollback id
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, task SQLite v14.

---

# HANDOFF — 20.11.2026, этап 7.11 / первый Netcup E2E: OFFLINE BLOCKED

**Источник перед диагностикой:** `vl-ktk/ai-agent-engine/main`
`ffe4676e4c26058952720ce124973e8bd2c97438` (source rollback до
этой source-правки), без нового production release. Одноразовая
owner-request по исходнику `2ee9f65e7b6774a2a0ca60ea46c329d4465a08fc`
прошла через protected Netcup Actions
[run 44801162100](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44801162100)
и завершилась **FAIL** с точным санитарным исключением
`RuntimeError: stage 7.11 disposable offline acceptance blocked`.

**Достоверно установлено:** скрипт прошёл проверку текущей release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, активных системных
служб, v17-compatible backup hook и рабочей SQLite v14, а также
`_authorize_existing_sessions` (штатный GPT OAuth refresh/проверка
разрешённой GPT-модели и личный Claude CLI). После этого попытался
выполнить только **OFFLINE** disposable тест под `ae-runtime` и был
остановлен. **Реальных запросов GPT/Claude в этом run не было.**
Рабочий core/SQLite не выкладывались и не мигрировались; лог содержит
только общий fail, так что причина offline ошибки пока **не установлена**.

**Текущая source-правка:** новый безопасный, только offline
`ops/admin-scripts/stage7_11_offline_env_diagnose.py` повторно запускает
тот же reviewed source в личном временном каталоге, но выводит **только**
тип Python-исключения, имя функции и номер строки. Не вызывает моделей,
не проверяет/не обновляет OAuth, не читает содержимое секретов и не
мутирует live SQLite/службы. Тесты для формата и защиты от раскрытия
`tests/test_stage7_11_offline_env_diagnose.py`.

**Следующий шаг:** опубликовать reviewed script через PR и CI, выполнить
one-shot root owner read-only диагностику; исправлять только проверенную
причину в новом source PR, повторять live test **не** автоматически.
7.11 `[ ] PARTIAL`, 7.12 не начинать. Прежний live core для отката тот
же `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

---

# HANDOFF — 20.11.2026, этап 7.11 / подготовлен приватный Netcup provider E2E

**Источник при принятии:** GitHub `vl-ktk/ai-agent-engine/main`
`2763e7370d1f39bf859e680c10b6e2f8bfde8a48`. Отдельная авторизованная
read-only status request создана в `main` SHA
`0c8141c28b5290cf336272bcb38945b930de04e6`, точка source rollback
для настоящего изменения — этот SHA. Владелец подтвердил личный закрытый
Netcup/Claude Pro режим без чужих пользователей или коммерческого доступа;
предыдущий policy HOLD на один личный E2E снят.

**Проверка текущих авторизаций:** владелец 19.11 уже имел реальный Netcup
GPT+Claude E2E PASS [run 44511087941](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44511087941)
в **временном** хранилище с рабочими входами. Новая независимая owner
[status run 44799388152](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44799388152)
20.11 PASS: на `ae-runtime` `claude logged_in=true`, GPT identity и
ChatGPT plan grant сохранены, но короткоживущий **GPT access token expired**.
Это не доказательство потери refresh grant: исходный SIWC код умеет обычный
refresh. Никаких моделей status run не вызывал; production release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` здоров и неизменен.

**Подготовлено к одной ограниченной live-проверке 7.11:**
`ai_agent_engine/task_stage7_11_acceptance.py` с фиксированными локальными
owner approval/team/catalog/plan, четырьмя специалистами, единой private
task SQLite v17, CPU wait, GPT+Claude вызовами, провайдерской квотой и
restart; в default OFFLINE режиме только mock subprocesses, для live
обязательны `--live --owner-approved`. Один live GPT и один Claude запрос,
без повтора. `ops/admin-scripts/stage7_11_capacity_live_acceptance.py` —
root owner job с exact release/backup hook/DB preflight, проверкой
существующих личных сеансов, одним нормальным GPT OAuth refresh при
истечении access token, затем disposable source copy и офлайн/live test
**только под `ae-runtime`**. Ни платного API fallback, ни новых login,
service/core deploy, рабочего SQLite v17 migration, вывода секретов или
модельного текста. Новый source-only wheel version `0.3.26a0`.

**Проверки до source PR:** 12 новых тестов и изолированный offline CLI PASS;
полный Linux Python 3.12 регресс **1067 OK (3 skipped)**; `compileall`,
`git diff --check` PASS. GitHub CI, точный source PR/merge, выполнение
owner live job, результат refresh и E2E должны указываться **только после
фактического запуска**; не объявлять live PASS заранее.

**Остаётся:** выполнить отдельный owner request только после source merge,
зафиксировать реальный лог, затем решить, можно ли включить это в
постоянный доверенный Netcup-dispatch. Пока actual core `0.3.11a0`
остаётся heartbeat-only, а не главным многомодельным оркестратором;
7.11 `[ ] PARTIAL`, 7.12 не начинать. Если refresh отклонён — стоп до
личного входа владельца, не копировать/не просить токены в чат.

---

# HANDOFF — 20.11.2026, этап 7.11 / совместимый live backup + source provider bridge

**Источник при принятии:** `vl-ktk/ai-agent-engine/main`
`9ad92f983d9656da6b1801c170523f558d32cb66` (source rollback до
текущей source-правки). Единственный активный пункт **7.11 `[ ] PARTIAL`**;
7.12 не начинать. Новые живые модели/платные API/секреты не подключали.

**Netcup факт:** reviewed historical v14 installed hook был подтверждён
root audit [run 44795224860](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44795224860):
task SQLite v14, один существующий snapshot verify `PASS`, scratch restore
`PASS`, services unchanged. Затем reviewed atomic upgrade script
`ops/admin-scripts/upgrade_diagnostic_backup_v17_7_11.py` source commit
`c39e12a40bb42f4a0a28e8d24c6c1e20653e90f4` выполнен root owner
[run 44796580391](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44796580391)
**SUCCESS**: `V17_COMPATIBLE_BACKUP_HOOK_INSTALLED`, существующая копия
verify `PASS`, изолированное восстановление `PASS`; оригинальный хук сохранён
в приватном root evidence для отката. Backup hook совместим со схемами
v14–v17. Не делались backup creation, live DB mutation, services restart,
controller update. Live **core `0.3.11a0`**, release/id отката
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, SQLite **v14**.
Изменение backup hook не эквивалентно core release; перед возможным
откатом hook нужно использовать root evidence и проверять live состояние.

**Новая source-правка 7.11:** `GPTTaskExecutor` / `ClaudeTaskExecutor` теперь
получают один опционально предоставляемый доверенный `SharedCapacity` и
обязательно требуют его для каждого 7.3-pinned task. Проверяют соответствие
provider, резервируют общий CPU/provider слот до delivery/subprocess,
откладывают отказанный вызов без запуска процесса и расхода delivery,
выдают обезличенный `capacity_reason`; завершение освобождает слот, а
неопределённый процесс его удерживает. Старый unpinned личный 6.2/6.3
пилот не объявляется 7.11-диспетчером; при наличии capacity unpinned
запрос отклоняется. Файлы: `task_gpt.py`, `task_claude.py`, новые
`tests/test_provider_capacity_dispatch_7_11.py`, документ 7.11, версия
wheel **`0.3.25a0`** (исходник; **не Netcup release**).

**Проверки локально:** пять новых end-to-end fixture тестов GPT/Claude,
полный Linux Python 3.12 регресс **1055 OK (3 skipped)**, `compileall`,
public-source/workflow scans, `git diff --check` и wheel
`0.3.25a0` build PASS. GitHub PR/CI/merge и финальный SHA указывать
только после проверки.

**Открытый блокер:** нет действующего главного orchestrator/owner-approved
provider dispatch на Netcup и доверенных live GPT/Claude sessions для
нового режима. Нет утверждённой числовой политики для Netcup 4 vCPU
с верификацией провайдерских лимитов. Нельзя без этих предпосылок
доказывать live CPU quota/очередь или обновлять task SQLite v14→v17;
схема мигрирует необратимо без restore, даже при работающем backup hook.
Остановиться на 7.11, не объявлять `[x]`, не переходить к 7.12 без решения
владельца. Для завершения: безопасный live dispatch/owner-подтверждение
provider modes и численных ограничений, preflight выпуска + отдельная
изолированная E2E-проверка и rollback, затем фактическая приёмка владельцем.

---

# HANDOFF — 20.11.2026, этап 7.11 / backup hook hash drift CONFIRMED

**ИТОГ metadata-only followup:** владелец разрешил точно установить
причину предыдущего HOLD. Слит [PR #97](https://github.com/vl-ktk/ai-agent-engine/pull/97),
code SHA `bb7a4e73a253e0a7d109c6143d29a70f79c5610c`;
отдельный owner request commit
`55855178dc7430a9f748a7775abd645d28c9bccf`.
[Netcup Actions run #44792580500](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44792580500)
**SUCCESS** после полной preflight проверки. На существующем live release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` (`0.3.11a0`),
`ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` активны.

**Точная диагностика:** `/usr/local/libexec/ae-diagnostic-backup.py`
существует, regular, владелец root, режим `0755`, `nlink=1`,
размер в безопасных пределах. **Только SHA-256 не совпадает** с
закреплённой ревизией исходника `6ef4e3d...`. Проверка вычислила hash
локально на Netcup, но не печатала содержимое или фактический digest.
**Причина несовпадения ревизии пока неизвестна; это не доказательство
компрометации или повреждения.** Файл не исполнялся; рабочую SQLite и
бэкапы не открывали, службы/права/секреты не меняли, новый релиз не
выкладывали. Netcup rollback не нужен; source SHA до инструмента:
`ce3511117cf558b73641d91a692696f4d0a01c18`.

**Проверки:** 8 offline metadata tests PASS; полный Linux Python 3.12
регресс **1019 OK (3 skipped)**. GitHub Linux 3.11/3.12/3.13 и wheel
PASS; Windows прежние `4 failures / 44 errors` (`fcntl`, новых ошибок
нет); compileall, public-source/workflow scans, tree SHA PASS.

**Следующее по поручению владельца:** сопоставить установленный hash
с перечнем доверенных ранее рассмотренных backup-hook ревизий без запуска
неопознанного файла; если не найден, отдельно согласовать безопасную
аттестацию содержимого. Лишь после установленной идентичности и
совместимости v17 проверять SQLite schema, snapshots и restore-smoke.
**7.11 остаётся `[ ] PARTIAL / HOLD`, 7.12 не начинать.**

---

# HANDOFF — 20.11.2026, этап 7.11 / Netcup backup v17 READ-ONLY AUDIT

**ФАКТИЧЕСКИЙ ИТОГ / HOLD:** проверочный инструмент принят в GitHub
[PR #95](https://github.com/vl-ktk/ai-agent-engine/pull/95),
source `main` SHA `0b548ed9f77fe66b28211c20f52bbc4697ff97f3`
(предыдущий `7cf5e59aa27a4743be7fa4966420a24213bf38b4`).
Отдельный owner request commit:
`1ffc2cd2d8979c8d63e7627f3e62d74e2cde236b`.
[Netcup Actions run #44790226696](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44790226696)
прошёл полный preflight, подключился к pinned Netcup, но завершился
**FAIL** в защитной проверке установленного файла
`/usr/local/libexec/ae-diagnostic-backup.py`: **метаданные/тип/права
либо SHA-256 не соответствуют** точному ожидаемому состоянию. Нельзя
утверждать именно hash drift: код проверяет всё одним условием.
Схема live task SQLite, факт успешности последнего бэкапа и restore-smoke
**не установлены**, потому что аудит остановился до них. Без отдельного
разрешения владельца не проводить обход этой защиты или v17-миграцию.
Живой Netcup core не обновляли, task DB не изменяли, новый backup не
создавали; административный канал создал только свою приватную служебную
директорию. Подтверждённый старый live release для отката остаётся
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` (`0.3.11a0`),
отката не требовалось.

**Проверки:** 5 новых offline audit tests PASS, полный Linux Python 3.12
регресс **1011 OK (3 skipped)**; hosted GitHub Python 3.11/3.12/3.13
и wheel PASS. Windows — прежние `4 failures / 44 errors` из-за `fcntl`,
новых ошибок нет. `compileall`, source/workflow scanners, wheel
`0.3.24a0`, локальные и GitHub tree/blob SHA PASS.

**Для следующего исполнителя:** после решения владельца сначала
*метаданные-only* аудит отдельно определит, какой из инвариантов
(наличие/owner/mode/nlink/hash) нарушен, без чтения или исполнения
непроверенного файла, копирования приватных данных и обхода проверки.
Затем отдельный review восстановит корректный hook, после чего заново
проверить схему, снапшоты и restore-smoke до любой миграции.
**7.11 остаётся `[ ] PARTIAL / HOLD`**, к 7.12 не переходить.

**Поручение:** после принятого source-only 7.11 владелец разрешил
продолжить проверку Netcup. Подтверждённый GitHub `main` до аудита:
`7cf5e59aa27a4743be7fa4966420a24213bf38b4`; действующий
Netcup release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`,
пакет `0.3.11a0`. В этом подшаге релиз не меняется.

**Подшаг:** добавить только фиксированный read-only инструмент
`ops/admin-scripts/audit_backup_v17_readonly_7_11.py` и его 5 offline
тестов. Аудит должен проверить установленный SHA-pinned backup hook,
schema/integrity task SQLite и последнюю диагностическую копию с пробным
восстановлением в одноразовый каталог. Он не создаёт снимки, не мигрирует
БД, не обновляет Netcup core, не меняет секреты, права или API-платежи.
Запуск через owner-gated GitHub Actions — отдельный запрос после коммита
инструмента; результат нужно проверить по реальным логам Actions.

**Кодовый блокер:** подписанный `diagnostic_backup.py` и installer
поддерживают SQLite task v14/v15, **не v17**. Поэтому публикация
`0.3.24a0` или миграция рабочих данных сейчас запрещена: сначала
совместимый backup+restore с review и только потом live приёмка.
Этап 7.11 остаётся `[ ] PARTIAL / SOURCE ONLY`.

---

# HANDOFF — 20.11.2026, этап 7.11 / общие слоты и квоты (SOURCE ONLY)

**Источник и откат исходников:** `vl-ktk/ai-agent-engine/main`
`9c96d9e2785201d0a6f66b32daeed447244b8bef` до изменений. Разработка
в `codex/stage-7-11-shared-capacity`; итоговый GitHub SHA/CI/PR нужно
сверить после публикации. Это не номер работающего Netcup-релиза.

**Статус `[ ] PARTIAL / SOURCE ONLY`:** реализован один доверенный
`SharedCapacity` над существующим `TaskInbox`: общий пул контроллерных
слотов между проектами/провайдерами, явные `gpt`/`claude` лимиты
параллельности и вызовов за окно, безопасное `ASSIGNED` ожидание без
провайдерного запроса, сортированный просмотр очереди, привязка к
утверждённой 7.3 роли/назначенному worker и owner scope, fail-closed при
аварии, clock rollback, emergency hold или замене 7.4. Приватная task SQLite
v17 хранит атомарные бронирования и неизменяемый расход квоты; слот нельзя
освободить до терминального состояния и подтверждённого завершения
процесса. `run` — opt-in доверенная оболочка вокруг callback; сама по себе
не перехватывает старые GPT/Claude executors. Файлы:
`ai_agent_engine/main_shared_capacity.py`,
`infra/orchestrator/SHARED_CAPACITY_7_11.md`,
`tests/test_main_shared_capacity_7_11.py`; wheel `0.3.24a0`.

**Проверки:** 11 новых профильных offline unit PASS; полный Linux Python
3.12 регресс после всех правок **1006 OK (3 skipped)**.
Wheel `0.3.24a0`, `compileall`, source/workflow scanners, `git diff --check`
PASS. Никаких live GPT/Claude вызовов, paid API, изменений Netcup/Windows,
ключей, разрешений, рабочего SQLite или чужих проектов.

**Блокер к `[x]` и следующий шаг:** нужно обязательное подключение gate
ко *всем* реальным provider dispatch, утверждённые числовые лимиты под
4 vCPU Netcup, review подписанного backup hook для v16/v17, согласованная
точка возврата и ограниченная live приёмка. Из известного: живое ядро
Netcup `0.3.11a0`/`0e04af007375d82daf8f7d3b36c71abb0c784e0b`,
новая схема на нём не развёрнута. **7.11 открыт; 7.12 не начинать** до
полного завершения 7.11 либо нового согласованного DEFERRED.

---

# HANDOFF — 20.11.2026, этап 7.10 / равноправный обмен задачами

**Источник перед правкой:** `vl-ktk/ai-agent-engine/main` SHA
`d75eb25ff76e77f366a3a7fce2f6e8cf1d6c3e93` — точный GitHub SHA
для отката исходников, не live-сервиса. Владелец разрешил продолжить по
плану после частично реализованного 7.9, при условии честной пометки
незакрытого и без дополнительных подсистем.

**7.9 `[ ] DEFERRED / PARTIAL`:** source-only назначение руководителей
существует, но доверенный живой owner-input/главный оркестратор не работают,
поэтому реальных назначений нет. Отсрочка опасна ошибочной уверенностью,
что такие назначения действуют, и несовместимостью task SQLite v16 с
закреплённым живым backup hook. Вернуться только после trusted owner intake,
review подписанного backup hook для v16 и ограниченного live E2E. 7.8
по-прежнему DEFERRED; 7.7/7.7A остаются частичными.

**7.10 `[x] SOURCE CONTRACT / OFFLINE`:** новый
`ai_agent_engine/main_peer_exchange.py` поверх прежних 7.2/7.3/5.x:
идемпотентный дочерний peer-task из approved team/step без смены parent claim;
отдельные workspace/role/provider/grants проверяются существующим 7.3
`assign_specialist`; после выполненного child task и source receipt независимая
QA возвращает версию/патч первоначальному исполнителю, без слияния и
публикации. Кризисный 7.8 изолирован от peer-цепочек. Фиксированы правила и
тесты в `infra/orchestrator/PEER_TASK_EXCHANGE_7_10.md` и
`tests/test_main_peer_exchange_7_10.py`; wheel version `0.3.23a0`.
Новых таблиц, служб, HTTP/MCP, моделей, permissions, расходов или платформ
не вводили. **Не live** — оркестратор, межмодельная доставка/исполнение,
общий QA и общение этапа 8 пока не готовы; `[x]` относится только к
конкретному правилу 7.10 и проверяемому offline контракту.

**Передача дальше:** следующий прямой пункт — **7.11**, общие CPU-слоты,
очереди и квоты провайдеров; не начинать без следующего поручения владельца.
Перед будущим реальным Netcup релизом обязательно отдельно проверить
установленные source/version/backup/grant gates, не переносить task SQLite
v16 вслепую. Последний подтверждённый core live `0.3.11a0` /
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` (по предыдущему HANDOFF),
этой задачей его **не меняли**; Windows/другие проекты не трогали.

**Проверки до публикации:** 5 новых offline unittest PASS; полный Linux
Python 3.12 регресс **977 OK (3 skipped)**; wheel `0.3.23a0` собран,
`compileall`, public-source/workflow scanners и `git diff --check` PASS.
GitHub CI, итоговый commit SHA и PR проверять после фактической
публикации; локальный тест не является live-вызовом моделей.

---

# HANDOFF — 20.11.2026, перестановка минимальной панели и финального города / DOCS ONLY

**Решение владельца:** сохранить простую рабочую панель на этапе 9,
после её защищённой сквозной проверки перейти на разработку AI Agent Engine
уже через собственный оркестратор; сложный интерактивный город выполнить
**самым последним**. Источник GitHub `vl-ktk/ai-agent-engine/main`,
предыдущий SHA для точечного source rollback:
`64e78f4d37cff3d40271223599aa9228f503fb76`.

**Изменение только плана:** 9.7 — минимальная панель для owner-approved
проектов/задач, 9.8 — реальные исполнители/ошибки/QA/owner decisions,
9.9–9.10 — доступ с устройств, новые 9.11/9.12 — безопасность и live E2E
с точным Git SHA/CI/rollback. Исторические 9.15→9.11, 9.16→9.12;
город 9.11→11.15, 9.12→11.16, 9.13→11.17, 9.14→11.18. В плане
сохранены **11 этапов и 169 прямых подпунктов**, не введён третий уровень.
**Порог перехода:** только после 9.12 PASS и решения владельца использовать
систему для работ этапов 10–11, с первой утверждённой командой из 5–7
логических агентов; без автоматического назначения ролей, расширения
доступа, расходов и вмешательства в другие проекты. При нарушении
CI/source/approval/backup или rollback — HOLD, вернуться к ручному процессу.
Сложный город после прежней финальной приёмки/подключения остальных
проектов; не блокирует раннюю работу через простую панель.

**Текущая работа не перескочила к этапу 9:** 7.7, 7.7A, 7.8, 7.9
по-прежнему частично открыты; 7.8 остаётся DEFERRED. Этапы 9–11 не
начинались, ни одна новая задача не принята/закрыта. Изменения только
`IMPLEMENTATION_ROADMAP.md` и этот `HANDOFF.md`. Ни код, ни GitHub Actions,
Netcup, Vault, Windows, секреты/права/работающие данные не менялись.

**Проверки до публикации:** 11 глобальных этапов, **169** прямых номеров,
**169 уникальных**, этап 9 содержит 9.1–9.12, этап 11 — 11.1–11.18;
старые 4 городских подпункта перенесены полностью. Public-source scanner,
workflow-boundary scanner, `git diff --check` **PASS**. Python/runtime
тесты не запускались: код не меняли. GitHub main/commit сверить после merge.

---

# HANDOFF — 20.11.2026, этап 7.9 / owner-appointed global direction leads

**Поручение:** владелец после обсуждения 7.8 разрешил начать отдельный 7.9.
Проверенный источник `vl-ktk/ai-agent-engine/main`, до изменений
`2828f142f4040fbb888ffa5ec51dddf3ebfa8cbd`. Выполнен **только код**:
`main_global_leads.py` и task SQLite v16 с точными owner decisions,
назначением/заменой/снятием руководителя направления, CAS и проверяемой
историей. Профили берутся из ранее утверждённого каталога 7.3; нет новых
grants, project memberships, прав, модели, API/сервиса или назначенных лиц.
Проверенный `diagnostic_backup.py` оставлен без изменений: pinned installer
проверяет его точный SHA-256 и допускает только v14/v15. Для v16 он
**не совместим** и не должен запускаться на живом task storage.

**Границы и возврат:** 7.9 `[ ] PARTIAL / SOURCE ONLY`: живой главный
оркестратор на Netcup не запущен и нет доверенного owner-input для управления
ролями/живого потребителя; перед любой будущей серверной миграцией v16
проверить и обновить подписанный установленный backup hook (в отличие от
исходного), получить реальную QA. 7.8 `[ ] DEFERRED / PARTIAL` по решению
владельца, поскольку нет live runner/producer/owner notification/квот;
никаких обещаний действующей эскалации. Возврат к 7.8 после готовности
названных зависимостей с узкой live QA, без запуска новых циклов.
Действующий Netcup core не трогать, последний подтверждённый `0.3.11a0` /
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`; Windows/другие проекты,
секреты, права, расходы не изменялись. При source rollback восстановить
GitHub main SHA до этого изменения; **rollback live не нужен**.

**Проверки:** 7 новых offline тестов 7.9 PASS; весь Linux/Python 3.12
регресс **972 unittest OK (3 skipped)**; wheel `0.3.22a0` собран,
`compileall`, public-source/workflow scanners, `git diff --check` PASS.
GitHub PR/CI и опубликованный SHA проверяются после фактической публикации.

---

# HANDOFF — 20.11.2026, этап 7.8 / one-shot crisis escalation

**Поручение владельца:** перейти к 7.8 при отдельно отмеченных незавершённых
7.7 и 7.7A; новых систем/сервисов не придумывать. Источник истины GitHub
`vl-ktk/ai-agent-engine/main`, исходный SHA перед задачей
`83330c30b7deeb9696faf0e2220166bd10e53a2f` (source rollback).

**Сделано offline:** `ai_agent_engine/main_escalation.py` привязывает один
кризисный `subtask` к одному подтверждённому диагностическому инциденту,
проверяет исходного владельца/проект, PIN утверждённых планов, членов команды,
отдельную workspace, роль/провайдера и новые *существующие* grants с TTL.
Task SQLite v14→v15 добавляет одну durable-строку и обезличенный аудит;
`TaskDeliveryManager` ограничивает кризисную задачу одной попыткой,
`TaskPermissionGate` отсекает защищённые действия после `HOLD`.
Результат: `ready_for_parent` только при успешной задаче, версии исходника и
положительной доверенной QA, иначе `HOLD` + локальный безопасный отчёт для
будущего владельческого уведомителя. Исходная задача остаётся за прежним агентом.

**Статус `[ ] PARTIAL / SOURCE ONLY`:** настоящий GPT-оркестратор и producer
для живых инцидентов 7.7 не работают на Netcup; поэтому нет реального вызова
кризисного AI, доставки отчёта владельцу или доказанного live E2E.
Cost/token quota 7.11 тоже не включён (новых расходов не было).
Существующий установленный backup hook был закреплён на task DB v14;
исходники backup/restore теперь понимают **оба точных формата v14/v15**.
При будущем выпуске v15 на сервер сначала отдельно проверять совместимость
действующего установленного backup hook; не мигрировать live БД вслепую.
Только после готовности этих зависимостей проводить отдельную ограниченную
live проверку и приёмку 7.8. Не заявлять `[x]`. Windows, Vault, Netcup,
другие проекты, секреты, действующие разрешения и старый controller
`0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b` не трогали.

**Проверки:** локальный Linux Python 3.12: 965 unittest OK (3 skipped),
12 новых сценариев кризисной эскалации и 13 backup тестов PASS;
wheel `ai_agent_engine-0.3.21a0` собран, source/workflow scans,
`compileall`, `git diff --check` PASS. GitHub CI/публикацию сверять по
фактическому PR; локальный тест не является live-вызовом GPT/Claude/Codex.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / internal orchestrator adapter

**Последнее поручение:** продолжить после успешного запуска Vault и
**не придумывать новые подсистемы**. Владелец отдельно уточнил: MCP и
подключение именно этого ChatGPT-чата **не нужны**. Делать только внутреннюю
связь главного оркестратора с Netcup Vault.

**Проверенный live результат предыдущего шага:** [owner GitOps job
44762952328](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44762952328)
SUCCESS: отдельные `ae-vault.socket`, `ae-vault.service` и
`ae-vault-backup.timer` ACTIVE, первый encrypted Netcup backup проверен
изолированным restore; старый контроллер SHA
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` не менялся. Установленный
Vault source SHA `38d0e960d63f725ee5d5de5fbf71c8e03052ce52`.
Весь Vault и локальные копии на Netcup, **без off-host DR** по решению
владельца. Последний GitHub `main` перед текущей задачей
`3c7f54526da59f2ae081451e9dfc1fbfea2d824d`.

**Исходный код текущего дополнения:** `ai_agent_engine/vault_client.py`
подключается к `/run/ae-vault.sock`, проверяет системные UID сокета и
обслуживающей службы, Save/Get/Update/List возвращают только ограниченные
данные и не логируют секреты. `MainOrchestratorVault` в
`ai_agent_engine/main_orchestrator.py` передаёт уже аутентифицированное
владельцем значение в `VaultUnixClient`, без второго подтверждения;
исполнитель получает доступ только по существующему server-side grant.
Нет новых HTTP/MCP endpoints, пользователей, ACL/секретов, серверных unit,
платных сервисов и изменений Windows/других проектов.

**Главная граница:** это интеграция **в исходниках**, а действующий Netcup
controller `0.3.11a0` — heartbeat, не живой главный оркестратор. Поэтому
ни реального owner-message intake, ни автоматической работы с паролем
через управляющего агента пока нет; не объявлять 7.7A `[x]` без этого.
Не подменять старый подписанный release новым по админ-скрипту Vault.
Откат источника — предыдущий main SHA выше, откат live Vault при инциденте:
отдельно остановить `ae-vault.service`, `.socket`, `.timer` без удаления
ключей/данных; core rollback SHA указан выше.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / pinpointed installer umask bug

**Verified read-only remote result:** [owner-admin audit
44762212832](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44762212832)
SUCCESS after failed install. The existing controller SHA is unchanged.
`ae-vault` user exists, encrypted `master.cred`/`backup.cred` exist privately,
private state/backup directories exist, `ae-vault.socket` **active**,
`ae-vault.service` **restart-loop / ExecMainStatus=2**, timer inactive.
Installed Python code release directory has mode **0700** (root-only).
The source installer ran under `umask(0o077)` and created source directories
with `mkdir(mode=0755)` *without a later chmod*; root's effective 0700
blocks the `ae-vault` process before Python can launch. This is a focused,
reproducible code error, not a missing secret or owner authorization.

**Fix:** future installs now explicitly chmod ONLY new source directories
0755. For this partially installed release, the reviewed
`ops/admin-scripts/vault_netcup_repair_code_dirs_7_7a.py` checks the old
controller SHA, root ownership/modes and installed module hashes, chmods
only four fixed paths under `/opt/ai-agent-engine-vault`, then tests socket,
project initialization, live encrypted backup/restore and daily timer.
It does not modify `/etc` keys, `/var/lib` SQLite, `/var/backups` content,
Windows or core service. **Do not rerun full installer**: collision guard
correctly rejects the already-created paths. Vault still `[ ] PARTIAL`
until verified live success and owner-chat ingress integration.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / failed install, read-only diagnosis

**Результат проверен:** Netcup-only source [PR
#86](https://github.com/vl-ktk/ai-agent-engine/pull/86), merged main
`38d0e960d63f725ee5d5de5fbf71c8e03052ce52`; все 939 offline тестов
PASS (2 skipped). Владелец разрешил отдельную Vault установку; единственный
owner-admin install request commit `61c1e21c3d516908a28b017cf578ee18dfba2cd5`
вызвал [run 44760958926](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44760958926).
Доверенные GH source/checks PASS; **серверный шаг FAILED** с безопасным
`VAULT_INSTALL=HOLD_OR_FAILED_CHECK_SERVICE_STATE`. Причина и оставшиеся
Vault файлы/службы пока неизвестны; **не повторять установку вслепую**.
Следующее действие — только metadata диагностика
`ops/admin-scripts/vault_install_diagnose_7_7a.py` через тот же
owner-admin канал. Не читать ключи/секреты и не печатать журналы целиком.
Старый контроллер установленно не заменялся этим script, но его актуальное
состояние требуется перепроверить. Vault 7.7A остаётся `[ ] PARTIAL`.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / Netcup-only service rollout

**Последнее поручение:** «Всё на сервере, делай дальше». Владелец отказался
от Cloudflare/R2 и иных off-host резервных копий: Vault, его key-provider и
шифрованные копии размещаются **на том же Netcup**. Это осознанно НЕ
обеспечивает спасение при полной гибели VPS. Обновить старые формулировки
off-host DR в плане; не подключать чужие Cloudflare buckets.

**Реальные host факты:** доверенный [Netcup audit
44758461197](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44758461197)
PASS: systemd 257, `systemd-creds` доступен, пользователь `ae-runtime` есть,
около 150 ГиБ свободно, отдельных Vault service/key/root нет. Контроллер
`0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b`
по тому аудиту неизменен. Перед установкой wrapper снова проверяет live SHA.

**Исходник очередного изменения:** изолированный host adapter
`ai_agent_engine/vault_runtime.py` (UNIX-сокет + kernel `SO_PEERCRED`, root
owner, ограниченный UID `ae-runtime`), root-reviewed installer
`ops/admin-scripts/vault_netcup_install_7_7a.py` (новый `ae-vault`, systemd
encrypted host-bound credentials, отдельные service/socket/backup timer,
приватная SQLite, локальный AES backup с проверкой restore), synthetic tests,
обновлённые roadmap и этот HANDOFF. Старые пакеты, users/units и Windows
не меняются этим **исходным коммитом**.

**Граница готовности:** до успешного owner-admin request, live проверки
сервисов, локального backup/restore и реальной доверенной chat ingress
**7.7A остаётся `[ ] PARTIAL`**. На этом этапе нет автоматического сохранения
паролей из самого ChatGPT: kernel actor identity нельзя принимать из JSON.
Не утверждать, что все GPT/Claude/Codex получают раздельные права по
одному системному UID; требуется отдельная аутентификация исполнителей.
При смене installed controller SHA — HOLD. Rollback старого контроллера:
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`; новую Vault можно
отдельно остановить `systemctl stop ae-vault.service ae-vault.socket
ae-vault-backup.timer` с сохранением данных/ключей и без удаления.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / owner-approved live preflight

**Новое разрешение владельца:** полностью закончить 7.7A, включая
создание выделенной Netcup-службы и новых Vault-ключей/разрешений, но
без подмены существующего контроллера или чужих проектов и без платных
ресурсов. Источник перед работой GitHub `main`
`05c58048c7d04ac23b80ddd74ffa6a6d7f4bc20c` (rollback source baseline).
Существующий подписанный механизм контроллера не обходить.

**Свежий read-only Netcup факт:** [owner GitOps status run
44757694597](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44757694597)
PASS, три существующих сервиса active, `/opt/ai-agent-engine/current` всё ещё
`releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (`0.3.11a0`).
Это **не** проверка Vault, ничего на сервере данным запросом не меняли.

**Текущий следующий шаг:** отдельный source-only фиксированный metadata audit
`ops/admin-scripts/vault_host_preflight_7_7a.py` (проверка systemd-creds,
root-owned private путей, свободного диска и текущего controller SHA) и
`tests/test_vault_host_preflight_7_7a.py`. Сначала опубликовать и проверить
исходник, потом отдельно передать точный SHA-bound owner-admin request;
доверенный admin wrapper пишет только своё audit evidence в `/root/ae-admin-jobs`,
сам скрипт не создаёт Vault, не читает секреты и не пишет host конфигурацию.

**7.7A `[ ] PARTIAL`:** ChatGPT ingress, unattended key provider, отдельный
серверный service, off-host backup/recovery и реальный QA пока не готовы.
До host mutation разработать установщик и отзыв/откат, проверить точную
свежую версию, ревизию нового компонента и защищённость ключей. Ни Windows,
ни другие проекты/рабочие службы сейчас не менять.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / source-only реализация 0.3.21a0

**Поручение:** после согласования owner-chat сценария начать реализацию всего
7.7A непрерывно, не навязывать отдельную форму/повторное подтверждение,
не менять секреты, права других проектов, Netcup/Windows до безопасной
приёмки. Источник: GitHub `vl-ktk/ai-agent-engine`, исходный `main`
`0b7bca075ef28fdd3577be31419ab06ccb5b985d` для точечного отката.

**Готовый результат в исходниках:** новый `ai_agent_engine/secure_vault.py`,
`tests/test_secure_vault.py`, версия пакета `0.3.21a0` с зависимостью PyCA
`cryptography`, [описание](./infra/security/VAULT_IMPLEMENTATION_7_7A.md)
и актуализация 7.7A в `IMPLEMENTATION_ROADMAP.md`. AES-256-GCM в private
SQLite, произвольные категории, per-project области, scoped grants,
общие secret IDs, автоматическое сохранение новых ключей исполнителями
при действующем grant, Get/Update/Revoke/List, архив/перемещение,
защищённые зашифрованные in-memory backup и тестовый offline restore.
`VaultOrchestratorBridge` принимает байты от **уже аутентифицированного**
owner adapter, без отдельного подтверждения; он не подключён к ChatGPT.

**Открыто `[ ] PARTIAL / SOURCE ONLY`:** нет реальной ChatGPT/MCP инжекции,
host key provider с unattended unseal и аварийным owner key, внешней
зашифрованной копии с проверенным off-host restore, production ACL/определения
подлинной роли, master-key rotation, real QA, подписанного Netcup release.
Ни одна фаза 7.7A и общая приёмка ещё не `[x]`. Никаких настоящих паролей,
ключей, secret migration, новых прав, рабочих данных, Netcup/Windows,
других проектов и расходов не касались. Предыдущий известный Netcup core:
`0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`
(не свежий замер, перед любым live release проверить заново).

**Offline проверки:** отдельные security/backup/ACL тесты и общий `unittest`,
workflow scanner, public-source scan, wheel build, diff check — точные
результаты публикуются в итоговом отчёте; это не live E2E. При приёмке
сначала подключить реальный owner-authenticated ingress, утвердить отдельно
режим ключей/новые права, off-host backup и проверить подписанный rollout.

---

# HANDOFF — 20.11.2026, Secure Vault 7.7A / устранение лишних ограничений, DOCS ONLY

**Текущее поручение владельца:** убрать четыре мешающих требования Secure Vault:
обязательную отдельную форму передачи пароля, повторные подтверждения
повседневного использования, обязательный credential broker/запрет на
сознательную передачу секрета оркестратору в чате и ручной ввод ключа Vault
при каждом штатном рестарте. Основной сценарий для будущей реализации:
владелец пишет пароль главному оркестратору → тот сохраняет и использует
его автоматически в ранее разрешённой области, не повторяя значение и не
навязывая ротацию только из-за чата. Сохранены шифрование, scoped-права,
аудит без значений, off-host backup, аварийный owner-held recovery key,
ограничения на новые права и необратимое удаление.

**Изменения:** только требования в `infra/security/SECURE_VAULT_PLAN.md`,
краткая запись `7.7A` в `IMPLEMENTATION_ROADMAP.md` и эта передача.
Исходный GitHub `main` перед изменением:
`25f3a346be1324fbea61ebce4e032c7034172ffc` (для точечного отката
именно этой документационной правки после повторной проверки HEAD).
**Не реализовано:** Secure Vault, API, хранение/передача секретов и
автоматическая разблокировка сервиса остаются требованиями будущей работы.
Никаких изменений Netcup, Windows, ключей, секретов, прав, рабочих данных,
других проектов или расходов. Исторический live Netcup controller:
`0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`
(не новый замер). Статус 7.7/7.8 не менялся.

---

# HANDOFF — 20.11.2026, AI Agent Engine / Secure Vault P1 roadmap insertion, DOCS ONLY

**Owner request:** plan, do not implement, the new Secure Vault module.
Added independent **7.7A** between existing 7.7 and 7.8, without changing
their wording, renumbering the historical 169 direct subtasks, or introducing
third-level task numbering. The full requirements, five unchecked
phases and ten acceptance checks are in
`infra/security/SECURE_VAULT_PLAN.md`; the compact parent task is in
`IMPLEMENTATION_ROADMAP.md`. No Vault runtime, secret migration, permissions,
password changes, Netcup/Windows deployment, paid API or other project changed.
Source baseline before these **documentation-only** edits:
`7e2e92aab280bb1b08bd411516c76216c1a20515` (source rollback reference).

**Independent historical status after the older notes below:** Netcup signed
one-shot real FAILED→QA incident [run 44749623203](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44749623203)
PASS; read-only live resource snapshot [run 44751047718](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44751047718)
PASS (0.037% one CPU core in 3 s, cgroup RAM 17,043,456 bytes, one process).
Core `0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`
unchanged. First *naturally scheduled* diagnostic backup on 21.11.2026
~03:00–03:06 UTC remains `DEFERRED`, **7.7 not marked complete**. Owner
explicitly allowed moving to 7.8 meanwhile; source-only 7.8 work had **not**
started when the owner switched to this Vault documentation request.

---

# HANDOFF — 20.11.2026, AI Agent Engine / owner-requested future release updater improvement (DOCS ONLY)

**Current scoped task:** record, without implementing, a permanent signed release
update mechanism in `IMPLEMENTATION_ROADMAP.md`, after acceptance of 7.7 and
before the next diagnostic-code upgrade. The new unchecked unnumbered backlog
item specifies owner approval, immutable signed manifest, arbitrary successive
reviewed versions without root-operator rewrites, exact release pin, safe
rollback and negative signature/TOCTOU tests. The 169 numbered subtasks and
current 7.7 acceptance requirements are unchanged. No host, workflows, keys,
sudo grants, databases or runtime code are changed by this documentation task.

**Fresh previously verified evidence (20.11):** Netcup owner-signed v2 gate
[44746313425](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44746313425)
SUCCESS after reviewed source merge `f4baca74c7e2f487a892f184a3048096d1179e12`;
admin request commit `9e92750d84d68ce757e3197260cfdb6464c7c610`.
Prepared `0.3.20a0` wheel [44745909554](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44745909554)
and staged transfer [44746144569](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44746144569)
SUCCESS. Old signed operator preserved privately, controller rollback reference
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` / `0.3.11a0` unchanged.
**The signed one-shot live QA has NOT been dispatched**; resource measurements
and first scheduled diagnostic backup remain open: 7.7 PARTIAL / 7.8 HOLD.
Previous source-only notes below are historical, not the latest live status.

---

# HANDOFF — 20.11.2026, AI Agent Engine 7.7 / signed v2 gate and one-shot QA candidate, NOT DEPLOYED

## Authorized exact trust-gate update — still source-only

The owner explicitly authorized changing **only** the installed protected
diagnostic signing allowlist to accept source
`3ef07c51ec287a24bd54d8fcea7c40a99e69b569`, retaining old trusted
operator bytes for rollback. This does not authorize other projects,
production controller promotion, new sudo/SSH rights, new secrets or paid API.

Separate new reviewed files (old v1 gate files remain unchanged):

- `infra/deploy/diagnostic_addon_operator_v2.py`: same Ed25519 trust, fixed
  source `3ef07c51`, pinned `0e04af00` controller, new one-operation intent
  `upgrade-managed-diagnostics-7-7-v2`, exact candidate wheel/runtime digest,
  new root installer digest.
- `ops/admin-scripts/authorize_diagnostic_v2_gate.py`: **authenticated**
  owner-admin bootstrap, validates exact root old operator SHA-256, signer and
  baseline, preserves old operator in private evidence, atomically updates only
  the existing sudo-target file, adds new immutable installer file. Does not
  deploy code, restart a service, or change an SQLite database.
- `ops/admin-scripts/upgrade_managed_diagnostics_7_7_v2.py`: root-pinned
  signed installer stages **new isolated** source tree; stops only
  `ae-managed-diagnostics.service`, runs one owner-confirmed expected-negative
  real Git subprocess inside a hardened transient singleton systemd unit,
  confirms one durable FAILED task, one allowed scoped grant, exhausted
  delivery and one QA-labelled diagnostic occurrence, then switches/restarts
  only the isolated diagnostic unit. Keeps the v1 code and old unit in private
  evidence. Unexpected task/process state is HOLD; never restores/deletes
  live SQLite or restarts the old core. Potential task crash requires owner
  recovery; this **is not live-proven** yet.
- `.github/workflows/netcup-owner-diagnostics-upgrade-v2.yml`: manual owner
  dispatch, pre/post `main` SHA checks, host SSH pin, independent Ed25519
  signing key, fixed source and remote pinned sudo path. Old signed v1
  workflow unchanged. Workflow security allowlist extended narrowly.

**Do not dispatch any root bootstrap or signed upgrade until** source passes
the full Linux CI/wheel and a fresh live preflight confirms old core/unit,
runtime code and private task state. Separate commits are required:
source-only reviewed code → immutable owner-admin request for gate bootstrap →
reviewed preparation/transfer of exact `3ef07c51` artifact → fresh manual
signed upgrade. If bootstrap/upgrade cannot be proven safe, HOLD and record
the reason; no generic admin-runner bypass. Existing rollback core
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`; old signed operator SHA-256
`7d2779ccdf55c464ea31e6e52f340dae0cbdaee23d009298e08cf7a760582207`.
No server change has occurred for v2 yet; 7.7 PARTIAL / 7.8 HOLD.

---

# HANDOFF — 20.11.2026, AI Agent Engine 7.7 / owner-confirmed QA candidate 0.3.20a0, NOT DEPLOYED

## Current code candidate — controlled managed QA without a second task owner

Owner explicitly authorized **one** bounded test task and a scoped
`EXECUTE_TOOL` grant for the already registered `vl-ktk/ai-agent-engine` and
asked to complete the safe remaining work together. The isolated worktree is
based on GitHub `main` `220d8b84a25e231de464d2e947142319df26205b`;
the original user's dirty checkout was not changed.

The source-only candidate adds a trusted `OwnerConfirmedDiagnosticQA` Python
argument to `open_singleton()` and `run_managed()` (not a CLI/socket feature):

- Default deployed path remains **inert**, zero grants/tasks/models/network.
- Exact trusted owner receipt and fixed proposal digest are required, with
  separate approval content for success and intentionally negative QA.
- One idempotent fixed task is admitted **only if the owner-scoped inbox is
  empty**; one expiring `EXECUTE_TOOL` grant targets only
  `diagnostic-7-7`; the very same exclusive task owner invokes `run_next()`.
- Normal clean Git `diff --check` produces genuine `SUCCEEDED`, no incident.
  The optional **explicitly expected negative QA**, bound to a distinct
  approval digest, invokes real read-only `git cat-file -e` on one hard-coded
  absent marker. On nonzero exit it records genuine `FAILED` and a clearly
  QA-labelled incident with evidence, without dirtying the project Git source.
  If that marker is actually present, the task is refused before admission;
  changes in source identity fail closed. No artificial socket failure.
- No task is retried automatically. Unknown/crashed active work still needs
  trusted owner review before service restart; **live rollout is not cleared**.

**Tests verified in isolated local fixtures:**
`python3 -m unittest tests.test_diagnostic_managed_runtime_7_7
tests.test_single_project_diagnostic_runner -v`: real Git subprocess
SUCCESS/FAILED→incident, one exclusive SQLite owner, exact approval, no
replay/dirty source checks PASS. Whole local suite: **900 tests OK, 2 skipped**;
source and workflow security scans and compileall PASS; isolated wheel
`ai_agent_engine-0.3.20a0` built successfully (local SHA-256
`803df55b46224f2ccb081991f344e2117a8b577bd86b862b6eb51f1b14ed9fe4`).
These tests did not touch Netcup. The candidate code has **not been installed**
and must not be used as a live release until a distinct source/checkpoint
and signed release gate are approved and evidenced; the currently installed
root operator is pinned to older source `60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23`
and cannot accept this candidate. Do **not** route this runtime change through
the generic owner-admin workflow as a shortcut. New separate signer/installer
review, crash recovery plan and host resource checks are still required.

**Latest verified live rollback reference (unchanged by this candidate):**
core `0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b`;
add-on source `60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23`, active
`ae-managed-diagnostics.service` per signed owner run `44737886631`.
Scheduled backup first natural cycle still `DEFERRED` to 21.11.2026 03:00
UTC. **7.7 remains PARTIAL; do not advance to 7.8 or touch Windows/other
projects.**

---

# HANDOFF — 20.11.2026, AI Agent Engine 7.7 / isolated diagnostics ACTIVE, 7.7 PARTIAL

## Current blocker — real managed FAILED→incident QA needs an authorized task producer

**Read-only code assessment at source `60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23`, verified 20.11.2026:**
`ai_agent_engine/diagnostic_managed_runtime.py:run_managed()` calls
`open_singleton()` then `serve_local_intake()`; it **never** invokes
`SingleProjectDiagnosticRunner.run_next()`, creates no task admission,
does not issue `EXECUTE_TOOL` grants and has no automatic worker loop.
`diagnostic_intake_service.process_local_event()` requires a previously
durable *real* `FAILED` task and authenticated same-process owner; a forged
socket failure must be rejected and must not count as a live incident.
The standalone component's real subprocess FAIL tests were offline, not on
Netcup. Latest installed release and first socket/restart live probes are
documented below; no new Netcup test was performed by this read-only review.

**Safe next implementation before meaningful live QA:** review and test a
one-time trusted task admission + explicit owner-scoped grant/execution path
**inside the same already-owned task process**, with provenance of a real
verification failure and a verified incident/QA readback. Protect the
previously registered single project, existing project Git source, runtime
SQLite/registry and backups; never open a second task writer or inject a fake
incident. Any new runtime code must pass offline tests and the separate
owner-signed release process. **Permission boundary:** creating a task/grant
writes into existing live SQLite; changing those working records needs the
owner's specific consent to the exact controlled test. If no legitimate real
failure occurs, report `NO_FAILURE_OBSERVED`, not a synthetic PASS.
**Current status: 7.7 PARTIAL / LIVE QA BLOCKED**, no 7.8 or Windows/other
project changes. Scheduled diagnostic backup observation remains `DEFERRED`
only until the normal 21.11.2026 cycle as recorded below.

---

## Owner-approved 7.7 sequence exception — 20.11.2026

Owner explicitly answered **yes** to deferring **only** the first naturally
scheduled diagnostic backup observation until the next `ae-backup.timer`
cycle, while preparing the independent **real managed FAILED → incident →
verified QA** path inside 7.7. The reason is timing: diagnostic backup hook
installed after 03:00 UTC today, next 03:00–03:06 UTC on 21.11.
**Risk:** scheduled `ExecStartPost` could still fail; first manual snapshot,
SHA verification and three-DB restore-smoke PASSED but do not replace this
evidence. No destructive live data change until a scoped owner-approved test
and safe recovery are established. **Return condition:** after next cycle,
read-only inspect timer/service history and independently verify a *new*
private diagnostic snapshot; keep `DEFERRED` until then, not `[x]`.
`IMPLEMENTATION_ROADMAP.md` updated in docs-only SHA
`e7d92e8462b0a1f26c9aa20e0cb6dc3b42b889ba`.

**Exact installed runtime boundary:** pinned source
`60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23` opens one `TaskInbox`
and serves a private socket but deliberately never calls `run_next()`,
never admits tasks or creates `EXECUTE_TOOL` grants.
The live socket `HOLD` probe and a restart are **not** real FAIL→incident QA.
The next independent 7.7 step is to review a safe, bounded, authenticated
real-worker QA path without a second SQLite writer or fake failures.
Baseline core rollback still `0e04af007375d82daf8f7d3b36c71abb0c784e0b`;
Windows, other projects, 7.8 and paid APIs remain untouched.

---

## Current gate — awaiting first scheduled diagnostic backup (20.11.2026)

**This is not yet PASS.** Exact reviewed source `infra/systemd/ae-backup.timer`
specifies `OnCalendar=*-*-* 03:00:00 UTC`, `RandomizedDelaySec=5min`,
`AccuracySec=1min`, `Persistent=true`.
The one-project diagnostic backup hook was installed and its first manual
snapshot verified by Netcup owner-admin [run 44726722286](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44726722286)
at 2026-11-20 11:21 UTC, **after** the daily 03:00 UTC event.
The next ordinary combined backup is therefore due **2026-11-21 about
03:00–03:06 UTC (05:00–05:06 Europe/Kyiv)** if the live timer retains the
reviewed schedule. No subsequent scheduled diagnostic snapshot has been
observed, so do not claim autonomous backup PASS.

**Read-only evidence needed after this time:** fresh
`systemctl show ae-backup.timer` / last trigger,
`ae-backup.service` success after the scheduled trigger,
a *new* verified diagnostic snapshot in
`/var/backups/ai-agent-engine-diagnostics`, plus existing controller and
three baseline units remaining healthy. Preserve the original backup files,
drop-in and all snapshots. Existing GitOps read-only status workflow checks
only three units and controller symlink, **not** backup chronology/private
snapshots. A narrowly reviewed authenticated metadata-only Netcup query will
be needed; do not pretend currently available status workflow proves it.
**No forced backup, deployment, service restart or private data mutation
was performed during this scheduling check.** The current gate remains
`PARTIAL / WAIT_FOR_SCHEDULED_TIMER`; do not skip to the real failure QA
without owner decision under the roadmap. Controller rollback stays
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

---

## Latest verified — signed isolated diagnostics ACTIVE on Netcup, core unchanged

**Current source before this docs-only handoff update:** GitHub `main` `f1969a042d78f292302c1f189676fb8ce93ae4e7`.
**Prepared artifact:** exact reviewed source `60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23`, wheel `ai_agent_engine-0.3.19a0-py3-none-any.whl`, SHA-256
`86ee06520edcb68e5cc160a68822977fe3b27c7c1a412f58f92e653bbb6c3900`
(independently recalculated from downloaded run artifact; matches manifest).
[Preparation run 44737117973](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44737117973) **SUCCESS**.
[Unprivileged Netcup transfer run 44737411751](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44737411751) **SUCCESS**, including exact artifact and on-host SHA-256 verification.
**Owner explicitly confirmed service activation in chat.**
[Separately signed add-on activation run 44737886631](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44737886631) **SUCCESS**, server installer output
`MANAGED_DIAGNOSTICS_7_7.status=MANAGED_DIAGNOSTICS_ACTIVE` at 2026-11-20 12:41:49 UTC.
The service `ae-managed-diagnostics.service` was installed/enabled/started, restart probe **PASS**, local Unix socket probe **HOLD_EXPECTED**, owner PID/UID check **PASS**, 56 Python source files validated. It reported `baseline_services_unchanged=true`,
`old_controller_restarted=false`, `live_release_changed=false`,
`no_tasks_or_grants_created=true`, `model_or_network_enabled=false`.
Isolated project source pinned at `741fc1a4e62b52922611e1e28d4805d727dffe4d`.

**Existing controller/rollback reference:** package `0.3.11a0`, live symlink SHA
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`; no core promotion.
The new diagnostic unit can be **stopped** independently with
`systemctl disable --now ae-managed-diagnostics.service` through the approved Netcup admin channel (not executed).
This is a stop procedure, **not** a verified full uninstall/rollback.
The previously active baseline `ae-controller.service`, `ae-backup.timer`,
`ae-host-check.timer` remained active during installer checks.

**Still required to finish 7.7:** observe a genuinely scheduled backup cycle;
conduct a controlled real managed FAILED → diagnostic incident → owner-verified QA
without synthesizing incidents or changing live customer/project data;
measure CPU, RAM and disk consumption during operation.
First diagnostic service lifecycle/socket verification is finished.
**7.7 PARTIAL; 7.8 HOLD.** Leave Windows and other projects untouched.
For the next step, verify the then-current `main`, service/core state and source
before any release or live test; no generic controller promotion.

---

# HANDOFF — 20.11.2026, AI Agent Engine 7.7 / signed add-on gate, live HOLD

## Latest — Netcup public signing trust installed, activation still HOLD

**Owner-approved exact host action:** GitHub `main` parent source
`f9e703d67a48aff1d354dc651eebfe2c046ec14a`, one immutable owner-admin
request `7b354439e5de1cb8393be71d9dc34842`, committed as
`2487cf95cb29fe5837670b4621aed318eb86ca61`.
The authenticated [Netcup owner-admin run 44736497987](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44736497987)
**SUCCESS**. Server evidence:
`DIAGNOSTIC_SIGNING_7_7.status=DIAGNOSTIC_SIGNING_BOOTSTRAPPED`,
`scope=vl-ktk/ai-agent-engine`, `signer_public_only=true`,
`restricted_addon_operator_installed=true`, `trusted_installer_pinned=true`,
`new_sudo_or_ssh_permissions=false`, `diagnostic_service_started=false`,
`core_release_changed=false`.

**Exactly installed root files:** `/etc/ai-agent-engine/release-signers`
(public key only, `0644`),
`/usr/local/libexec/ae-release/diagnostic_addon_operator.py` (`0444`),
`/usr/local/libexec/ae-release/activate_managed_diagnostics_7_7.py` (`0444`).
Bootstrap checked the reviewed SHA-256 of both Python files and exact file
modes after the restrictive admin `umask(077)`, checked the current release
and all three old baseline units before/after writes; existing files were
not overwritten. The prior and still-active controller version/rollback ID
is `0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
The previous no-Netcup signature validation
[run 44735340945](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44735340945)
also passed. No new service, socket, tasks, permissions or models activated.

**Next single step:** manually owner-dispatch the exact
`release-preparation.yml` for reviewed source
`60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23` under a freshly checked
`main`; capture full wheel SHA-256 and successful run ID, then separately
owner-dispatch the verified transfer, recheck Netcup core SHA and finally
signed add-on activation. Do not invoke generic core release promotion.
Live diagnostic restart/socket, scheduled backup observation, real
FAILED→incident→verified QA and CPU/RAM/disk measurements still remain.
**7.7 PARTIAL, 7.8 HOLD.**

## Previous — reviewed bootstrap umask fix, before Netcup installation

**Source baseline:** GitHub `main` `8a492158bb3c46f7bfe61d341d6bc8622720c189`
(recheck HEAD before any request); active Netcup core last observed
`0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Owner-manual, no-VPS signature check [run 44735340945](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44735340945)
**PASS**, including exact public key match, OpenSSH Ed25519 signature and
verification; both VPS SSH/install steps **SKIPPED**.

**Safety fix awaiting source publication:** the authenticated owner-admin
runner sets `umask(077)`, so initial root file creation for modes `0644` and
`0444` would actually result in `0600` and `0400`. The additive bootstrap
`bootstrap_diagnostic_signing_7_7.py` now calls `fchmod` on the *same newly
opened descriptor* before checking the final inode; it tracks the newly
created path immediately for private rollback of partial writes. Eight
focused signing tests PASS including restrictive umask, no-clobber and
signature-rejection cases; full regression **895 OK (2 skipped)**,
source/workflow scans and compileall PASS.
**No root bootstrap, diagnostic unit, socket or model has been installed**.
Next: merge tested narrow fix, recheck fresh `main`/Netcup SHA, submit one
owner-admin bootstrap for public signer and trusted operator; then owner-only
manual release-preparation/transfer/signed activation. Do not use generic
controller promotion, Windows, other projects or paid APIs. 7.7 PARTIAL,
7.8 HOLD.

## Latest — isolated signed activation path, owner-approved, source preparation

**Exact source baseline for this change:** GitHub `vl-ktk/ai-agent-engine`
`main` `df70bbd9989d25f18a0079acb125abbecd934ed2`; recheck before PR,
request or deployment. **Last live Netcup SHA / rollback:**
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`, installed core `0.3.11a0`.
Do not treat this older observation as a fresh host check.

**Owner scope:** only the approved AI Agent Engine diagnostic stage 7.7.
The owner approved a separate signing key and limited installation operator.
GitHub UI confirmed a distinct `AE_RELEASE_SIGNING_PRIVATE_KEY` secret;
the private key is not committed or printed. Matching public allowed-signer
is hard-pinned in the owner-admin bootstrap. The existing Netcup full owner
admin channel means **no new sudo/SSH rights are needed**.

**Prepared source files:**
- `infra/deploy/diagnostic_addon_operator.py`: root-only fixed add-on operator,
  strict signed intent with bounded freshness and separate operation name;
  source pinned to `60a53cb6f8654700ccb630ef0ad75f3fe1ff0c23`, core live
  SHA pinned to `0e04af...`, exact wheel SHA, root-owned reviewed installer,
  verified root-private wheel snapshot. No core promotion or controller restart.
- `ops/admin-scripts/bootstrap_diagnostic_signing_7_7.py`: one-time owner-admin
  additive install of public signer, trusted add-on operator and previously
  reviewed diagnostics installer; creates no service/task, changes no sudoers.
- `.github/workflows/netcup-owner-diagnostics-activate.yml`: owner manual
  `check-signature` and `activate` modes; separate signing secret, pinned
  SSH host identity, existing release-preparation/transfer artifact, strict
  main/source/live SHA checks. The self-check is **read-only/no Netcup**.
- `tests/test_diagnostic_signing_gate_7_7.py` and workflow boundary rules;
  [`MANAGED_DIAGNOSTICS_7_7.md`](./infra/orchestrator/MANAGED_DIAGNOSTICS_7_7.md)
  describes exact safety limits.

**Offline verification of this candidate:** 7 targeted signing tests PASS;
full suite **894 OK (2 skipped)**; workflow policy scanner,
public-source scan, `compileall`, YAML parse and local wheel build
`0.3.19a0` PASS. **Separate private signing key self-test on GitHub,
root bootstrap and Netcup add-on activation have not run yet.**

**Next mandatory order, no shortcut:** test Actions secret signing and matching
public key with manual `check-signature` (64-zero wheel digest); only after
PASS publish a single reviewed owner-admin request to install public trust;
then owner-manual `release-preparation` for exact `60a53...`, transfer the
independently verified wheel, recheck `main` and Netcup active SHA, and run
the separate signed diagnostics activation with real wheel digest. Afterwards
test socket/restart and one-project safety, scheduled backup, true failure →
incident → verified QA and CPU/RAM/disk. Until actual Netcup checks,
**service not installed, 7.7 PARTIAL, 7.8 HOLD**. Never start the obsolete
standalone sidecar, update core/Windows/other projects or fake incidents.

## Previous source checkpoint — in-process diagnostic bridge, deployment HOLD

## 7.7 — single-process managed diagnostic candidate, SOURCE ONLY / activation HOLD

**Источник перед этой правкой:** GitHub `vl-ktk/ai-agent-engine` `main`
`50c593e03d9ac4956cddcd54dfaaa82abec41f5d`; source-revert только после
повторной сверки актуальной ветки. Последний действительно проверенный Netcup
active/rollback: `0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
В рамках этой source-only работы новой живой проверки Netcup нет.

**Подготовлено:** `ai_agent_engine/diagnostic_managed_runtime.py` держит один
approved TaskInbox (эксклюзивный Linux `flock`), один registry, закрытый
AF_UNIX socket и инертный `SingleProjectDiagnosticRunner` без grants и запуска
задач. Проверяет строгую private config, ноль незавершённых задач и точную
подготовленную Git-версию проекта `741fc1a4e62b52922611e1e28d4805d727dffe4d`.
Отдельный проверяемый кандидат systemd/installer:
`ops/admin-scripts/activate_managed_diagnostics_7_7.py`, протокол
[`MANAGED_DIAGNOSTICS_7_7.md`](./infra/orchestrator/MANAGED_DIAGNOSTICS_7_7.md).
Модуль pinned SHA-256
`dcf077701d2fd92fe6cef5cebcd8966e0fd3217c7c8c5a88eb3de447ec4e769b`.
Не заменяет текущий `/opt/ai-agent-engine/current`, controller, backup,
секреты/доступ и чужие проекты.

**Локальные проверки:** 11 новых offline tests PASS; полный регресс
**883 OK (2 skipped)**, `compileall`, public-source scan и workflow-boundary
scan PASS. Wheel из текущих исходников собран; это **не** согласованная живая
выкладка. Локальное AF_UNIX bind возвращает `EPERM`; настоящий socket/restart
QA остаётся Netcup-действием после release gate. GitHub CI отдельно проверить.

**Блокер запуска:** действующий протокол 7.7 требует ручной подписанный
owner-controlled release gate для нового runtime-кода. **Не создавать
`ops/admin-requests` для обхода этого порядка.** Нужно выбрать и подтвердить
способ signed deployment отдельного add-on либо узкий candidate через
существующие `release-preparation`/`transfer`/`activate`; нельзя слепо
продвигать весь `0.3.19a0` поверх live `0.3.11a0`. Ни installer, ни socket,
ни diagnostic service в этой итерации **не запускались**. 7.7 `[ ] PARTIAL`,
failure→incident→QA/overhead ещё не проверены, 7.8 HOLD.

## 7.7 — приватный диагностический бэкап на Netcup LIVE PASS

**Источник перед следующим шагом:** GitHub `main`
`47315de0deaf35528c95be55a37b7f2ea64fd7d1` (проверить HEAD перед
source revert); Netcup рабочий пакет остался `0.3.11a0`, active/rollback SHA
`0e04af007375d82daf8f7d3b36c71abb0c784e0b`.

**Фактически выполнено:** через source [PR #70](https://github.com/vl-ktk/ai-agent-engine/pull/70)
и аутентифицированный owner-admin [run 44726722286](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44726722286)
подключён отдельный one-project backup `/var/lib/ai-agent-engine-diagnostics`
→ `/var/backups/ai-agent-engine-diagnostics` к уже активному
`ae-backup.timer` через один обратимый `.service.d` drop-in (`ExecStartPost`).
Оригинальные `/usr/local/libexec/ae-backup.py`, `ae-backup.service`,
`ae-backup.timer` не заменены; новый диагностический сервис не запущен.
Сервер вернул `DIAGNOSTIC_BACKUP_ENABLED`, exact scope
`vl-ktk/ai-agent-engine`, снимок
`20261120T112114.457886Z-dac25d75`, `retained=1`, независимый
`verify PASS` и изолированный `RESTORE_SMOKE_PASS` трёх SQLite.
`systemd-analyze verify`, эффективный `ExecStartPost`, три базовых сервиса
и прежний live release проверены в том же owner-admin run. Код: [протокол](./infra/backup/DIAGNOSTIC_BACKUP_7_7.md),
12 новых disposable backup tests; локальный регресс **872 OK (2 skipped)**,
GitHub Ubuntu Python 3.11/3.12/3.13 и wheel PASS,
Windows CI FAIL без изменений Windows.

**Ограничение:** ещё не наблюдалось первое **автоматическое** выполнение
нового шага в следующем цикле `ae-backup.timer`; ручной первый снимок и
test-only restore действительно прошли. Это только локальные копии на том же
VPS, не off-host DR. Не перезапускать/перезаписывать старый backup service
и не удалять снимки для «проверки».

**Следующий ход в том же 7.7:** отдельный private Unix socket parent и ровно
один управляемый диагностический процесс, затем живые failure→incident→QA,
CPU/RAM/disk overhead, подтверждение сохранности старых сервисов; без
Windows/других проектов/платных API. 7.7 `[ ] PARTIAL / LIVE HOLD`, 7.8 HOLD.

## 7.7 — первый проект НА СЕРВЕРЕ УТВЕРЖДЁН, независимая проверка PASS

**Актуальная проверенная точка перед продолжением:** GitHub `main`
`bda7eb55644d2b16c762ae2ee66c39ad598aa1c0` (source rollback baseline
для следующей source-правки; всегда перечитать HEAD до отката).
Только для `vl-ktk/ai-agent-engine`, точный proposal
`proposal_8950a54bb02d4537943c5ed6f3286696`, digest
`8443ee2fd8de2cb0c893a39420b0229b463a055b014f3bf93c571952f573dd56`:

- Fresh [Netcup audit 44722400997](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44722400997)
  **SUCCESS**: runtime `0.3.11a0`, exact deployed rollback SHA
  `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, baseline units active;
  host-wide CPU 0.0%, RAM 7.6%, диск 1.9% (не diagnostic overhead).
- Защищённый authenticated owner [registration 44722888936](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44722888936)
  **SUCCESS**: `APPROVED_INERT`, `approval_record_created=true`, leader SQLite
  v2, точный project scope, prepared Git `741fc1a4e62b52922611e1e28d4805d727dffe4d`,
  `service_activated=false`.
- [Independent read-only verification 44724070020](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44724070020)
  **SUCCESS**: `APPROVAL_VERIFIED_READ_ONLY`, exact registry/leader identity,
  schema/app IDs/SQLite integrity, zero tasks, immutable prepared Git checkout,
  no diagnostic socket, existing baseline services active. Открыт только
  `private_host_directories` (пока нет socket parent). Новый скрипт и тесты
  опубликованы через PR #66/#67; `860 unittest OK (2 skipped)` локально,
  столько же проверено на GitHub owner-admin Ubuntu. Windows CI отдельно FAIL;
  Windows не меняли.

**Что осталось в том же 7.7:** backup coverage *новой* частной ветки
`/var/lib/ai-agent-engine-diagnostics` (нынешний `ae-backup.py` копирует только
`/var/lib/ai-agent-engine`), проверка изолированного восстановления,
private socket/один runtime, живой failure→incident→verified QA,
CPU/RAM/disk overhead. Диагностику не запускать до backup/QA gates, другие
проекты/секреты не менять; 7.7 `[ ] PARTIAL / LIVE HOLD`, 7.8 не начинать.

## Текущий шаг после переноса чата — owner proposal / offline registration gate

**Исходная ветка для этого изменения:** GitHub `vl-ktk/ai-agent-engine` `main`
`2d53c804adba6de3dd54bd432c36b31c3e1fec04`. Следующий шаг — получить
внешнее аутентифицированное подтверждение **точной** заявки
`proposal_8950a54bb02d4537943c5ed6f3286696`, SHA-256
`8443ee2fd8de2cb0c893a39420b0229b463a055b014f3bf93c571952f573dd56`.
Ссылка на предложение и процедуру: [HOST_OWNER_APPROVAL_7_7.md](./infra/orchestrator/HOST_OWNER_APPROVAL_7_7.md).

**Подготовлено только в исходнике:** жёстко закреплённый payload, новый
однопроектный `approve_single_project_7_7.py` для **уже созданного** приватного
каталога Netcup и offline tests. Он не стартует сервис, не создаёт задачи,
grants, сокет и не подключает модели. Owner-admin JSON **не создавался**,
workflow **не запускался**, запись в реальный project registry **не внесена**.
Digest owner-admin script:
`59d4c99aebbd7b0c611a33ffbe27e126216f4ccf4c65645645df45b4b8bfd742`.
Проверено локально на текущих исходниках: **8 новых targeted PASS**,
**855 unittest OK (2 skipped)**, `compileall`, public-source scan,
workflow-boundary scan, staged diff и wheel `0.3.19a0` **PASS**. GitHub CI
для исходной правки [run 44720757706](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44720757706):
Ubuntu Python 3.11/3.12/3.13 и wheel **PASS**; Windows **FAIL**
(`fcntl` и один дополнительный `AssertionError`; Windows не меняли). PR
[#62](https://github.com/vl-ktk/ai-agent-engine/pull/62) объединён в
`main` **`f217d100a70672e64966fe83f3d9c14a13d47c8f`**.
Предыдущий source SHA для адресного отката — **`2d53c804adba6de3dd54bd432c36b31c3e1fec04`**;
откат исходника только после проверки текущего `main` через `git revert`
в GitHub без force-push. Изменений Netcup/Windows и админ-запросов не было.
Актуальная live Netcup версия до нового read-only подтверждения — прежний
зафиксированный `0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`.
Разрешение на новый host write и точное owner approval нужно получить отдельно.

**Статус 7.7:** `[ ] PARTIAL / LIVE HOLD`. Следом после подтверждения заявки:
fresh GitHub/Netcup checks, owner-admin scoped registration, backup coverage,
private socket, один управляемый runtime, затем E2E failure→incident→verified QA
и реальные CPU/RAM/disk замеры. Windows/другие проекты/платные API не изменять;
7.8 не начинать.

## Подтверждено: первый приватный проект на Netcup подготовлен, сервис не запущен

**Реальный результат 20.11.2026:** опубликованы [исходники provisioning](https://github.com/vl-ktk/ai-agent-engine/commit/741fc1a4e62b52922611e1e28d4805d727dffe4d) и отдельный immutable owner-admin request `f31b7ab510cb2141a4170a7cc775c36b` в GitHub `main` **`578c1406cbfa667363075b43e57f441fb1ced832`**. [Netcup owner-admin run 44713790672](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44713790672) завершился **SUCCESS**, журнал host вернул `PROVISION_7_7.status=PREPARED_INERT`, `schema=1`, `task_schema=14`, `registry_schema=1`, `scope=vl-ktk/ai-agent-engine`, `source_commit=741fc1a4e62b52922611e1e28d4805d727dffe4d`. Это подтверждает фактическое создание выделенного приватного пространства `/var/lib/ai-agent-engine-diagnostics`, пустой TaskInbox v14, пустого project registry v1, `runtime.json` и checkout проверенного Git SHA. Новая структура принадлежит `ae-runtime` и проверяется на private permissions; существующее рабочее хранилище не мигрировали.

**Безопасные границы:** `owner_approval_created=false`, `service_activated=false`, readiness **`HOLD_OWNER_APPROVAL_AND_RUNTIME_ACCEPTANCE`**. Не создавали поддельное `OwnerDecision`, реальную project-leader DB v2, задачи, grants, новый unit/socket, runtime model, не включали платные API. Live active release **остался `0e04af007375d82daf8f7d3b36c71abb0c784e0b`**, установленный пакет **`0.3.11a0`**; это исходный checkpoint для отката при *будущем* package deployment, который в этом шаге не потребовался. На Windows и других проектах ничего не меняли. Административный GitHub-транспорт, как обычно, сохранил приватные job-evidence отдельно в `/root/ae-admin-jobs`.

**Проверено:** локально **847 тестов PASS (2 skipped)**, `compileall`, public-source scan, workflow-boundary scan, wheel `0.3.19a0`, staged diff PASS; GitHub [Linux CI run 44713514156](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44713514156) Python 3.11/3.12/3.13 и wheel **PASS**. Общий CI не зелёный только из-за прежней Windows-only ошибки `fcntl` — **не исправляли Windows**. Живой owner-admin provisioning PASS, source SHA совпал, новый service **не был запущен**. Не считать это проверкой работающей диагностики или фактического CPU/RAM/disk overhead 7.7.

**Следующий отдельный шаг:** через доверенный интерфейс получить действительно аутентифицированное одобрение владельцем точного `ProjectProposal` (id/hash), затем project-leader store v2, backup coverage, необходимые приватные пути сокета и один runtime-процесс; лишь после этого отдельная live QA failure→incident→verified result, измерение ресурсов, повторная проверка live SHA и owner-controlled release. Без новой проверки/разрешения сервис не активировать. **7.7 `[ ] PARTIAL / LIVE HOLD`; 7.8 не начинать.** Предыдущие разделы ниже описывают последовательность подготовки и аудита до этого выполненного шага.

## Актуальный шаг — строго однопроектный private provisioning, без activation

**Разрешение:** после live host audit владелец 20.11.2026 сказал «Хорошо, давай» на подготовку первого проекта Netcup. Исходник GitHub `main` **`ef276a190a495145e08921f44fe27ff91dbd7bf4`** (точный source baseline для возможного адресного revert новой правки после проверки HEAD). Live Netcup до шага: пакет `0.3.11a0`, immutable SHA **`0e04af007375d82daf8f7d3b36c71abb0c784e0b`** по [admin audit 44711570153](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44711570153); это checkpoint для отказа/отката, не вечное утверждение.

**Подготовленный исходник:** [`provision_single_project_7_7.py`](./ops/admin-scripts/provision_single_project_7_7.py), [протокол](./infra/orchestrator/HOST_PROVISIONING_7_7.md), [офлайн тесты](./tests/test_netcup_single_project_provision.py). Строго при отсутствующем target создаёт приватную root-структуру `/var/lib/ai-agent-engine-diagnostics` и `runtime.json`, пустые task SQLite v14/registry v1, реальный отдельный Git checkout SHA-reviewed source, затем передаёт весь новый каталог `ae-runtime` (0700 dirs/0600 data) и перепроверяет чистый source и schema. Никаких `OwnerDecision`, project leader DB/approval, grants, задач, models, новых unit/socket, service restart, package activation или других проектов. При ошибке **не удаляет** новый каталог, а перемещает его в приватный recovery артефакт GitHub owner-admin job; существующий target никогда не переписывает. После первой приёмки без authenticated owner decision host preflight должен оставаться **HOLD**.

**Процедура:** после локальных и Linux CI проверок сделать отдельный one-file `ops/admin-requests` с immutable parent SHA, fresh expected Netcup release, точным script SHA-256 и owner-actor gate. Административный канал самостоятельно архивирует source в `/root/ae-admin-jobs` и не трогает существующую data storage. После реального результата дописать run ID/блокеры сюда; до того live provisioning **не утверждать**. Backup coverage новой директории, реальный authenticated owner approval, production TaskInbox singleton, Unix socket parent и live QA/замеры overhead — **открытые зависимости**. Windows/другие проекты/секреты не менять, 7.7 `[ ] PARTIAL / LIVE HOLD`, 7.8 не начинать.

**Проверки текущих исходников:** 5 новых disposable tests включая no-overwrite, recovery, symlink refusal и fail-closed preflight; полный `unittest discover -s tests -q` **847 OK (2 skipped)**; `compileall`, public-source scan, workflow-boundary scan и staged diff **PASS**; локальный wheel `0.3.19a0` собран. SHA-256 проверяемого owner-admin скрипта **`8edfc99c9b5d30b12311272260c38158e60c1b87e3f20da0ce4543a3656e3f05`**. GitHub CI и host execution проверять отдельно после публикации; не приписывать им локальные результаты.

## Живой Netcup-аудит 7.7 выполнен — дальнейшая инфраструктура HOLD

**Источник перед этой записью:** GitHub `main` `dc76436bf6b57e6e7938d13749aa6c74c1fad7d2` (точный SHA предыдущего состояния для source-revert; только после проверки HEAD, без force-push). Новый однопроектный административный запрос `082f447a691e96d500ff94010c0859dc` через штатный owner-admin workflow [44711570153](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44711570153) — **LIVE PASS**. Пinned source `a9cbb63eeaef62ba0b0679c46bf5556bdb61ff8c`, script digest `59e19500a90445cf4ecd6255d4aace0760c67eacdd72b9e6b101c3344061ff3c`. Админ-канал выполнил полный offline regression и запустил **только read-only host audit**; его технический транспорт сохранил приватный source/evidence в `/root/ae-admin-jobs/<request_id>`. Не было deployment, restart, миграции, новых сервисов, grant или доступа к secret contents. Windows не меняли.

**Факты с VPS:** установленный пакет **`0.3.11a0`**, current release/rollback baseline **`0e04af007375d82daf8f7d3b36c71abb0c784e0b`**, `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` активны. В **предлагаемых** путях `/var/lib/ai-agent-engine-diagnostics/{projects,workspaces,tasks.sqlite3}`, project registry и `/etc/ai-agent-engine/diagnostic-runtime.json` — `missing`. Это не доказывает, что похожие файлы отсутствуют во всех возможных каталогах VPS, но конкретный approved runtime для 7.7 на этих путях **не provisioned**. Отдельной authenticated owner approval, реальной TaskInbox runtime identity и live diagnostic processing нет доказательств. **7.7 `[ ] PARTIAL / LIVE HOLD`; 7.8 не начинать**.

**Краткий замер хоста в момент аудита:** CPU busy **0.0%** (короткий сэмпл), RAM used **7.5%**, filesystem used **1.9%**. Это **весь хост**, не доля нашего AI-ядра и не прогноз нагрузки будущего 7.7. Долговременные данные CPU/IO/дисковой скорости и собственный budget/retention не измерены; не выдавать цифры о влиянии диагностики до её контролируемого запуска.

**Проверки:** исходники owner-admin script + 5 offline tests; весь локальный регресс **842 OK (2 skipped)**; compileall, public-source, workflow boundaries, wheel PASS. GitHub Linux Python 3.11/3.12/3.13 + wheel [run 44711290442](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44711290442) PASS; Windows job FAIL по `fcntl` — вне задачи. Новый root-admin job PASS, GitHub CI для request commit имеет общий FAIL из-за Windows, не считать весь matrix зелёным. В результате Netcup **не была активирована** новая версия: target remains `0.3.11a0`.

**Следующий безопасный шаг внутри 7.7:** отдельный, точный проектный provisioning для `vl-ktk/ai-agent-engine` (корневая runtime-identity, приватные каталоги/registry/task DB и доверенное owner-approved решение, без выдуманного approval), подготовка контролируемой one-process unit + закрытого сквозного failure→incident QA. Перед каждым host mutation сверить live SHA с `0e04af0...`, сделать snapshot/rollback, запрещать изменение других проектов/Windows, не обходить owner-only GitHub gates. Перед activation повторить live status и построить проверенный immutable wheel/release candidate. Не запускать параллельных TaskInbox писателей или obsolete diagnostic sidecar; не включать платные AI и ресурсоёмкий архив автоматически.

## Следующий шаг 7.7 — owner-admin аудит существующего Netcup, без активации

**Разрешение:** 20.11.2026 владелец сказал «Давай, даю все разрешения» на продолжение подключения 7.7. Ограничение одного проекта `vl-ktk/ai-agent-engine`, защита рабочих данных и штатные owner-only release gates сохраняются. GitHub исходная ветка до новой проверки: `53536e9ff58745ffbd7073ecd347f975e06469e5`. После разрешения выполнена новая **read-only** GitOps проверка [44710573295](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44710573295) — **PASS**; сервисы `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` активны, current release SHA **`0e04af007375d82daf8f7d3b36c71abb0c784e0b`** (этот же SHA — точный baseline rollback до будущей выкладки). Запрос-источник `c053baddf1fbab8bbeaa775363e12f3381892b73`. Это проверка статуса, **не** proof готового 7.7.

**Текущая работа:** безопасный отдельный [`diagnostic_host_audit_7_7.py`](./ops/admin-scripts/diagnostic_host_audit_7_7.py) для уже существующего GitHub owner-admin канала. Только read-only status/proposed private path metadata, версия пакета и краткий host-wide CPU/RAM/disk snapshot; без чтения секретов и данных SQLite, произвольных команд, создания grant/approval, деплоя, новых systemd служб, перезапусков, очистки и платных API. Административный канал всё же сохраняет свой проверенный immutable source/evidence в приватном `/root/ae-admin-jobs` — отличать это от полного отсутствия host writes. Snapshot **не** означает overhead диагностического ядра и не доказывает, что оно подключено. При несовпадении SHA/правах/сервисах — STOP. Сначала опубликовать и проверить код, затем отправить **отдельный** owner-admin request с pin `source_sha`, `expected_current` и SHA-256 скрипта. Проверить ответ GitHub Actions и сохранить реальные blockers. Ни Windows, ни другие проекты не трогать.

**Локальные проверки этого кода:** 5 новых offline тестов `PASS`; общий `unittest discover` **842 OK (2 skipped)**, `compileall`, public-source scan, workflow-boundary scan, staged diff PASS. Локальный wheel `0.3.19a0` собран, содержит диагностические модули (админ-скрипт остаётся в исходнике, а не в установленном runtime wheel). SHA-256 **админ-скрипта** `59e19500a90445cf4ecd6255d4aace0760c67eacdd72b9e6b101c3344061ff3c` — pin для последующего immutable owner GitHub request. GitHub CI/живой admin-аудит подтвердить отдельно, не объявлять заранее.

**Статус:** 7.7 `[ ] PARTIAL / LIVE HOLD`; исходник `0.3.19a0` есть в GitHub, полноценный host task runtime/owner approval и live QA ещё не подтверждены. Перед реальным activation заново сверить live release SHA, точный candidate+wheel digest, rollback и выполнить проверенные owner-only release workflows. Не начинать 7.8.

## Актуальный шаг — read-only проверка готовности host, source-only `0.3.19a0`

**Задача/границы:** по «Давай» подготовить следующий безопасный шаг 7.7 для **единственного** проекта `vl-ktk/ai-agent-engine`; не трогать Netcup, Windows, секреты/права, существующие БД, сторонние проекты, платные сервисы и GPT/Claude. Источник до изменения: GitHub `main` `c15b2b9f71572001012ada42542aff066f6e54fa` (для адресного source-revert после проверки HEAD). Исторический Netcup rollback SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b` / пакет `0.3.11a0` — **не свежий** live замер.

**Сделано в источнике:** [`diagnostic_host_preflight.py`](./ai_agent_engine/diagnostic_host_preflight.py) и [операторский протокол](./infra/orchestrator/HOST_PREFLIGHT_7_7.md). Отдельный CLI-флаг `--config` осматривает **только существующие** 0600/0700 host config/каталоги, registry v1, project SQLite v2, task SQLite v14 под безопасным read-only режимом/неблокирующим shared lock, scope, неактивность очереди и чистую локальную Git-версию; при недостаточном/неоднозначном состоянии — HOLD с ограниченными кодами. Не создаёт ничего, не запускает процессы/сервисы и не выдаёт owner approval. Проверка *внутренней согласованности* approval-row — не внешняя аутентификация владельца. На Netcup CLI **не запускался**; 7.7 **`[ ] PARTIAL / LIVE HOLD`**, 7.8 не начинать.

**Проверки исходника:** 8 новых offline тестов; полный `python -m unittest discover -s tests -q` — **837 OK (2 skipped)**; `compileall`, `check_public_source.py`, `check_workflow_boundaries.py`, `git diff --cached --check` — **PASS**. Wheel `ai_agent_engine-0.3.19a0-py3-none-any.whl` собран, содержит `diagnostic_host_preflight.py`, SHA-256 `05f2769950936e587831e25ded931edc25b524190ce9eaf4cc2fbcb612c9d1fd`. GitHub source commit/CI проверять после публикации; local tests не доказывают Netcup host readiness.

**Осталось:** owner-validated preprovisioning ровно одного проекта, допустимые runtime-grants и выбранный host process/unit, fresh read-only Netcup release SHA непосредственно перед будущим owner-controlled release, безопасный candidate/rollback, ручные release-preparation/transfer/activate, live QA и измерения CPU/RAM/disk. Отдельное согласие на server mutation обязательно; ресурсоёмкие архив/retention/cleanup пока открыты.

## Текущий шаг — первый настоящий однопроектный offline task runner, `0.3.18a0`

**Источник до начала:** GitHub `vl-ktk/ai-agent-engine`, `main` `c8ba64d576c24eb46ae12bbd60ec700747fa79d7` (для адресного отката новой source-правки; перед `git revert` всегда снова проверить HEAD). Последняя подтверждённая live Netcup версия из прежнего read-only статуса `0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; это **не** новый замер. Windows и Netcup не меняли.

**Добавлено в исходник:** `ai_agent_engine/single_project_diagnostic_runner.py`, тесты и [протокол](./infra/orchestrator/SINGLE_PROJECT_RUNNER_7_7.md). `SingleProjectDiagnosticRunner` использует только **существующий** открытый exclusive `TaskInbox`, approved `ProjectLeaderStore`, private `0600` config и `TaskPermissionGate` в том же процессе; допускает ровно `vl-ktk/ai-agent-engine`. Ровно один runtime на один открытый inbox, конкурентные `run_next` запрещены. `run_next()` выбирает одну уже допущенную QUEUED задачу по приоритету, preflight Git baseline/dirty version, закрепляет workspace и запускает **ровно одну фиксированную read-only** команду `git diff --check` через `TaskProcessController.launch_gated`; разрешение `EXECUTE_TOOL` записывается в доверенный ledger перед разблокировкой дочернего процесса. Нет пользовательского shell/argv, интерпретации prompt, сетевых команд, моделей, новых grants, платных API, произвольных тестов или нового сервиса. Успешная реальная проверка → durable `SUCCEEDED`/delivery ACK; реальный Git check nonzero с идентичной source version → один `FAILED`/delivery exhausted и диагностический incident; неизвестность, отказ гранта, изменение Git, timeout и ранее активные процессы → HOLD/без auto retry. Два SQLite по-прежнему не атомарны; при сбое diagnostic write `FAILED` остаётся и повторять можно только evidence с проверенной версией, не действие.

**Сопутствующая безопасная правка** `TaskProcessController.launch_gated`: optional `before_release` исполняется после durable `RUNNING` и перед разрешением дочернему `exec`; при отказе child не выполняет код, команда отменяется. `quiet` подавляет stdout и наследование stdin только у нового ограниченного процесса; прежние вызовы без флагов работают без изменений. Новый шаг **не** включает реальный GPT/Claude task runtime/автоматическую бесконечную очередь и **не** является live 7.7. Нет пользовательского owner-auth канала, preprovisioned Netcup SQLite/release, host замеров/QA.

**Проверки локального исходника `0.3.18a0`:** 8 новых Linux/offline тестов runner, ещё 1 тест pre-release gate, полный `829 unittest OK (2 skipped)`; целевые `task_control` 21 PASS, `single_project_diagnostic_runner` 8 PASS; `compileall`, source scan, workflow boundary scan, `git diff --check` PASS. Wheel `ai_agent_engine-0.3.18a0-py3-none-any.whl` SHA-256 `5f9e6bbcd7c783344a37b264223ff72691748a9ed28d203c9595b41917da8017`, содержит новый модуль. Источник предыдущей версии `0.3.17a0` [GitHub Actions 44706436410](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44706436410): Linux Python 3.11/3.12/3.13 + wheel **PASS**, Windows **FAIL** по старому `fcntl`; Windows не исправлять. Новый CI проверить отдельно после публикации.

**Осталось:** 7.7 **`[ ] PARTIAL / LIVE HOLD`**. Нет установленного на Netcup однопроектного TaskInbox/runtime и утверждённой host identity/config/grant политикой с owner approval; текущая проверка — фиксированная Git, не общий AI worker. Следующее разрешённое направление — спроектировать host provisioning/owner-approval/release candidate и отдельно получить разрешение на изменение Netcup; непосредственно перед выкладкой сверить текущий Netcup SHA, проверки и rollback, использовать ручные owner GitHub workflows. Не изменять Netcup/Windows, рабочие данные, секреты, права и другие проекты; не переходить к 7.8, не включать фоновые сборщики или платные API без согласия.

## Текущий шаг — реальный process-exit → FAILED → диагностика, source-only `0.3.17a0`

**Что подготовлено:** только в GitHub-исходнике `ai_agent_engine/project_diagnostic_adapter.py` добавлен `TaskDiagnosticAdapter.finish_managed_process(...)`, который работает с **тем же живым** `TaskInbox` через уже существующий доверенный `TaskProcessController`. Успешное завершение не создаёт дефект; при фактически завершившемся изолированном child process и доказанном nonzero exit code контроллер атомарно фиксирует `FAILED`+audit в своей task SQLite, затем диагностический адаптер проверяет worker/assignment, версию Git и сохраняет bounded/idempotent incident в отдельную project SQLite. Перед terminal state выполняется проверка scope/source/baseline. Caller обязан сохранить Git baseline *до* выполнения процесса, а не доверять SHA от модели. Никаких моделей, новых грантов, планировщиков или серверных запусков эта функция не добавляет.

**Транзакционная граница:** две SQLite не образуют общую атомарную транзакцию. Если запись incident после `FAILED` не состоялась, процесс **не перезапускать**; доверенный owner может позднее повторить только `record_failed_task(...)` с теми же сохранёнными аргументами. Если они потеряны после crash — HOLD/ручная проверка. Полноценного task runner/автопоставщика событий `FAILED` на Netcup по-прежнему нет.

**Проверки кандидата:** 4 новых offline-теста настоящих завершившихся дочерних процессов: real nonzero→FAILED+incident, zero→SUCCEEDED без инцидента и отказ от ложного статуса, запрет чужой identity/Git, отсутствие replay после сбоя записи диагностики; `18` тестов адаптера, `1 skipped` из-за AF_UNIX sandbox. Общий регресс **820 OK, 2 skipped**; `compileall`, `check_public_source.py`, `check_workflow_boundaries.py`, `git diff --check` — PASS. Wheel `0.3.17a0` собран: SHA-256 `4cda80d81299b5fd16d49b4d1401412e49112aaf7de501f05a9f4d9fe9c5f811`, архив содержит все три диагностических модуля. **Исходный HEAD до шага:** `88a8bcd4605f8d9e1a2e6d2682ea8a4feee8de1d`; адресный `git revert` нового feature-коммита после проверки актуального `main`, без force-push. Netcup source/host не менялся — серверный rollback не нужен.

**Предыдущая Linux CI проблема `0.3.16a3` подтверждена исправленной:** [run 44705246327](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44705246327) — Ubuntu Python 3.11/3.12/3.13 и wheel **PASS**, реальный Unix socket тест в Ubuntu PASS; Windows отдельно **FAIL** по прежнему Linux-only `fcntl`, не менять. Для новой версии CI после публикации проверить отдельно. **Статус 7.7 `[ ] PARTIAL / LIVE HOLD`**, scope только `vl-ktk/ai-agent-engine`; никаких Windows/Netcup изменений, расходов, новых прав, секретов, рабочих данных, других проектов. Не начинать 7.8. **Следующее:** owner-approved live TaskInbox runtime и project registry, ручной GitHub owner-controlled release prepare/transfer/activate, свежий read-only SHA сервера и live QA/CPU/RAM/disk до закрытия 7.7. Последний известный Netcup release `0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b` (не свежий замер; перепроверить перед любой серверной правкой).

## Текущая работа — единый процесс TaskInbox + диагностика, source-only `0.3.16a3`

**Подтверждённая ошибка Python-кода и исправление `0.3.16a3`:** при удалении старого stand-alone пути был по ошибке удалён `from contextlib import closing`, а `serve_local_intake` по-прежнему использовал `with closing(conn)` сразу после `accept`. Это вызывало `NameError` в сокетном потоке, соединение не получало ответ; Linux CI отображал `TimeoutError`. Импорт **восстановлен**, временная CI-трассировка из теста удалена. Вторая версия `0.3.16a1` не устраняла причину; версия `0.3.16a2` была только диагностической, не live исправлением. Исходный SHA перед исправлением `f544636ca9ac49128531a82415b7d1dabc28928e`. **Подтвердить Linux socket CI после публикации `0.3.16a3` прежде, чем считать источник исправленным.** Netcup/Windows не затрагивать.

**Локальные проверки `0.3.16a3`:** 31 тест 7.7 PASS (1 skipped), полный `816 unittest OK (2 skipped)`; `compileall`, workflow boundaries, public-source scan, Git diff PASS. Добавлен локально исполняемый тест контекстного менеджера для cleanup сокета (без AF_UNIX), чтобы пропущенный импорт снова не прошёл незамеченным. Wheel `ai_agent_engine-0.3.16a3-py3-none-any.whl` собран, SHA-256 `c0b75082a6e245804bc35ddb980f3fe5fbf68645c6f8deb0a8c0949cac61e053`. AF_UNIX настоящий E2E выполняется только в GitHub Ubuntu CI, исход пока не подтверждён.

**CI диагностика `0.3.16a2` (временная):** повторный Ubuntu CI `0.3.16a1` [run 44704227901](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44704227901) опять **FAIL** в том же socket timeout (3 s) несмотря на binding на owner thread. Это **не** подтверждает причину, только наблюдение. Добавлена безопасная печать имён функций/строк текущего сокетного потока **лишь при timeout**, без raw events, токенов или путей. Следующая публикация — измерительно-диагностическая, **не** исправление; до выяснения причины нельзя считать Linux CI и 7.7 PASS. SHA перед диагностической публикацией `88919cbb769fc5959c487a3673981e19e2158494` для точечного отката.

**CI correction:** первая публикация этой привязки `0.3.16a0` (`8bb65d7f2158d560f35e6c1d5b556d431c08798e`) прошла wheel/Ansible checks, но GitHub Ubuntu Python 3.11/3.12/3.13 **FAIL** в единственном AF_UNIX-тесте (socket read timeout 3 s; [CI run 44703465223](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44703465223)); локальная среда этот socket test пропускает из-за sandbox EPERM. Исправление `0.3.16a1`: доверенную binding-конфигурацию создавать на owner thread **до** запуска socket thread, а затем использовать готовый in-process адаптер в уже проверенном socket loop. Проверка CI новой версии ещё должна подтвердить результат; не объявлять E2E PASS заранее. Windows по прежнему Linux-only `fcntl` FAIL, не менять.

**Проверки `0.3.16a1` перед GitHub CI:** целевые 30 unittest OK (1 skipped), полный регресс 815 unittest OK (2 skipped), `compileall`, workflow-boundary и public-source scans, staged diff PASS; wheel `ai_agent_engine-0.3.16a1-py3-none-any.whl` собран, SHA-256 `7ad23baeae700c3c2ad1d4f727f4477a4941abb20c41a498ca33f59035fadc10`. Unix-socket E2E **локально не выполнялся** из-за EPERM; исход первой попытки CI `0.3.16a0` — не PASS. Текущий опубликованный GitHub source перед hotfix `8bb65d7f2158d560f35e6c1d5b556d431c08798e` — адресный исходный коммит для отката hotfix.

После «Давай» владельца подготовлен безопасный **in-process** способ подключения диагностики 7.7 к **уже открытому** единственному `TaskInbox`: `bind_inprocess_diagnostics(config, inbox=..., scope=..., leaders=...)` возвращает адаптер в том же процессе; `run_configured_service(..., inbox=..., scope=..., leaders=...)` принимает локальные события по сокету, не открывая вторую task SQLite или новый registry. Валидация сверяет одобренный owner/project, фактический inode открытого task DB, private config `0600`, идентичность workspace и project-leader roots, ровно один источник Git; чужая область, неподтверждённая конфигурация и закрытая task DB получают HOLD. Автономный вызов CLI без владения существующей очередью **запрещён** (`standalone_task_owner_forbidden`); устаревший systemd sidecar остаётся только source-only и без рестарта. Приватные БД и approval без явного владельца не создаются, модель/инструменты/новые права не запускаются.

**Состояние:** GitHub parent source SHA `c04a26684454e18ea56c6c26e8f06480982e881f` (для адресного отката этого feature-commit); Netcup по последней независимой read-only проверке `0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b` (перед любой выкладкой пересмотреть). **Нет** запущенного на Netcup owner task runtime, производящего подтверждённые `FAILED` события, и нет подтверждённого owner-approved project registry. Ручной GitHub owner workflow обязателен после проверки готовности. **Netcup/Windows/секреты/права/другие проекты не менять, 7.7 [ ] PARTIAL / LIVE HOLD; 7.8 не начинать.** **Проверки:** 30 тестов 7.7 PASS (1 skipped: AF_UNIX sandbox EPERM); полный `unittest` **815 test cases OK, 2 skipped**; `compileall`, workflow-boundary scanner PASS; wheel `ai_agent_engine-0.3.16a0-py3-none-any.whl` собран, содержит 7.7-модули, SHA-256 `b59ef0498dc3e16213835ffcfed1e51cf362060a0afb5b682b35a905060b2246`. Отдельный CLI отказал со статусом 1, как и задумано. GitHub CI и Netcup E2E — только после публикации/подключения.

## Последнее решение владельца — сначала только AI Agent Engine

Владелец **согласовал подключение только проекта AI Agent Engine**; никакие другие проекты включать или наделять доступом нельзя. Для первого проекта зафиксированы допустимые `OwnerScope` идентификаторы: `owner_id=vl-ktk`, `project_id=ai-agent-engine`. Это **внутренние идентификаторы**, а не новые GitHub-аккаунты, учетные данные или доказательство аутентификации. Первый runtime `0.3.15a0` fail-closed требует **ровно один project_id** и совпадающий source binding; набор из двух проектов отклоняется. Образец без секретов: [single-project config](./infra/orchestrator/diagnostic_runtime_7_7.single-project.example.json), подробности — [runtime 7.7](./infra/orchestrator/DIAGNOSTIC_RUNTIME_7_7.md).

**Публикация — только GitHub-исходники, не сервер:** новая конфигурация представляет рекомендованные пути **для будущего owner-reviewed provisioning**, которых пока никто не подтвердил на VPS. Проектный реестр 7.5 и task SQLite v14 ещё не созданы/не подтверждены на Netcup, отсутствует реальный производитель `FAILED` событий в том же единственном TaskInbox-процессе. Нельзя брать это JSON как фактическую работающую конфигурацию и нельзя автоматически создавать `OwnerDecision`. User-side GitHub release workflows `prepare`, `transfer`, `activate` требуют отдельного ручного dispatch от `vl-ktk`; подключённый браузер для выполнения этого действия недоступен. **Netcup и Windows не изменены**, сервис не установлен; 7.7 **[ ] PARTIAL / DEPLOYMENT HOLD**. Последняя подтверждённая read-only серверная версия `0.3.11a0`, SHA `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; перед выпуском обязательно пересмотреть live SHA. Предыдущий GitHub source SHA для адресного отката: `78b8b59e3f45704913f3fdf122d1c7971c1f9f8e`. **Проверки текущей source-правки:** `28 unittest OK (1 skipped)` в 7.7-поднаборе; полный `813 unittest OK (2 skipped)`; `compileall`, `check_public_source.py`, `check_workflow_boundaries.py`, staged diff — PASS; wheel `ai_agent_engine-0.3.15a0-py3-none-any.whl` собран, SHA-256 `c48be3941237e9f65b2c1d667af8512cacf28ddeec34bc77fc491628714f7d6c`. Unix-socket E2E в данной среде не выполнен; GitHub Actions/Netcup runtime отдельно не подтверждены.

## Последнее решение — разрешён отдельный серверный обработчик и приватная диагностика

Владелец ответил «Давай» на явный вопрос о расширении 7.7 до отдельного серверного процесса и закрытой SQLite **без** автоматических GPT/Claude и платных API. Windows не изменять; изменение существующих секретов/прав доступа и обход штатных owner release workflows не разрешались.

**Подготовленные исходники `0.3.14a0`, НЕ server deployment:**
`ai_agent_engine/diagnostic_intake_service.py`, дополнительный Linux test coverage в `tests/test_project_diagnostic_adapter.py`, source-only `infra/systemd/ae-diagnostic-intake.service.template`, [протокол](./infra/orchestrator/DIAGNOSTIC_RUNTIME_7_7.md). Строгий лимит события 2048 bytes, `AF_UNIX` + peer UID, приватный сокет 0600 в 0700 каталоге, один запрос на соединение, без сети/моделей/shell/новых грантов. Требуется отдельная owner-approved конфигурация и проектный реестр, подготовленный task SQLite точной схемы v14 (без неявной миграции). Используется только уже опубликованный `TaskDiagnosticAdapter` с проверенной задачей, worker и Git baseline, HOLD на недостоверном сигнале, recovery без replay.

**Критическая граница:** это *приём подтверждённых событий*, **не** полный исполнитель задач. `SQLiteTaskStore` — строго единоличный писатель с `flock`; запуск sidecar против действующей очереди запрещён. На Netcup отсутствует доверенный постоянно работающий producer этих событий, отсутствуют проверенные рабочие owner/project bindings и отдельный owner-approved host unit. Поэтому шаблон службы **не установлен**, runtime SQLite на Netcup **не создавали**, производство не трогали. Активация требует проектной конфигурации и отдельной owner-controlled подготовки/переноса/активации релиза через ручные GitHub workflows. Версия на VPS по последней read-only проверке **`0.3.11a0` / `0e04af007375d82daf8f7d3b36c71abb0c784e0b`** (rollback SHA), проверить заново перед любой выкладкой. Статус **7.7 [ ] PARTIAL / HOST DEPLOYMENT HOLD**; 7.8 не начинать.

**Проверки подготовки:** `python -m unittest tests.test_project_diagnostics tests.test_project_diagnostic_adapter -q` — 27 test cases, 1 skipped (AF_UNIX bind sandbox EPERM), PASS; полный `python -m unittest discover -s tests -q` — **812 OK (2 skipped)**; `compileall`, public-source и workflow boundary scanners — PASS. Wheel `ai_agent_engine-0.3.14a0-py3-none-any.whl` построен и содержит оба ядра + intake; SHA-256 `4be0aadd265ee169fbfb392f31bfd22c8e48207ab9dd5059c2f4aad0abcb8153`. Реальный AF_UNIX socket E2E и Netcup live QA **не** проведены. Ни Windows, ни Netcup не меняли. Предыдущий GitHub HEAD для source rollback: `573c72b1202745f7d852c68a3ec9d3de384f7ec6`.

## Последний запрос владельца — начать подключение 7.7 к Netcup

Владелец после предыдущего ограничения ответил «Давай» на предложение перейти к подключению 7.7 на Netcup. Это разрешает **проверку и подготовку подключения 7.7**; Windows, новые расходы, секреты/права доступа и чужие данные по-прежнему вне задачи. Последующая live проверка **не** является выкладкой и не доказывает, что интеграция запущена.

**Новая read-only проверка сервера, 20.11.2026:** [GitHub Actions run 44698257792](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44698257792) — **PASS**, активны `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer`; `/opt/ai-agent-engine/current` → `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (установленный пакет `0.3.11a0`, зафиксированный rollback SHA). Запрос выпущен отдельным GitHub commit `f818f903d838391b9701f1662d93e5bc1a9016f2`; сам Netcup не менялся.

**Проверенные блокеры до любой активации:** в **точном источнике работающего релиза** нет `project_leader.py` (7.5), `project_diagnostics.py` (7.7) и `project_diagnostic_adapter.py`; `controller.py` — heartbeat/systemd, **не task execution/event loop**. Поэтому простая замена wheel `0.3.11a0` на текущий `0.3.13a0` не подключит диагностику к задачам. Нужно сначала реализовать и утвердить конкретный серверный task runner с проверенным owner/project binding, источниками FAILED-событий, отдельным приватным проектным ledger и восстановлением/QA; это новая runtime-инфраструктура и изменение жизненного цикла, а не существующий процесс, к которому можно подключиться. Кроме того, GitHub release preparation/transfer/activate требуют **ручного owner `workflow_dispatch`** и exact SHA/wheel/rollback для каждой стадии — не обходить.

**Действие после preflight:** live deployment **HOLD**, никаких изменений Windows, Netcup, systemd, SQLite/рабочих данных, SSH/правах доступа, подписках и секретах. Код `0.3.13a0` и 7.7 bridge уже опубликованы в GitHub (commits `c76d8ea` и `4732946`), offline проверки `807 OK (1 skipped)`, Linux CI и wheel PASS; Windows CI FAIL по старой ошибке и вне scope. **Перед продолжением:** согласовать отдельно запуск отсутствующего серверного task runner и допустимую схему owner/project-runtime данных, затем разработать и проверить полный release candidate на базе live source; прямо перед owner-controlled deploy сверить current SHA и подготовить rollback. Статус **7.7 [ ] PARTIAL / NETCUP RUNTIME BLOCKED**, не начинать 7.8 автоматически.

## Последнее указание владельца — действующие границы

**20.11.2026 владелец вновь выбрал вариант А подключения ядра 7.7 и прямо распорядился: Windows не изменять, Netcup не изменять без нового отдельного разрешения.** Для **этого задания** прежнее разрешение на Netcup из истории ниже не использовать. Серверный deployment, новые systemd процессы, новая runtime SQLite и live-вызовы запрещены до следующего явного согласия. Разрешённый результат сейчас — GitHub-исходники, документация и offline проверки. Нет оснований считать 7.7 полностью подключённой на сервере: **[ ] PARTIAL / LIVE HOLD**.

**Проверенная публикация до текущего уточнения:** GitHub `main` `c76d8ea48008ad673481ced2595ba2cbad5df0d3`, пакет исходников `0.3.13a0`: offline ядро и доверенный opt-in `TaskDiagnosticAdapter`, 807 unittest OK (1 skipped), Linux CI Python 3.11/3.12/3.13 и wheel PASS; Windows CI всё ещё FAIL из-за `fcntl` и отдельной существующей проверки, Windows не править. Нет изменений Netcup; известный по прежней read-only проверке релиз сервера `0e04af007375d82daf8f7d3b36c71abb0c784e0b` (не новый замер). Если требуется live завершение, сначала новое согласие и отдельная проверка текущего deployed SHA. Для отката GitHub текущего протокола использовать адресный `git revert` после сверки HEAD, без force-push.

## Текущее состояние — отдельное разрешение на Netcup получено

Владелец 20.11.2026 **разрешил адресные изменения существующего Netcup для подключения 7.7**. Прежние указания ниже «нет разрешения на Netcup» относятся к состоянию **до** нового согласия. Windows, новые расходы, секреты и права доступа, рабочие данные без дополнительного согласования остаются вне области изменений.

**Факт live-статуса 20.11.2026:** штатный GitOps read-only workflow [44696209219](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44696209219) **PASS**: `ae-controller.service`, `ae-backup.timer`, `ae-host-check.timer` активны; `/opt/ai-agent-engine/current` → `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Это зафиксированный **исходный серверный SHA для отката**, его необходимо повторно проверить непосредственно перед выкладкой. Источник этого SHA взят из GitHub для проверки; действующий `controller.py` обслуживает heartbeat/systemd и **не** запускает TaskInbox или GPT/Claude. Коммит `2210d0329f78f3ac9b35f1c575fbbeb0d4000f82` добавил исключительно GitOps status-request — без изменения Netcup.

**Подготовленная интеграция, исходники `0.3.13a0`:** `ai_agent_engine/project_diagnostic_adapter.py` — вызываемый только доверенным runtime bridge между durable `TaskInbox` и `ProjectDiagnosticsStore`: требует подтверждённый `FAILED` transition именно назначенного worker, реальный Git baseline назначенного workspace, совпадающий owner/project source-binding и выводит idempotency key из ID события, а не текста модели. Добавлены offline тесты `tests/test_project_diagnostic_adapter.py`. Нет автозапуска, моделей, новых grants, API, правок runtime SQLite и автоматического восстановления действий. **Мост ещё не подключён к выполняемому серверному task runner**: его нет в развёрнутом контроллере; серверный пакет **не заменён**, 7.7 **[ ] PARTIAL / LIVE NOT DEPLOYED**.

**Остаётся/блокер:** определить утверждённый host task runtime и отдельную допустимость его запуска и новой диагностической runtime SQLite (рабочие данные); подготовить host acceptance и rollback. Существующие owner-only GitHub release transfer/activation требуют **ручного `workflow_dispatch` от `vl-ktk`** и подписанного release intent — не обходить. Перед deployment сверить current SHA, взять исходник выложенной версии, проверить candidate и wheel/manifest, затем разрешённый запуск и read-only host приёмку. Windows и Netcup-сервисы не изменялись. GitHub rollback до кода адаптера: `main` `2210d0329f78f3ac9b35f1c575fbbeb0d4000f82`; после публикации использовать адресный revert feature-коммита без force-push.

**Реальные offline-проверки:** новый bridge + core: `22 OK`; полный `unittest discover`: `807 OK (1 skipped)`; `compileall`, `check_public_source.py`, `check_workflow_boundaries.py` — PASS. `pip wheel --no-deps --no-build-isolation` собрал `ai_agent_engine-0.3.13a0-py3-none-any.whl` (`sha256 0011302c173cfc7e8b4ef3ce8d40c35816866c121b3f842dcdfb9fabada11c48`), архив содержит оба 7.7-модуля. В исходной среде отсутствует `python -m build`, поэтому сборка выполнена доступным `pip wheel`. Никаких серверных интеграционных тестов GPT/Claude и live-приёмки не было.

## Текущая задача 7.7

**Новое решение владельца 20.11.2026 — вариант А прямого подключения диагностического ядра к работающему оркестратору Netcup.** Выбор режима одобрен, но **не дано отдельного разрешения изменять Netcup**: владелец одновременно потребовал не менять Netcup без такого разрешения и не менять Windows. Статус **7.7 [ ] PARTIAL / LIVE BLOCKED**; не считать выбор А выполненной выкладкой, не запускать VPS, внешние модели, миграции, диагностические сборщики, платные сервисы или live-тесты. Что осталось: явное разрешение на изменения Netcup; read-only сверка работающей версии и rollback перед работой, доверенный task/grant/source/QA adapter, безопасные интеграционные тесты, повторная проверка версии непосредственно перед разрешённой выкладкой и live-приёмка. Отдельные ресурсоёмкие функции требуют будущих замеров/разрешений. 7.8 не начинать автоматически.

**Публикация решения А:** только изменение архитектурного протокола, roadmap и этого HANDOFF в GitHub. Исходный `main` до записи — `fcfe3ea4757ba6095aa2948fd7dd9eb8699abf91` для точечного `git revert` после проверки HEAD. Код/версия пакета `0.3.12a0` и реальные системы не меняются. Предыдущее решение вопроса №10/В об offline ядре сохраняется.

**7.7 [ ] PARTIAL — архитектура №1–10/В утверждена Владиславом 20.11.2026; проверяемое Linux/offline ядро реализовано.** Реализованы `ai_agent_engine/project_diagnostics.py`, `tests/test_project_diagnostics.py` и пакет `0.3.12a0`: в доверенном `ProjectLeaderStore` только одобренные owner/project; отдельная private SQLite `diagnostics_7_7.sqlite3` (не центральная task DB), жёсткая binding-карта Git repo ↔ project, повторно проверенный Git baseline/result/dirty SHA 6.13, bounded sanitized failure/immutable occurrence/группировка fingerprint, history/audit, idempotency, максимум три зарезервированные до эффекта попытки, QA callbacks с recheck и требованием фактического изменения версии, `HOLD` после неопределённого crash/recovery без replay. Подробные логи/секреты/неавторизованные команды не выполнять и не собирать. **Проверки: 17 новых offline тестов PASS, полный unittest: 802 OK (1 skipped), compileall PASS, source/CI boundary scanners PASS, wheel `0.3.12a0` собран и содержит модуль.** Реальная семантическая оценка гипотез, независимая идентичность QA-исполнителя, живые task/grant/process gates, приём из GPT/Claude, архивные бюджеты/TTL, очистка и серверная приёмка ещё **не реализованы/не разрешены**; не объявлять 7.7 полностью закрытым, 7.8 не начинать без отдельной команды. [Протокол](./infra/orchestrator/PROJECT_DIAGNOSTICS_7_7.md).

**Публикация offline ядра 7.7 №10:** код, тесты, дорожная карта и протокол в GitHub `main`; предыдущий SHA для адресного отката до публикации `a9406880cdb4807ee39ab1016cd264f140077629` (только `git revert` после проверки HEAD; без force-push). Новая версия Python-пакета `0.3.12a0`, исключительно исходники без deployment. **Windows и Netcup не менять:** ни запусков, ни live-проверок, ни расходов, ни правок workflows. Следующий шаг — отдельное согласование живой интеграции и замеров после приёмки offline ядра.

**CI GitHub после публикации [f8f33fe](https://github.com/vl-ktk/ai-agent-engine/commit/f8f33fe0a8b3a166c11ce3c894a22e89cb705bd6):** [run 44693742817](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44693742817) — Ubuntu Python 3.11/3.12/3.13 **PASS**, Build and exercise isolated wheel **PASS**; Windows Python 3.12 **FAIL** (в логе `ModuleNotFoundError: fcntl`, всего 30 import errors и 1 failure), поэтому общий CI **не зелёный**. Windows не исправлять и workflow не менять без отдельного указания владельца. Для отката реализации требуется проверка HEAD и адресный revert feature-коммита `f8f33fe0a8b3a166c11ce3c894a22e89cb705bd6`; предыдущее состояние исходников `a9406880cdb4807ee39ab1016cd264f140077629`.

## Предыдущий выполненный этап 7.6

## Текущая задача

**7.6 [x] в согласованной offline-границе №10 / В.** Все архитектурные вопросы №1–10: выбор **В**; детали — `infra/orchestrator/PROJECT_LEADER_7_6.md`. Реализован доверенный `ProjectMemoryStore` (`ai_agent_engine/project_memory.py`) поверх approved 7.5 project workspace: проектная SQLite v2 с атомарной миграцией v1, значимые append-only события с provenance и проверяемым статусом, idempotency, supersession, краткая сводка с CAS `expected_revision`/историей/безопасным восстановлением, bounded scoped SQLite search и выдача маркированного недоверенного JSON-контекста при обязательном настоящем счётчике токенов. Явные секреты отбрасываются при записи, некоторые явные prompt injections дают audit/HOLD. Не добавлялись полномочия owner, specialist/LLM, grants или доступ к чужой SQLite. **Границы безопасности:** доверенный вызывающий слой отвечает за настоящую проверку scope/внешнего источника; `verified` и SHA сами по себе не являются внешней аттестацией; эвристика injection/secret не исчерпывающая, свободный текст семантически не верифицирован. **OPEN / DEFERRED** без измерений/разрешений: FTS5/embeddings, semantic rerank, фоновые/пакетные индексаторы, owner-wide каталог уроков, живые модели, сетевой UI/auth, производственные квоты/TTL и интеграция backup. Только code/offline, не deploy.

**Windows и Netcup:** владелец прямо запретил их изменения. Workflow Windows не исправляли, прежняя Windows CI failure Linux-only `fcntl` остаётся; новые live-проверки не проводили. Нет изменений Netcup, рабочих данных, секретов, платных сервисов и прав доступа.

**Проверки:** `tests/test_project_memory.py` — **23 PASS**; тесты 7.5 — 19 PASS; весь проект — **785 unittest OK (1 skipped)**; `compileall`, source/workflow checks и wheel — результаты дополнительно ниже/в итоговом отчёте. Исходник для новой реализации: публичный GitHub `main` `05959feab4171b8a5cb6bb1198ced997a0dd057a` (точный id до изменений для отката). Выложенная source revision — новый commit `main` по проверке публикации; Python distribution остаётся `0.3.11a0`. Откат исходников: адресный `git revert` коммита 7.6 после перепроверки HEAD, **без force-push**. Netcup-откат не требуется. Следующий 7.7 запускать только по отдельной команде владельца.

## Предыдущий выполненный этап 7.5

**7.5 [x] в выбранной владельцем границе №11 / А, offline.** Вопросы №1–10: архитектура согласована (изолированные project-scoped папки/SQLite, однократное создание после owner approval, управленческие материалы без копии исходников, scoped права/гранты, безопасность параллельной работы, восстановление, резервные копии, слои хранения, lifecycle). Точные решения и оговорки: `infra/orchestrator/PROJECT_LEADER_7_5.md`. №11 / А разрешает сейчас только фундамент 7.5; согласование архитектуры остальных возможностей **не означает**, что они реализованы.

### Что реализовано в исходнике

- `ai_agent_engine/project_leader.py`: инертная scoped-заявка `draft_project` с SHA-256; точная проверка аутентифицированного вызывающим кодом `OwnerDecision`; реестр одобрений в собственной приватной `project-leaders.sqlite3`. Идемпотентное создание после одобрения, устойчивость к прерыванию состояния `provisioning` и fail-closed на исчезнувшей/чужой активной БД.
- Раздельные `<projects_root>/<owner_id>/<project_id>/leader.sqlite3` и `documents/`, каталоги 0700, файлы 0600, owner/project scope и проверка symlink, владельца/режима/идентичности. Общая task SQLite и очередь не изменены; постоянная копия кода не создаётся.
- Минимальный `management_refs` с типизированными ссылками на план/задачи/решения/QA/ошибки/checkpoints/историю/контекст/исходник. Только доверенный локальный store; `verified` фиксирует заявленную отметку и checksum, но **не удостоверяет** внешний источник самостоятельно.
- `tests/test_project_leader.py`: 19 offline-тестов на одобрения, повтор, параллельность, изоляцию, отказ при повреждениях/симлинках и восстановление provisioning. Совместимость с текущей task SQLite проверяется отдельно.

### Проведённые проверки

- `python -m unittest discover -s tests -p test_project_leader.py -q` — **19 PASS**.
- `python -m unittest discover -s tests -q` — **762 tests OK, 1 skipped** (полный offline-регресс после финальной реализации).
- `python -m compileall -q ai_agent_engine`, `python scripts/check_public_source.py`, `python scripts/check_workflow_boundaries.py` — **PASS**.
- `python -m pip wheel --no-build-isolation --no-deps .` — **PASS**, пакет `ai_agent_engine-0.3.11a0-py3-none-any.whl` (version пакета не изменяли, это только новая исходная ревизия 7.5). Живых E2E/Netcup проверок не было.

### Границы и следующее

**Не включено:** HTTP/UI/достоверная идентификация владельца в сетевом интерфейсе, живые модели, запись специалистов, сквозные runtime grants, полноценная память 7.6, CAS/merge документов, восстановление задач, backup/restore, автоочистка, PAUSED/ARCHIVED. Без новых owner-approved квот и полных интеграционных тестов эти функции не активировать. **Netcup не трогали** — изменения только в GitHub-исходнике; live/deploy проверки не выполнялись.

**Следующий плановый пункт:** 7.6 после отдельной команды владельца, начиная с чтения этого HANDOFF и проверки актуального `main`. Прежний HEAD до 7.5: `53d64eae7cafcd66a76eb13b681822afd8bc5824`; для отката исходников использовать адресный `git revert` нового коммита 7.5 после сверки актуальной ветки, не force-push. Netcup откат не требуется, потому что выкладки не было.

## Предыдущий выполненный этап 7.4

## Задача и решение владельца

Пункт **7.4 [x] в согласованной offline-границе №9 / А**: owner-only переназначение специалистов после полной проверки старого process-group, новой специализации, grants, checkpoint и точного SHA/TTL согласия. Все архитектурные решения №1–8 записаны в `infra/orchestrator/MAIN_ORCHESTRATOR_7_4.md`; дорожная карта обновлена. Кризисный узкоспециализированный вызов из отдельного `CRISIS_SPECIALIST_ESCALATION_POLICY.md` **не является** переназначением 7.4.

## Что сделано в GitHub-исходнике

- `ai_agent_engine/main_reassignment.py`: предложение и owner-карточка, согласование `OwnerDecision`, immutable identity `task_id`+`attempt_id`, чекпоинты SHA с verified/unverified и независимой QA-границей, новый attempt после FAILED/CANCELLED/TIMED_OUT только с `EffectClearance`, запрет на SUCCEEDED, scoped history, отказ при истечении/устаревании approval и повторная проверка перед `ready`.
- `ai_agent_engine/task_storage.py`: приватная схема SQLite v14 и миграции старых v1–v13, таблицы proposal, attempts, current, artifacts и событий. Изменение **только** приватного формата при открытии будущей версии; чужие БД не изменять.
- `ai_agent_engine/task_api.py`, `task_control.py`, `task_permissions.py`: блокировка повторного запуска/смены старого `TaskState` и старых действий после переназначения; per-task barrier предотвращает гонку между owner transfer и чувствительным callback.
- `observe_unavailable` принимает доверенную, утверждаемую отдельно политику приоритетов с конечными сроками/числом опросов и **только советует** `wait` или `suggest_alternative`; сам не меняет агента, не выдаёт права и не запускает модель. Предложение нового агента всегда требует нового owner approval.
- `tests/test_main_reassignment.py` плюс обновлённые ожидания private schema v14 в миграционных тестах. Fake-процессы, негативные grants/hold/scope/TTL/replay/checkpoint/priority и callback-race проверяются offline.

## Граница результата

**Ничего на Netcup не выкладывали и не меняли.** Реальные GPT/Codex/Claude Code, подписочная авторизация, рабочая панель с кнопками и production task-runner этим этапом **не активированы**. Метод `activate_transfer` записывает только `ready` (не процесс). Отсутствуют утверждённые числовые wait/queue-пороги и окончательная owner-approved policy версии 7.11–7.12; тестовые значения не являются рабочими настройками.

## Проверки и версионность

- Проверка модуля 7.4: **21 unittest PASS**; полный прогон после последних правок и wheel/compileall — см. журнал текущей реализации/коммит GitHub.
- Начальный исходник `main` для реализации: `34b856690694b6923e33fa2ab2cda328717d3775`; исходный tree `88d248dd667c1646231821218994ef67a5e85e4d`.
- Netcup **не проверялся и не менялся** в этой задаче. Последний ранее зафиксированный в проекте выпуск: `0.3.11a0`, release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`; это не свежая диагностика сервера. Для source rollback использовать адресный `git revert` коммита 7.4 после проверки актуальной ветки, **без force-push**. Netcup rollback не нужен, потому что выкладки не было.

## Следующее

Перейти к обсуждению следующего архитектурного пункта по очереди дорожной карты. Перед реальным включением переназначения понадобится trusted owner-authenticated UI/adapter, отдельная execution integration нового `attempt_id`, проверка подписок/сессий, approval конкретных приоритетных числовых лимитов, затем отдельные live/E2E и решение владельца о production deployment. Не считать текущий offline PASS доказательством работы моделей на сервере.
