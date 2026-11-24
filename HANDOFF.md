# 24.11.2026 — 2.12: combined source merged, guarded auth activation prepared

PR #213 merged 79f25e2cf27f9d128ef4766839d9d54f83bc190c, exact candidate f9764739b5a5c5020e4a6da7021b7cee5f413127; [CI #45466545886](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45466545886) three Linux versions/wheel PASS, 2136 tests OK (62 skipped), mandatory SDK/HTTP 46 OK. Windows 4 failures/71 errors, same counts as previous main. Between candidate and merge main changed only documentation. Explicit trusted peer graph, optional separate existing owner connector, multiple registered route pins retained.

New reviewed-candidate script ops/admin-scripts/stage2_12_activate_mailbox_auth.py, local synthetic activation/rollback 4/4 PASS, compileall PASS. It uses existing pinned admin helpers, checks exact current core/addon and unit shape, idle, backups; switches only addon + unit arguments, keeps existing owner token, verifies anonymous/wrong token 401 and local owner/gpt1/gpt2 roles with real SDK probe, no messages sent/read from inbox, rejects cross-role. Restores old addon/unit on failure; DB never reverted. No new tunnel setup or ordinary-chat identity/wake claims. Actual systemd/Netcup/SDK probe in script untested live. Full new source CI required before admin request; do not trigger until pass. Keys already exist, no rotation. User authorization for key/auth changes already given. Old deployed core 0e04af007375d82daf8f7d3b36c71abb0c784e0b, addon 582532f588e6d29dc087bbc30182fe59de70aa66. MCP last status IDLE. Next: verify candidate CI, then source-pinned auth activation only, preserving owner connection. 2.12 PARTIAL, no next item until readiness confirmed. Source rollback 79f25e2cf27f9d128ef4766839d9d54f83bc190c; no runtime change in this turn.

---

# 24.11.2026 — 2.12: reconciliation candidate submitted to CI

