# Oracle Linux 9 / aarch64 — адаптация штатных механизмов развёртывания

Это **не новый механизм**, а OS-адаптация существующих: `infra/bootstrap/*`,
`infra/deploy/promotion.py`, `infra/systemd/*`, `infra/backup/*`. Ничего не дублируется:
используются те же файлы и те же процедуры, меняются только OS-специфичные детали.

## Соответствие Netcup → Oracle

| Штатный механизм (Netcup, Debian 13, x86_64) | Oracle Linux 9.8, aarch64 | Что изменено |
| --- | --- | --- |
| `infra/bootstrap/create_deploy_user.sh` | `oracle_bootstrap.sh` (этот каталог) | те же `ae-deploy`/`ae-runtime`, те же пути и права; добавлены каталоги `/var/backups/ai-agent-engine`, `/etc/ai-agent-engine/secrets`, `/usr/local/libexec/ae-release` и SELinux-контексты |
| `infra/bootstrap/prepare_runtime_identity.sh` | то же в `oracle_bootstrap.sh` | без изменений по сути |
| `infra/systemd/ae-host-check.service` | `ae-host-check.service` (этот каталог) | `ssh.service` → `sshd.service`, `systemd-timesyncd.service` → `chronyd.service` (в Oracle Linux нет timesyncd) |
| `infra/systemd/ae-backup.{service,timer}` | без изменений | `/usr/bin/python3` (3.9) совместим: `local_backup.py` использует `from __future__ import annotations` |
| `infra/deploy/promotion.py` | без изменений | запускается интерпретатором `/usr/bin/python3.11` (`requires-python >= 3.11`) |
| `infra/backup/local_backup.py` + `ae-backup.service/timer` | без изменений | пути `/var/lib/ai-agent-engine`, `/var/backups/ai-agent-engine` те же |
| Chromium из Debian-пакета (`/usr/bin/chromium`) | Chrome for Testing 158.0.8127.88 **linux-arm64** | официальный arm64-сборник Google, путь `/usr/bin/chromium` сохранён через симлинк, чтобы reviewed-юнит `aeweb18-unlimited-*.service` работал без изменений |
| Аддон `web18-mcp` (venv с `mcp==2.3.0`, `playwright==1.62.0`) | то же, но venv строится `/usr/bin/python3.11` | колёса mcp/playwright — pure Python; `cryptography` для CORE ставится в релизный venv отдельно (aarch64 manylinux wheel) |

## Отличия окружения

* `/usr/bin/python3` → 3.9 ( штатный), `/usr/bin/python3.11` → 3.11.13 ( пакет `python3.11` уже установлен в OL9).
* `systemd-timesyncd` отсутствует, используется `chronyd`.
* SELinux в режиме Enforcing: для записываемых сервисами каталогов заданы `var_lib_t`.
* Firewalld: открыты `ssh`, `http`, `https` (443/80 уже заняты `oci-mcp.service`).
* Архитектура `aarch64`: все Python-пакеты ставятся из PyPI (есть manylinux aarch64 wheels).

## Что НЕ переносится

* Никаких «остатков экспериментов»: переносятся только рабочие данные, штатный снимок,
  конфигурации, секреты, состояние `web18-mcp` и профиль Chromium.
* Ничего не публикуется в GitHub: снимок, секреты и профиль браузера не коммитятся и не
  публикуются в артефактах CI.
