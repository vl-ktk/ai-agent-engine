# Перенос AI Agent Engine с Netcup на Oracle (Oracle Linux 9.8, aarch64)

**Статус:** подготовка целевого хоста завершена, приём данных — в ожидании снятия блокера
доступа к Netcup (см. «Блокер»). Netcup не изменяется и сохраняется до приёмки.

## 1. Цель и границы

- Источник: Netcup `62.83.131.128` (Debian 13.7, x86_64) — **не изменяется**.
- Цель: Oracle `130.61.150.220` (Oracle Linux 9.8, aarch64), где уже работает
  независимый `oci-mcp.service` (не затрагивается).
- Используются штатные механизмы проекта: `promotion.py` (verify/stage/promote),
  `local_backup.py` (штатный снимок и `verify`), `infra/systemd/*` (юниты),
  `infra/bootstrap/*` (пользователи и корни), owner-admin канал GitHub Actions
  (единственный штатный способ администрирования Netcup).
- Новые механизмы не создаются: добавлены только OS-адаптации Oracle
  (`infra/deploy/oracle/`) и одноразовые скрипты миграции (`ops/admin-scripts/migration_*`).

## 2. Что установлено на Oracle (факт, проверено)

| Компонент | Значение |
| --- | --- |
| ОС | Oracle Linux Server 9.8, kernel aarch64, SELinux Enforcing, firewalld (ssh/80/443) |
| Ресурсы | 10.9 ГБ RAM, 4 ГБ swap, 30 ГБ диск (18 ГБ свободно на момент переноса) |
| Python | `/usr/bin/python3.11` → 3.11.13 ( штатный `python3` — 3.9, используется только `ae-backup.service`) |
| CORE-релиз | `/opt/ai-agent-engine/current` → `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (версия 0.3.11a0, тот же SHA, что и на Netcup) |
| Аддон | `/opt/ai-agent-engine/web18-mcp/current` → `releases/06d3976debc1dbf91cbc9b2391c38036c262e06d` (0.3.75a0, тот же SHA, что и на Netcup) |
| Wheel CORE | `ai_agent_engine-0.3.11a0-py3-none-any.whl`, SHA-256 `4b24f1232e1015b4babf44a3d4459e014e1c341479b76f21eae356f51bfd49be` (pure Python, идентичен для обеих архитектур) |
| Wheel аддона | `ai_agent_engine-0.3.75a0-py3-none-any.whl`, SHA-256 `02519891a4e699b136a536f1399885d2d9579603e8f8b18bb1b6c8f7af0acec8` |
| Зависимости аддона | `mcp==2.3.0`, `playwright==1.62.0` + транзитивные (aarch64 wheels из PyPI), `cryptography 50.0.2` |
| tunnel-client | официальный `openai/tunnel-client v0.0.21`, asset **linux-arm64**, SHA-256 `78a5202e0737199208a0c3e8f7c123805634546b0a587b83303b973b7f56aca6` → `/opt/ai-agent-engine/web18-mcp/tools/v0.0.21/` |
| Chromium | Chrome for Testing **158.0.8127.88 linux-arm64**, `/usr/local/bin/chrome-for-testing`, `/usr/bin/chromium` → симлинк (reviewed-юнит `aeweb18-*.service` не меняется) |
| Пользователи | `ae-deploy` (SSH-вход, без sudo), `ae-runtime` (system, home `/var/lib/ai-agent-engine`, nologin, без sudo) |
| Юниты | `ae-controller.service` (active/enabled), `ae-backup.{service,timer}`, `ae-host-check.{service,timer}`, `ae-backup.py` (SHA-256 совпадает с Netcup и с `infra/backup/DISASTER_RECOVERY.md`) |

## 3. Адаптации под Oracle Linux 9 / aarch64

| Механизм | Изменение | Обоснование |
| --- | --- | --- |
| `infra/systemd/ae-host-check.service` | `ssh.service` → `sshd.service`, `systemd-timesyncd.service` → `chronyd.service` | в Oracle Linux нет `systemd-timesyncd` |
| `infra/deploy/promotion.py` | запуск интерпретатором `/usr/bin/python3.11` | `requires-python >= 3.11`; штатный `python3` — 3.9 |
| Chromium | Debian-пакет → официальный Chrome for Testing arm64 | в репозиториях OL9 нет `chromium`; путь `/usr/bin/chromium` сохранён |
| `openai/tunnel-client` | asset `linux-amd64` → `linux-arm64` (та же версия v0.0.21, свой официальный digest) | на Netcup скрипт жёстко закреплял amd64-сборку |
| venv аддона | `python3.13` (Netcup) → `python3.11` (Oracle) | требуется проектом |
| SELinux | для `/var/lib/ai-agent-engine`, `/var/backups/ai-agent-engine`, профиля браузера задан контекст `var_lib_t` | Enforcing на Oracle |

Не переносятся: x86_64-бинарники (venv пересобирается), «остатки отклонённых экспериментов»,
журналы, временные файлы, `Singleton*` из профиля Chromium, копии старых снимков.

## 4. Покрытие резервирования и что переносится дополнительно

Штатный снимок (`ae-backup.service`, ежедневно 03:00 UTC) покрывает только
`/var/lib/ai-agent-engine/{projects,workspaces,artifacts}` и живой `engine.sqlite3`.
Поэтому переносятся отдельным пакетом:

| Вне штатного бэкапа | Куда на Oracle |
| --- | --- |
| `/etc/ai-agent-engine` (включая `secrets/`) | `/etc/ai-agent-engine` (root:root, каталоги 0700, файлы 0600) |
| `/var/lib/ai-agent-engine/web18-mcp` (tasks.sqlite, owner-token, task-connector-token, mailbox-credentials.json, config.json, `tunnel/`, `tunnel-gpt1/`, `tunnel-gpt2/`) | `/var/lib/ai-agent-engine/web18-mcp` (ae-runtime:ae-runtime, 0700/0600) |
| `/opt/ai-agent-engine/owner-web18-chromium-2` (профиль с сессией ChatGPT) | тот же путь (ae-runtime, 0700) |
| systemd-юниты `ae*` | `/etc/systemd/system` (root:root 0644) |
| `/usr/local/libexec/ae-backup.py` | тот же путь (root:root 0755) |
| сам снимок (`engine.sqlite3`, `files.tar.gz`, `manifest.json`) | `/var/backups/ai-agent-engine/<точное-имя>` (ae-runtime, 0700/0600) |

Секреты, снимок и профиль браузера **не публикуются в GitHub** и не попадают в артефакты CI.

## 5. Порядок переноса (исполненные и ожидающие шаги)

1. ✅ Подготовка Oracle: пользователи, корни, SELinux, Python 3.11, Chrome arm64, tunnel-client arm64.
2. ✅ Сборка wheel CORE из точного SHA `0e04af00…` и аддона из `06d3976d…` на самой aarch64-машине;
   манифест через `scripts/release_preflight manifest`; `promotion.py verify → stage → promote --expected-current NONE`.
3. ✅ Установка юнитов и backup-кода с сверкой SHA-256; `systemd-analyze verify`; контроллер `active/enabled`, health PASS.
4. ✅ Синтетическая репетиция приёмки пакета на Oracle (проверка манифеста, `PRAGMA integrity_check`,
   изолированная распаковка, установка extras, перенос данных) — тестовые данные затем удалены, хост чист.
5. ⛔ **Блокер:** штатный owner-admin канал Netcup недоступен — GitHub отвечает
   `Actions has been disabled for this user` (настройка уровня аккаунта, API её не меняет).
   Требуется включить Actions в <https://github.com/settings/actions> (переключатель «Enable Actions»).
6. ⏳ `ops/admin-scripts/migration_netcup_inventory.py` — read-only инвентарь Netcup (уже закоммичен; запрос `43649da87bbc19dd867246b5a2842038` не был выполнен из-за блокера).
7. ⏳ `ops/admin-scripts/migration_netcup_export.py` — новый штатный снимок + сборка пакета + одноразовый SSH-ключ передачи.
8. ⏳ `ops/admin-scripts/migration_netcup_transfer.py` — копирование пакета Netcup → Oracle по закреплённому host key, сверка SHA-256, уничтожение ключа.
9. ⏳ `infra/deploy/oracle/oracle_restore_from_package.py` — приёмка пакета, репетиция, перенос данных и extras.
10. ⏳ `infra/deploy/oracle/oracle_start_services.sh` — запуск контроллера, browser MCP, Chromium, таймеров, резервного копирования; проверка `ae-backup.py verify`.

## 6. Проверки, уже выполненные на Oracle

- `promotion.py verify/stage/promote` — PASS, `current` → `releases/0e04af00…`.
- `ae-controller.service` — `active`, `enabled`, `controller healthy`, `systemctl --failed` — 0.
- `ae-host-check.service` (адаптированный) — PASS.
- Аддон: `import ai_agent_engine.browser_runtime, mcp, playwright, uvicorn, cryptography` — OK.
- `tunnel-client --version` → `0.0.21+714f2d67844b660af25754f1d19b0360b346b13b` (официальный arm64 asset).
- Chrome for Testing 158.0.8127.88 — запускается на aarch64.
- Приёмка пакета на синтетическом пакете — PASS по всем этапам.

## 7. Риски и открытые вопросы

1. **Туннели:** `ae-web18-tunnel{,-gpt1,-gpt2}` используют те же `tunnel_id`, что и Netcup. Одновременная
   работа двух хостов на одном туннеле может конфликтовать. План: туннели на Oracle не поднимаются
   до отдельного решения владельца о переключении; Netcup при этом не выключается.
2. **Профиль Chromium:** сессия ChatGPT переносится копированием профиля. Если cookie-хранилище
   Chrome на Netcup было связано с системным keyring, на Oracle расшифровка может не пройти —
   тогда потребуется повторный вход владельца (сам профиль при этом не повреждается).
3. **Данные SQLite:** перенос выполняется по runbook 4.22 (проверка → изолированная репетиция →
   переключение), Netcup остаётся источником истины до приёмки.

## 8. Откат

- Oracle: `promotion.py promote --source-sha <прежний SHA> --expected-current <текущий SHA>`
  (первый перенос: `promotion.py` не имеет прежнего релиза — откат = остановка сервисов и удаление
  каталога релиза), остановка юнитов, очистка `/var/lib/ai-agent-engine` из восстановленного снимка.
- Netcup: не изменяется, откат не требуется.
