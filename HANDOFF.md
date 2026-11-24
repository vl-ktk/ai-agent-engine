# HANDOFF — 24.11.2026 — текущий 2.2

**Закрыт 2.1 (OFFLINE PASS).** Добавлен отдельный контракт `ai_agent_engine/chatgpt_web_send_only.py`: immutable SendPin/SendRequest/SendReceipt, SendOnlyPort.send, проверка соответствия receipt попытке, статусы NOT_SENT/SUBMITTED/UNKNOWN_SEND. Receipt не содержит текста ответа или provider ACK. Тестовый FakeSendOnlyPort в tests/test_chatgpt_web_send_only.py. Legacy runtime не изменён; типы не выдают разрешения на доступ. Лимит 8192 символов сохранён из текущего MessageBus. Привязка реального маршрута и durable dedupe в следующих пунктах.

**Проверки:** изолированный Python unittest discover -s tests -p test_chatgpt_web_send_only.py — 9/9 PASS, compileall двух файлов PASS. Полный checkout недоступен в локальной среде (DNS github.com); полный CI/регресс и wheel не запускались. Нет браузера, реальных запросов, deploy или нового ACK.

**Следующий пункт 2.2:** реализовать отправку только в изолированной disposable Chromium fixture, с точным адресом, вводом и одним Send, без чтения ответов и перезаписи чужого черновика. Следовать единственному [плану](./IMPLEMENTATION_ROADMAP.md). Не начинать автоматически до следующего поручения.

**Live:** GPT1 capped, прежнее создание ACTION_UNCERTAIN не повторялось; черновик не изменять без решения. Прежнее тестовое сообщение PENDING/provider_ack=false по последней записи. Допустимость автономного ввода не подтверждена; разрешение OpenAI по заявлению владельца независимо не проверено. Не обходить ограничения.

Последняя документированная база: core `0e04af007375d82daf8f7d3b36c71abb0c784e0b`, addon `582532f588e6d29dc087bbc30182fe59de70aa66`, rollback addon `d083a0c5d20c6425754326bdd16a8debd7c9af34`. Netcup, БД, маршруты и секреты не менялись; текущий live health напрямую не проверялся. Предшествующий source `bc5733c61e600aa52a9047fd95a94d554a7b0868`; откат source — revert коммита 2.1. [Предыдущий HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/bc5733c61e600aa52a9047fd95a94d554a7b0868/HANDOFF.md).
