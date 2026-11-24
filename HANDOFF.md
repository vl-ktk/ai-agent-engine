# 24.11.2026 — только 2.12; много logical агентов, approved bootstrap

**Последнее указание владельца:** будет много разных AI-агентов. Credential transport обобщён: provider-neutral agent_id, отдельный trusted peer graph, без hardcoded максимума в два агента и без implicit all-to-all. Один runtime/SQLite writer; logical apps не являются отдельными OS-процессами. gpt1/gpt2 остаются только начальными совместимыми профилями. Добавлен явный opt-in сохранения существующего owner connector по отдельному credential; strict mode без этого флага прежний. Это работа по identity readiness внутри 2.12, не начало 3.x/другого подпункта.

**Разрешение уже получено:** владелец ответил «Да» на конкретный запрос создания двух начальных агентских credentials и настройки двух MCP connections. Не повторять этот запрос. Подготовлен source-pinned admin script: атомарно создаёт private 0600 pair, при повторе сохраняет валидный файл, не экспортирует значения, не меняет services/config/SQLite и не включает auth. Live provision ещё НЕ выполнялся.

**Фактический UI результат:** Create MCP Connection даёт OAuth/None/OAuth-or-None, URL/Tunnel, без bearer/API-key/custom-header поля. Первоначальный план manual bearer в connector через эту форму неприменим. Через authenticated Platform UI в прежней Personal org/workspace созданы GPT1 tunnel resource `tunnel_6b05d4bbbf448191a66048765d18a33c` и GPT2 `tunnel_6b05d4d5e1dc81919686c4b1cbc6ceb3`; success наблюдался. Tunnel clients не запускались, новые ChatGPT connections не созданы. Прежний tunnel/connector сохранён. Это два transport-specific bootstrap-профиля, не инфраструктура «по tunnel на любого будущего агента»; общий logical registry не зависит от tunnel. Нового сервера, inference API, покупки или изменений key/ACL не было.

**Локальная проверка:** compileall PASS; 22 focused tests OK (10 Windows skips: 4 Linux HTTP, 6 POSIX provisioning), 12 реально выполнены. Среди них credential selection из 256 logical IDs с подложными path/query, sparse peer graph и отрицательные scope проверки. Новая real HTTP/SDK матрица проверяет planner/claude.review/local:qwen на одном daemon и сохранённый owner route; на Windows skipped, обязательный Linux CI ещё требуется. Public-source/workflow scans и diff check PASS до финального doc update. Не выдавать число logical routes за production нагрузочный тест.

**Продолжение строго 2.12:** проверить Linux CI, merge source, выполнить reviewed admin provision без экспорта ключей. Далее подготовить guarded addon upgrade с idle/backup/rollback и явным сохранением прежнего owner connector; static Authorization private files для двух новых tunnel profiles, существующий runtime key сначала штатно проверить, не расширять ACL. Личный login/2FA/consent не автоматизировать. Обычный chat wake и live credential-bound MCP ещё не доказаны; 2.12 [ ] PARTIAL, остальные пункты не начинать. [Процедура](./docs/STAGE2_12_MAILBOX_TRANSPORT.md).

Последняя проверенная live база: core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`; в этом изменении runtime не обновлялся. Source baseline/rollback `8516cf90fe4a492d491fc28369246b0a8db34985`, runtime rollback не понадобился. Ветка `codex/stage-2-12-provision-approved-mailboxes` в отдельной рабочей копии ../ai-agent-engine-stage-2-12; исходная dirty workspace не тронута. Ни Send/ACK/create chat, ни изменение registered routes/черновиков не выполнялись.

---

# Предыдущий результат — live credential opt-in не включён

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
