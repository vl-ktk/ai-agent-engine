# HANDOFF — 2026-11-21 — WEB-18 / persistent Chromium

## Задача

Владелец поручил снять двухчасовой таймер WEB-18 браузера ChatGPT на действующем Netcup. Источник истины: `vl-ktk/ai-agent-engine`, ветка `main`; только текущая задача WEB-18. Не трогать production controller, рабочую SQLite, секреты, чужие задачи, платные API. Ни один новый Send в ChatGPT в ходе этой работы не выполнялся.

## Реально проверено

- Production остаётся `0.3.11a0`; ссылка `current -> releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b`. Это rollback ID, три рабочие службы оставались активны на последней live-проверке. Task SQLite не переключалась и не менялась.
- Исходный Chromium был в 2-часовых transient GUI units (`RuntimeMaxSec=7200`); Xorg завершился по тайм-ауту, CDP упал: [owner run #44929507696](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44929507696). Сохранённый owner login profile `/opt/ai-agent-engine/owner-web18-chromium-2` не удалялся.
- Чистый headless Chromium на том же сервере работает с CDP: [#44932500545](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44932500545). **Тот же старый авторизованный профиль успешно запускается напрямую** от `ae-runtime` и поднимает CDP: [#44932964489](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44932964489).
- Отдельная постоянная `ae-web18-chromium.service` с `RuntimeMaxSec=infinity`, `Restart=always`, автозапуском, ревизией `web18-persistent-v1` и CDP localhost **ещё не установлена успешно**. [#44933914090](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44933914090) показывает `systemd_result_exit_code=true`, `port_9222_reachable=false`, `systemd_restarted_at_least_once=true`; rollback удалил только новый unit. Нельзя объявлять лимит снятым на Netcup.
- Код guarded stale Chromium `SingletonLock` recovery, `web18_persistent_chromium.py`, отдельные read-only/isolated диагностики и тесты в `ops/admin-scripts/` и `tests/`. Полный локальный regression после последней тестовой правки: **1401 OK, 3 skipped**.
- Ранее WEB-18 один Send породил отдельный маркер ответа GPT в верном проектном чате; не было повтора. Актуальный CDP BrowserPort ещё не проверен live. Permission OpenAI: только `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`; независимый `POLICY_GO` не заявлять.

## Текущий блокер и следующий шаг

1. Подготовлена безопасная диагностика `ops/admin-scripts/web18_transient_headless_probe.py`: минимальный системный transient unit, `about:blank`, тот же профиль, 45 секунд, без Send, с автоматическим stop только своего unit.
2. Первый owner-admin request [#44934366355](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44934366355) завершился `cancelled` из-за 25-минутного зависания Python unittest на GitHub; SSH не выполнялся. Возможный глобальный mock `subprocess.run` в новом тесте удалён (не доказанная причина).
3. Повтор [#44936989715](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44936989715) сразу `failure` на проверке публичного исходника: прежний `HANDOFF.md` разросся до 261 КБ и его blob оказался обрезан при публикации (`unreadable_or_binary_file`). Он теперь заменён этой короткой запиской; старые версии документа остаются в истории Git.
4. `HANDOFF.md` заменён коротким UTF-8 исходником (Git blob `684a9f733180012c66d240756af688f47fbe5daf`), опубликован source commit `69d0f2a6e69e034560b53c452857f55f3f83ddba`; security source-scan в GitHub CI прошёл. Новый owner-admin [#44937246116](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44937246116) **SUCCESS**, результат `minimal_systemd_start_requested=true`, `cdp_ready_while_unit_active=false`, `production_unchanged=true`. Transient unit сам остановлен, постоянная служба не установлена.
5. Следующая итерация: в `web18_transient_headless_probe.py` добавлены `dbus-run-session -- chromium` (как в прежнем рабочем GUI-запуске), `Type=exec` и корректное ожидание первого перехода в active вместо мгновенного выхода при первом inactive. Полный локальный regression после правки **1401 OK (3 skipped)** и public-source scan PASS. Если transient с D-Bus GO, адаптировать постоянный unit по доказанному запуску. Если HOLD, рассмотреть постоянный графический Xorg/Openbox/Chromium с прежними рабочими аргументами. После успешной установки проверить `active`, `enabled`, `RuntimeMaxSec=infinity`, loopback CDP через `web18_persistent_status.py`. Сохранить новый результат, ревизию, rollback ID, проверки.

Вся история предыдущих HANDOFF доступна в Git, а этот файл намеренно короткий и перезаписываемый.
