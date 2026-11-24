# 24.11.2026 — live provision подтверждён

[Owner admin #45463647114](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45463647114): private_pair_created=true/private_pair_valid=true, auth inactive, credential values not exported, runtime/service/SQLite unchanged. Ключи существуют; не генерировать повторно. До настройки auth требуется согласованная candidate composition с сохранением owner connector и проверкой CI. Прежние указания «не provision до согласия» ниже исторические.

# 24.11.2026 — решение владельца и фактический CI

Владелец разрешил создание двух bootstrap credentials и настройку авторизации. Прежний запрос согласия ниже исторический. Текущий main CI [#45461389949](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45461389949): Linux и wheel PASS, 45 mandatory SDK/HTTP tests OK, Windows FAIL. В PR #213 подтверждён отдельный provision script; приёмка всех 6 POSIX tests, совпадение blobs, повторный локальный PASS. Этот script перенесён отдельно, не включая конфликтующую auth composition. Разрешённая операция создаёт только inactive private file; фактическое выполнение требует verified owner admin receipt. PR #213 сообщает, что manual bearer поле в Create MCP Connection отсутствует, и два transport bootstrap tunnel resources созданы; конфигурация/активация остаются отдельным действием. Сохранить работающий owner connector. Не считать наличие ключей доказательством live binding или wake.

# Дополнение 24.11.2026: N агентов

Новый candidate заменяет фиксированные gpt1/gpt2 и ограничение len<=2 на roster из существующего приватного файла credential-mode. Два первоначальных агента остаются pilot, legacy shared-owner режим сохраняет совместимость. В opt-in один MCP runtime/SQLite writer; произвольный валидный agent_id, уникальный credential, peer scope только внутри утверждённого owner/project roster (без самого себя). Выбран прежний full-mesh внутри утверждённого списка; более тонкая политика ролей остаётся отдельной задачей архитектуры. Новый агент добавляется в доверенную конфигурацию, не в исходник; конфигурация применяется при штатном рестарте. Повторяемый --owner-pinned-chat-file для нескольких утверждённых маршрутов. Нет hot reload, автоматической выдачи production credentials, автоматического подключения пользовательских чатов или доказательства 128 одновременно работающих моделей. Существующий предел private_file 64 KiB сохраняется; фактическая вместимость и ресурсы ещё не проверены. Ни одна действующая роль или ключ не менялись. Остальная процедура ниже описывает прежний двухагентный pilot; применять только после отдельного согласия владельца и CI.

# 2.12 — конкретная схема credential-bound transport

Только текущий пункт 2.12. Это reviewable процедура, **не выполненная выкладка**. Source PR #211 предоставляет CLI opt-in; runtime по умолчанию остаётся shared-owner. Credentials, права, plugin authentication и Netcup services в ходе разработки не менялись.

## Целевая схема

Два owner-controlled MCP connector подключения используют существующий Secure MCP Tunnel и один HTTP runtime/TaskInbox SQLite writer. Каждый connector передаёт свой bearer. Проверенный credential выбирает фиксированный gpt1/gpt2 MCP server; путь, query, tool arguments и openai/session не выбирают principal. Общий owner bearer не является fallback в этом режиме.

Официальный [configuration reference v0.0.21](https://github.com/openai/tunnel-client/blob/v0.0.21/docs/configuration.md#static-mcp-headers-optional) указывает, что connector-forwarded headers перекрывают static extra headers. Это документированная совместимость, ещё не выполненный live test двух connector credentials. Не делать вывод, что static upstream Authorization неизбежно уничтожит переданный credential. Установленную схему YAML проверить source-pinned inventory, версию binary и реальные headers — отдельно перед активацией; не выводить значения заголовков в журнал.

Credential-bound mailbox подтверждает выданную host роль. Он **не является provider-signed аттестацией конкретного ChatGPT conversation**. Владелец должен выбрать соответствующее подключение в соответствующем обычном чате; не выдавать наличие session hint за независимое подтверждение.

## Разрешённая сейчас подготовка

- Source transport и CLI готовы к проверке: `create_authenticated_mailbox_http`, `--mailbox-credentials-file`.
- Файл — private regular single-link 0600, владелец ae-runtime; точные JSON keys `gpt1`, `gpt2`, разные random URL-safe credentials. Startup не генерирует их. Невалидный файл отклоняется до открытия TaskInbox writer.
- Тестовые значения в unittest синтетические, не предназначены для production.
- Приватный путь для согласованной активации: `/var/lib/ai-agent-engine/web18-mcp/mailbox-credentials.json`. Содержимое не передавать через чат, argv, GitHub, публичные логи или artifacts.

## Граница, требующая отдельного решения владельца

Создание/выдача двух production credentials и настройка authentication двух connector подключений меняют секреты и доступ. [AGENTS.md](../AGENTS.md) требует для этого отдельного согласия; общее разрешение технической работы не считать автоматическим изменением этой границы. Личный login/2FA/OAuth/risk consent выполняет владелец там, где платформа требует личного действия. Текущий source сам ничего не provision-ит.

После такого решения: проверить текущие main/core/addon SHA и готовый rollback; использовать существующий reviewed admin upgrade path с backup и offline/SDK gate. Не запускать второй writer рядом с работающим runtime. Установить approved release, private credential file и добавить opt-in к существующему ExecStart, сохранив точные прежние bytes и metadata конфигурации. Согласовать authentication каждого connector; не создавать платные ресурсы, новый tunnel или платный inference API ради этой схемы.

## Live-проверка и откат

Проверить process health и tunnel readiness. Из каждого обычного чата вызвать только `browser_task_status` и свой `message_receive`: правильный fixed binding, `conversation_attested=false`, отказ чужому agent_id. Проверить отказ anonymous/wrong bearer и отсутствие shared-owner fallback. Не отправлять ChatGPT Send и не менять маршруты/черновики ради этой проверки.

Если connector header не доходит, 401 сохраняется или выявлен неожиданный эффект — HOLD, без blind retry; диагностировать категорию ошибки без раскрытия credentials. Откат: вернуть исходные service arguments/configuration и предыдущий addon SHA с сохранённой БД, проверить старый owner connector; новый credential-mode выключается, рабочие сообщения не удаляются. Отдельно учесть отозванные/сохранённые новые credentials по решению владельца.

Это всё ещё не доказательство unattended wake, ordinary-chat Send/ACK E2E или выполнения следующих пунктов. MCP Events документированы для Work/Dots и не используются как подмена. Следующий пункт плана не начинать до решения текущего 2.12.