PR [#213](https://github.com/vl-ktk/ai-agent-engine/pull/213) reconciled on branch codex/stage-2-12-provision-approved-mailboxes, candidate f9764739b5a5c5020e4a6da7021b7cee5f413127, merge parents original Codex 8e864db54fb0dff1f8a01f534bebdebf0b94dfda and main 0590ff5305aa431f7b3a8f7fe3927a173295d8d1. Verified branch ref and direct PR head/base, mergeable=true. Current combined [CI #45466545886](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45466545886) queued, not yet accepted. No new tests claimed on candidate. First merge attempt rejected by GitHub 422 Tree SHA does not exist; retried with verified actual base tree SHA, then verified both parents and exact 8-file scope. Candidate preserves arbitrary trusted roster, explicit peer graph rather than implicit full mesh, optional distinct legacy owner connector with no fallback, multiple private route pins, previous SDK/HTTP checks adapted. Main source runtime and live auth not changed. Existing owner connector remains accessible. Two initial keys already created (see receipt below), do not regenerate.

Next in 2.12: check combined Linux/wheel/SDK CI and Windows known failures, recheck PR head/current main before merging, then approved guarded auth activation with existing owner connection preserved and rollback. Credential provision and live auth are distinct. No evidence of ordinary-chat wake yet. Do not begin 2.13. Candidate rollback: keep main 0590ff5305aa431f7b3a8f7fe3927a173295d8d1, original branch head 8e864db54fb0dff1f8a01f534bebdebf0b94dfda. Runtime remains previous core/addon; no rollback necessary. Current source and live evidence in prior entry below.

---

# 24.11.2026 — 2.12: private bootstrap credentials provisioned, auth inactive

Owner admin [#45463647114](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45463647114) COMPLETED SUCCESS, request a2b5424c66bd26d9bb6ea8f950b82cf6c21fa1fa, reviewed source b0a0d70213c90f956fbaf01f156a82cd067ce09f. Реальный SSH job receipt: private_pair_created=true, private_pair_valid=true, credential_values_exported=false, runtime_auth_activated=false, service_changed=false, sqlite_changed=false, core_unchanged=true, addon_unchanged=true. Linux gate 2129 tests OK (61 skipped), script digest verified. Ключи GPT1/GPT2 созданы только в приватном server file; не повторять provision и не вращать их. Владелец уже разрешил создание и настройку авторизации. MCP после проверки IDLE. Core 0e04af007375d82daf8f7d3b36c71abb0c784e0b, addon 582532f588e6d29dc087bbc30182fe59de70aa66. Runtime auth не включён, rollback не выполнялся.

Следующее в 2.12: согласовать конфликтующий PR #213 с текущим multi-agent main. Переиспользовать tested explicit peer graph и сохранение старого owner connector; сохранить general route roster. Проверить candidate в CI до активации. Прежний UI не имеет custom bearer field; потребуется штатная настройка уже созданных bootstrap tunnel connections, без экспорта ключей и обхода личного consent. Затем подтвердить действительную mailbox identity и допустимый ordinary-chat activation path. 2.12 остаётся PARTIAL. На 2.13 не переходить.

---

# 24.11.2026 — 2.12; owner approval received, inactive credential provisioning

Владелец явно ответил «Даю все разрешения» на конкретный запрос создания ключей агентов и настройки их авторизации. Разрешение относится к текущему 2.12, включая два первоначальных gpt1/gpt2 credentials и подключение; повторно это же согласие не запрашивать. Не считать его разрешением на обход provider consent или произвольные unrelated changes.

Фактический CI main 2454eb0fb492a647ea306b0fa0f3c9b324b414b9: [#45461389949](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45461389949), три Linux job и wheel PASS, обязательные SDK/HTTP 45 tests OK, включая third-agent real HTTP synthetic. Windows job FAIL. Предыдущий вывод об отсутствии CI был следствием PR-only connector wrapper, исправлен прямым read-only GitHub Actions lookup.

Обнаружен ранее открытый [PR #213](https://github.com/vl-ktk/ai-agent-engine/pull/213) head 8e864db54fb0dff1f8a01f534bebdebf0b94dfda, base 8516cf9, mergeable=false после наших изменений main. Его Linux/mandatory wheel PASS [#45460129915](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45460129915), 2130 tests OK (60 skipped) на Python 3.12, Windows FAIL. В PR описаны два созданных tunnel resources и отсутствие bearer/header поля в форме Create MCP Connection; это свидетельство Codex, не новый live UI probe. Его новая peer graph/preserve-owner composition конфликтует с текущим main; весь PR не merged и не закрыт. Чтобы не менять auth или scope преждевременно, взяты только два проверенных независимых файла скрипта provisioning и тестов, с точным совпадением Git blobs. В текущем заходе локально 6/6 POSIX tests PASS, compileall PASS, script SHA256 8becc94580795a5dade5714aefe946630c20662c818ac657d9c64974d706a093. Скрипт создаёт только private 0600 inactive pair на Netcup, не меняет service/config/SQLite, не вращает существующие ключи; baseline core/addon pin, compare_main, safe no-replace creation. Никакие реальные credentials не экспортировать.

Следующий шаг: штатный reviewed owner admin request, только этот script, ожидаемая core 0e04af007375d82daf8f7d3b36c71abb0c784e0b, addon 582532f588e6d29dc087bbc30182fe59de70aa66. Latest MCP IDLE. Не считать request commit выполненным provisioning до реального workflow receipt. Существующий owner connector оставить. Не выкладывать диспетчер или менять live auth в этой операции; PR #213 reconcile и подтверждение ordinary-chat activation path остаются. Пункт 2.12 [ ] PARTIAL, остальные по плану. Source rollback 2454eb0fb492a647ea306b0fa0f3c9b324b414b9; live rollback не требуется, пока auth не включён.

---

# 24.11.2026 — 2.12 PARTIAL; multi-agent source candidate

Владелец поручил убрать двухагентное ограничение до live opt-in. Изменены mailbox_http_binding.py (произвольный approved credential roster), browser_runtime.py (trusted roster -> fixed principal, peer set; legacy shared default совместим), chatgpt_web_route_host.py (тот же утверждённый roster, повторяемые private pin files через CLI). Два агента — пилот, не верхняя граница opt-in. Не меняли production secrets/config/permissions, никаких Send/create/ACK. Выбор: full-mesh только среди одобренных IDs текущего owner/project, с прежними проверками; finer permissions позже. Динамическая конфигурация применяется при штатном restart; автоматическое provision/hot reload ещё нет. private_file 64 KiB сохранён. Тесты 128 credential routes не являются нагрузочным тестом реальных чатов.

Проверено в /tmp/aie-multi: 5/5 новых portable unittest (реальный ASGI router, 128 synthetic keys, изоляция, mock MCP factory + Starlette lifespan), compileall этих двух файлов. Полный git checkout невозможен DNS github.com; mcp SDK отсутствует. Добавлены новые SDK test и HTTP third-agent test, но они НЕ запускались здесь. Изменения browser_runtime/route_host и полный CI требуют проверки; candidate не выдавать за принятый release. Перед promotion проверить CI, текущий main и реальную live версию. Source baseline 8516cf90fe4a492d491fc28369246b0a8db34985; действующий runtime остаётся core/addon из последней проверки Codex ниже.

Следующий строго 2.12: получить полный CI PASS на Linux/SDK/HTTP, затем отдельное решение владельца о production credentials/connector auth и rollout по согласованной процедуре (не считать поручение масштабирования разрешением изменения секретов/прав). Проверить допустимый wake и реальные agent bindings. Не начинать 2.13 до закрытия/согласованной отсрочки. [Процедура](./docs/STAGE2_12_MAILBOX_TRANSPORT.md). История прежнего HANDOFF сохранена ниже, её двухагентный pilot не является архитектурным пределом.

---

# 24.11.2026 — текущий только 2.12; live credential opt-in не включён

**Новый результат:** PR #211 merged `baec6239d92264dbc7805b03bcdabadf56d196ba`: credential-selected MCP transport и явный CLI `--mailbox-credentials-file`. Два approved private credentials выбирают разные fixed principals независимо от path/query/tool args/meta; один runtime/SQLite writer/browser gate, оба lifespans; 401 при неверном/дублированном auth. Default startup прежний; opt-in не имеет shared-owner fallback. Source не создаёт ключи. PR #212 merged `8ba4f036e971cc6f991fe6095e2058b149469be6`: только private tunnel config shape в inventory.

**Проверки:** [#45454064283](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45454064283) 3 Linux versions/wheel PASS; 2116 OK (59 skipped), mandatory SDK/HTTP 44 OK. Настоящий CLI subprocess с двумя credential clients подтвердил фиксированные роли, отказ чужому mailbox и общему owner token, scoped send/receive через один writer; это synthetic test, не обычные ChatGPT чаты. Локально 13 portable/router/inventory tests PASS; optional Linux HTTP на Windows skipped; scans/diff PASS. Windows CI прежний POSIX FAIL.

**Свежий Netcup:** [owner admin #45455144762](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45455144762) SUCCESS; request `d93b92c174ee92dea14dbecff98ab521ccf8eb6e`, parent/source `f3b6e8c300a7a22308fc993f651cc5d4abec91e1`, script digest `d4a2b63d949b6b804f67b232ff82d8f1f51b97b9c68eea154b467aba6dcb3671`. Gate 2117 tests OK (59 skipped). Live core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, PID=73238, active/config scope matches. Tunnel private YAML shape readable, one known main channel, static owner Authorization reference. Referenced credential не читали, values не экспортировали. Нового runtime/credential/config/ACL/service restart/Send/ACK/create не было. Последний Cloud MCP status IDLE.

**Следующий шаг строго 2.12:** получить узкое отдельное решение владельца на создание двух агентских credentials и authentication двух MCP connector подключений. [Конкретная процедура, проверка и rollback](./docs/STAGE2_12_MAILBOX_TRANSPORT.md) подготовлены; это reviewable результат, а не обещание/выполненная выкладка. Не запрашивать заново общее разрешение WEB-18. Именно изменение секретов/доступа выделено AGENTS.md в отдельное согласие; личный платформенный consent не автоматизировать. До решения не provision-ить ключи и не менять live auth.

Официальные docs **v0.0.21** подтверждают, что connector-forwarded Authorization перекрывает static extra_headers. Поэтому действующий туннель не объявлять принципиальным blocker: отдельные connector credentials имеют документированный путь; фактический header forwarding и binary version проверяются перед активацией. Это ещё не live credential-bound ordinary-chat identity и не unattended wake. Mailbox credential authority не provider-signed conversation attestation. После разрешённого opt-in проверить только status/own inbox и чужой-role refusal; activation path остаётся предметом 2.12. На 2.13/3.1 и другие пункты не переходить.

Source rollback: revert #212/#211; runtime прежний, production rollback не выполнялся. Локальный ssh-keyscan exit=1 из-за unsupported KEX sntrup761x25519-sha512@openssh.com — не отказ Netcup и не повод менять host keys/SSH. Штатный admin SSH прошёл.

Рабочая копия ../ai-agent-engine-stage-2-12, ветка codex/stage-2-12-tunnel-shape; перед продолжением fetch main. Исходная workspace с чужими message-event changes не тронута.

---

# Продолжение 24.11.2026 — только 2.12

**Source:** PR #209 merged `91a49446d95cb301e80b2c96771d02d9f0081446`, PR #210 merged `367f699f3b12af7ceeac07c74c6ccb79efbeb34a`. Фабрика runtime теперь умеет доверенную host-only single-agent mailbox binding, переиспользуя имеющиеся registrar/TaskInbox writer; default/CLI остаются shared. Binding не выводится из tool arguments или openai/session. Новый status mailbox_binding честно указывает conversation_attested=false. Никакие secrets/права/credentials не менялись.

**Проверки:** [CI #45452342172](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45452342172), Linux Python 3.11/3.12/3.13 и wheel PASS; 2109 unittest OK (58 optional skips). Mandatory SDK/HTTP job: 43 tests OK с реальным SDK и реальным loopback subprocess; отсутствие credentials/неверный bearer → 401, authenticated owner → только gpt2, чужой agent_id → MESSAGE_ROLE_DENIED, metadata spoofing не меняет binding. 4 новых SDK и 1 HTTP тест. Windows legacy FAIL, не объявлять весь CI зелёным. Локально Windows SDK tests skipped; diff check PASS.

**Live:** новый binding НЕ установлен/не включён на Netcup; addon остаётся 582532f. Последний actual MCP status IDLE, session_hint present=true/authenticated=false/can_wake_chat=false. Эти false-флаги статические для metadata, не send readiness probe. Ключи, runtime, config, OAuth/права, исходные вкладки/черновики не тронуты; Send/ACK/create/retry не выполнялись. Rollback source — revert #210/#209; runtime rollback не понадобился.

**Следующий шаг в том же 2.12:** определить конкретную trusted transport composition, которая фиксирует один principal независимо от caller arguments; internal factory alone не является conversation attestation. Затем проверить допустимый actual activation path ordinary ChatGPT. Официальные MCP Events проверены: documented availability Work/Cloud desktop/Dots, поэтому не использовать как подмену ordinary chats. Sampling в общей MCP spec не является доказательством поддержки ChatGPT. Детальные доказательства/ссылки — [readiness](./docs/LIVE_CHANNEL_READINESS_2_12.md). Не переходить к другим пунктам и не ставить [x] по synthetic evidence. Без разрешения не менять production credentials/ACL, личный OAuth consent не автоматизировать.

Оригинальная рабочая копия с чужими message-event changes сохранена. Отдельная рабочая копия ../ai-agent-engine-stage-2-12 сейчас на codex/stage-2-12-host-binding; перед продолжением fetch main. Ни 2.13, ни 3.1 не начинались.

---

# HANDOFF — 24.11.2026 — текущий 2.12 PARTIAL

## Live результат 2.12

PR #206/#207/#208 merged; последний source `fb3a3998a2c1003cecddf32525300fea94db4428`, live request `e3fa6f125e30d0d25e1b66f670c4b32bf2bc56cc`. [Admin #45450224979](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45450224979) SUCCESS: **2104 tests OK (53 skipped)**. [Source CI #45449768471](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45449768471): Python Linux 3.11/3.12/3.13, wheel PASS; Windows прежние POSIX failures. 29 локальных focused tests PASS. Исправлены два фактических false negatives: дублирующиеся views одного pinned Project и единственный generic editor. Readiness может использовать одну структурно готовую Project view, но по-прежнему требует единственную точную chat-вкладку; bind/rotation default uniqueness не изменена.

**Свежий host probe:** gpt1 revision=1 route_editor=OBSERVED draft_text=EMPTY_TEXT; gpt2 то же. Один context, по одной exact chat-вкладке, два Project views, по одному generic editor, recognized selector count=0. shape.project_ui_ready=false означает старый предикат unique Project view, а не отсутствие готовых Project views. EMPTY_TEXT подтверждает только отсутствие текста на момент проверки, не отсутствие вложений/сохранённых черновиков. Ничего не отправлялось и не очищалось; старый uncertain create не повторяли. SQLite mode=ro/query_only, changes=0. Исходные вкладки не закрывались, не перемещались и не менялись. Последний MCP status IDLE, authenticated=false/can_wake_chat=false.

Core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66` были pinned при всех probes и не менялись. Новые capture/readiness модули выполнены только в ephemeral ae-runtime child с тем же browser flock; production runtime source не обновлялся. Базовые installed module SHA проверялись до загрузки reviewed code. Штатный admin канал работает; запросы source-pinned, single-parent commit с одним JSON. Нельзя считать merge source установкой daemon.

**Исправление прошлой интерпретации CDP:** web18_persistent_chromium.installed_cdp() строки 170–172 сразу возвращает false при неактивном конкретном unit, до проверки сокета. Поэтому старые cdploopback=false/chatgpt_tab=false не доказывали недоступность действующего endpoint. Реальный host probe успешно подключился к configured CDP.

## Продолжение строго 2.12

Владелец прямо уточнил: **не переходить к другим пунктам**, продолжать решать 2.12. Предыдущая отсрочка отменена. 3.1 не начинался, документация/код по нему не создавались.

Остаток: текущий MCP выбирает host-authorized mailbox по agent_id и не удостоверяет разговор; новые correlated signatures не видны; поддерживаемый unattended wake обычного чата пока не установлен. Это факты текущего интерфейса, не доказательство невозможности решения. Продолжать анализ реализации MCP session binding и доступных поддерживаемых способов активации, сохраняя обычные ChatGPT чаты и send-only архитектуру. Не подменять интерфейс платным API/Work/Codex, не использовать legacy read/complete и не обходить login/2FA/consent или ограничения. Сообщение владельца об отдельном разрешении OpenAI учтено; оригинал/условия независимо не подтверждены.

Rollback source: revert PR #208, #207, #206 по необходимости; рабочая БД не откатывается. Runtime rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34` сохранён исторически, не применялся. Исходная рабочая копия с чужими незакоммиченными message-event изменениями не тронута. Рабочая копия текущего source: ../ai-agent-engine-stage-2-12, ветка codex/stage-2-12-editor-compat; перед продолжением fetch main.

[Предыдущий HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/c56d9bc3771bd806d0b29a1eb703d8a4e462dfed/HANDOFF.md).

## Уточнение диагностики identity/wake (24.11.2026)

Проверен create_owner_runtime_mcp в browser_runtime.py: значения session_hint.authenticated=false/can_wake_chat=false **заданы константами**, а не получены от live send driver. Они описывают ограничения metadata hint и не являются тестом отказа канала. Официальный [Plugins Reference](https://developers.openai.com/plugins/reference) описывает openai/session как анонимизированный идентификатор разговора для корреляции. Это не документированный адрес удалённого запуска разговора и не замена аутентификации. [Terms of Use](https://openai.com/policies/row-terms-of-use/) отдельно запрещают автоматическое извлечение данных/Output и обход ограничений; отсутствие общего запрета ввода не считать независимым разрешением данной unattended схемы. Применимость региональной редакции нужно учитывать; ROW-страница отдельно ссылается на EEA/UK/Swiss terms.

Точный оставшийся технический разрыв: live addon 582532f обслуживает общий owner connector с выбираемыми gpt1/gpt2 mailboxes. Source agent_message_mcp уже поддерживает single-agent bound_agent_id и correlated ACK, но create_owner_runtime_mcp регистрирует оба principal без bound_agent_id. Следовательно невидимые новые сигнатуры ожидаемы для старого установленного source, это не доказанный дефект кэша и не неисправность CDP. Сначала оценить штатную host-side привязку authenticated owner session к одному principal; не принимать произвольное model-supplied agent_id или metadata сами по себе за доказательство. Любое решение должно сохранить существующую архитектуру и быть проверено offline/SDK до изменения live auth. Новые credentials/права/личный OAuth consent не считать уже автоматически изменёнными или выданными.

В рамках 2.12 продолжить проверку готовности и допустимых способов активации. Полную рабочую correlated интеграцию не выдавать за готовую до будущих живых receipts. На другие пункты **не переходить**; это последнее прямое указание владельца. Текущая задача и галочка 2.12 остаются открыты.
