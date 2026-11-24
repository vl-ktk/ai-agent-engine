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
