# HANDOFF — 24.11.2026 — текущий 2.3

**Закрыт 2.2 (OFFLINE CHROMIUM PASS).** Добавлен FixtureChromiumSendPort в ai_agent_engine/chatgpt_web_send_fixture.py и tests/test_chatgpt_web_send_fixture.py. Только локальный синтетический about:blank адрес, exact pin, textarea, один Send, metadata-only receipt; существующий черновик (включая пробелы) не перезаписывается, другая вкладка не меняется. При uncertain click нет повтора. Одноразовая память экземпляра не является durable dedupe. Legacy runtime не изменён; это не live ChatGPT driver.

**Проверки:** AE_SEND_ONLY_CHROMIUM=1 python -m unittest discover -s tests -p test_chatgpt_web_send_fixture.py -v: 8/8 PASS (Chromium 144.0.7559.96), compileall PASS. Первоначальная попытка с synthetic .invalid URL блокировалась Chromium ERR_BLOCKED_BY_ADMINISTRATOR; заменена исключительно локальным HTML about:blank без сетевой навигации, все сетевые запросы в тестовом контексте запрещены. Не обходились ограничения реальных сайтов. Git checkout недоступен (DNS github.com), полный регресс/CI/wheel не запускались. 2.1 ранее 9/9 PASS, его исходник совпадает по blob SHA.

**Следующий 2.3:** обобщить маршрутизацию на любые зарегистрированные agent_id, scoped lookup в обе стороны и отрицательные тесты чужого проекта/неизвестного агента. Не начинать до следующего поручения. [План](./IMPLEMENTATION_ROADMAP.md).

**Live:** GPT1 capped; прежнее создание ACTION_UNCERTAIN не повторять, черновик не изменять без решения. Прежнее сообщение PENDING/provider_ack=false по последней записи. Допустимость автономного ввода не подтверждена, заявленное разрешение OpenAI независимо не проверено. Не обходить ограничения.

Последняя документированная база: core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34`. Netcup, БД, маршруты, секреты и production не изменены; live health не перепроверен. Предшествующий source `e0720b19a9c81609203a0b9d3505b65c96b48b30`; откат source — revert коммита 2.2. [Предыдущий HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/e0720b19a9c81609203a0b9d3505b65c96b48b30/HANDOFF.md).
