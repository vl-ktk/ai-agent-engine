# 2.12 — конкретная схема credential-bound transport

Только текущий пункт 2.12. Владелец ответил «Да» на конкретный запрос создания двух начальных агентских credentials и настройки двух MCP connections. Это разрешение уже дано; повторно его не запрашивать. Live credential provisioning и активация ещё не выполнены. Runtime по умолчанию остаётся shared-owner.

## Целевая схема

Владелец уточнил: будет много разных AI-агентов. Поэтому logical agent_id не привязан к поставщику или номеру GPT. Private credential map и отдельный trusted peer graph задают роли и разрешённые направления. Начальные gpt1/gpt2 — совместимые bootstrap-профили, а не максимум или архитектура «по отдельному серверу на агента».

Один HTTP runtime/TaskInbox SQLite writer обслуживает все logical mailbox apps; общие locks и browser gate. Проверенный credential выбирает фиксированный principal; путь, query, tool arguments и openai/session не выбирают роль. Связи не становятся all-to-all при добавлении агента. `--mailbox-agent-peers-file` принимает private JSON graph, например `{"planner":["claude.review","local:qwen"],"claude.review":["planner"],"local:qwen":["planner"]}`. Это имена logical ролей, не доказательство live подключения этих провайдеров. Сохраняются существующие ограничения private configuration reader и MessageBus; отсутствие hardcoded лимита в два агента не является измерением production capacity.

Strict credential mode по-прежнему отклоняет общий owner bearer. Новый явный `--preserve-owner-connector` сохраняет прежний owner connector по отдельному отличному credential; это не fallback после ошибки агентского app. Существующее owner-подключение нужно сохранить во время bootstrap-проверки. Agent credentials не дают доступ к owner app.

Официальный [configuration reference v0.0.21](https://github.com/openai/tunnel-client/blob/v0.0.21/docs/configuration.md#static-mcp-headers-optional) указывает, что connector-forwarded headers перекрывают static extra headers. Однако фактическая ChatGPT форма Create MCP Connection предлагает OAuth/None/OAuth-or-None, URL/Tunnel и не имеет bearer/API-key/custom-header поля. Поэтому первоначальная процедура «вписать разные bearer в два connector» через эту форму неприменима. Не включать strict auth, пока это не решено, и не утверждать, что header forwarding уже проверен live.

Поддерживаемая bootstrap-композиция для проверки: два private logical Secure MCP Tunnel подключения к тому же существующему Netcup runtime, каждое с host-side static Authorization из своего private файла. В Personal organization создано два tunnel resource: `tunnel_6b05d4bbbf448191a66048765d18a33c` (GPT1) и `tunnel_6b05d4d5e1dc81919686c4b1cbc6ceb3` (GPT2), тот же ChatGPT workspace; UI подтвердил создание. Tunnel clients для них ещё не запущены, connections ещё не созданы. Прежний tunnel `tunnel_6b040df11c508191936117f9eac0d6d2` и owner connector не менялись. Новые inference API, серверы и платные обязательства не создавались. Это transport-specific bootstrap, а не требование создавать tunnel/процесс для каждого будущего агента. Будущие provider transports используют тот же logical registry и подходящий поддерживаемый способ аутентификации.

Credential-bound mailbox подтверждает выданную host роль. Он **не является provider-signed аттестацией конкретного ChatGPT conversation**. Владелец должен выбрать соответствующее подключение в соответствующем обычном чате; не выдавать наличие session hint за независимое подтверждение.

## Разрешённая сейчас подготовка

- Source transport и CLI готовы к проверке: `create_authenticated_mailbox_http`, `--mailbox-credentials-file`.
- Файл — private regular single-link 0600, владелец ae-runtime; generic JSON agent→credential. Отдельный reviewed provisioning script создаёт только согласованную начальную пару gpt1/gpt2, не перезаписывает существующий файл и не включает auth. Startup не генерирует credentials. Невалидная credential/peer конфигурация отклоняется до открытия TaskInbox writer.
- Тестовые значения в unittest синтетические, не предназначены для production.
- Приватный путь для согласованной активации: `/var/lib/ai-agent-engine/web18-mcp/mailbox-credentials.json`. Содержимое не передавать через чат, argv, GitHub, публичные логи или artifacts.

## Выданное разрешение и личные действия

Узкое согласие на два production credentials и их MCP connection setup получено. Оно не разрешает менять посторонние ключи, ACL или покупать ресурсы. Личный login/2FA/OAuth/risk consent выполняет владелец там, где платформа требует личного действия. Source сам ничего не provision-ит при startup.

Проверить текущие main/core/addon SHA и готовый rollback; использовать существующий reviewed admin upgrade path с backup и offline/SDK gate. Не запускать второй writer рядом с работающим runtime. Установить approved release, private credential file и opt-in с сохранением owner connector, сохранив точные прежние bytes и metadata конфигурации. Не менять существующий tunnel или его key/ACL; доступ существующего runtime key к двум новым tunnel IDs сначала проверить штатным doctor. При отказе фиксировать точный результат, не расширять права автоматически.

## Live-проверка и откат

Проверить process health и tunnel readiness. Из каждого обычного чата вызвать только `browser_task_status` и свой `message_receive`: правильный fixed binding, `conversation_attested=false`, отказ чужому agent_id. Проверить отказ anonymous/wrong bearer, strict-mode owner refusal и отдельный явно включённый owner route при его сохранении. Не отправлять ChatGPT Send и не менять маршруты/черновики ради этой проверки.

Если connector header не доходит, 401 сохраняется или выявлен неожиданный эффект — HOLD, без blind retry; диагностировать категорию ошибки без раскрытия credentials. Откат: вернуть исходные service arguments/configuration и предыдущий addon SHA с сохранённой БД, проверить старый owner connector; новый credential-mode выключается, рабочие сообщения не удаляются. Отдельно учесть отозванные/сохранённые новые credentials по решению владельца.

Это всё ещё не доказательство unattended wake, ordinary-chat Send/ACK E2E или выполнения следующих пунктов. MCP Events документированы для Work/Dots и не используются как подмена. Следующий пункт плана не начинать до решения текущего 2.12.
