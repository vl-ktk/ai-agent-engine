# WEB-18 — открытые инструменты чтения сайтов и выбор для ChatGPT UI

**22.11.2026, source review only.** Проверены актуальные upstream README,
официальные Playwright/CDP API и текущая локальная архитектура. Никакой
сторонний пакет не устанавливался и живой ChatGPT не вызывался.

| Инструмент | Что действительно умеет | Решение для WEB-18 |
|---|---|---|
| [Microsoft Playwright MCP](https://github.com/microsoft/playwright-mcp) (Apache-2.0) | `browser_snapshot` доступности, чтение семантического дерева, управление вкладкой, screenshot и поиск | **Reuse API/idea**: у нас уже `playwright>=1.55,<2` и `CDPBrowserPort`; отдельный Node MCP не нужен для того же browser/AX снимка |
| [browser-use](https://github.com/browser-use/browser-use) (MIT) | CDP браузер, DOM state/HTML/visual, автономный агент | **Reference**: полноценный HTML доступ уже есть в Playwright; агент с LLM, дополнительной сессией и облачной опцией не обеспечивает автоматически exact task/turn/author proof |
| [Stagehand](https://github.com/browserbase/stagehand) (MIT) | `act`/`observe`/`extract`, LLM-assisted extraction, локальный браузер или Browserbase | **Do not add yet**: полезен для UI drift, но возвращённое моделью описание — гипотеза, не независимый ACK; LLM/cloud расходы не санкционированы |
| [Crawl4AI](https://github.com/unclecode/crawl4ai) (Apache-2.0) | JS-rendered pages → Markdown, multi-step JS interactions | **Not a fit** для одного аутентифицированного динамического чата и exactly-once Send: crawler извлекает контент, но не удостоверяет исходящий task/reply |

**Почему нельзя просто взять инструмент целиком.** Получить весь HTML,
accessibility tree или screenshot технически возможно. Но в наблюдаемом
реальном ChatGPT UI нет проверенного полного message-container+role атрибута;
DOM текст может включать цитаты, toolbar, черновики и промежуточный поток.
Ни одна из четырёх upstream библиотек не декларирует доказательство, что
определённый DOM узел — ответ ChatGPT **именно на наш единственный Send**.
LLM-пометка «это ответ» не решает задачу независимо: возможны ошибки и
prompt injection. Это вывод по их заявленным API и нашему live failure,
а не запуск сравнительного E2E.

**Путь:** использовать существующий Python Playwright/CDP, добавить
`locator.aria_snapshot()` и, если нужно, Chrome
[`Accessibility.getFullAXTree`](https://chromedevtools.github.io/devtools-protocol/tot/Accessibility/)
как *дополнительный* read-only канал; снимать временные изменения через
[`MutationObserver`](https://developer.mozilla.org/en-US/docs/Web/API/MutationObserver/observe)
или bounded snapshots. Это собирает независимые признаки без другого
агентного ядра, облачного провайдера и платы. Для проверки read-only
временной гипотезы исходник теперь содержит
`chatgpt_web_temporal_delta.py` (hash-only p/li snapshots):
`OBSERVED` означает строго неатрибутированное изменение страницы.

**Source-only реализация второго канала:** `chatgpt_web_temporal_ax.py`
читает native Playwright `locator('main').aria_snapshot(timeout=1500)` между
двумя hash-only DOM frames, оставляя в памяти только SHA и фиксированные
счётчики ролей. `UnattributedAXMonitor` ждёт стабильных изменений обоих
представлений. AX происходит из того же DOM и **не является независимым
доказательством авторства**. Локальный headless Chromium на данном executor
не стартовал из-за запрета IPC; этот дополнительный тест skipped, без обхода.
Следующая проверка — изолированный read-only на закреплённом Netcup UI.

**Следующие проверяемые условия:** ровно одна pinned conversation и exclusive
browser lease; снимок до изменения, появление новых leaf/AX nodes после,
стабильная генерация и редактор; негативные сценарии quote/duplicates/
toolbar/reorder/reload/fork. До независимого message role+boundary доказательства
или иного доверенного transport ACK **никакого TaskInbox ACK**, повторного
Send или включения в production.

**Источники:**

- [Playwright MCP read-only `browser_snapshot`](https://github.com/microsoft/playwright-mcp#browser_snapshot)
- [Playwright Python `locator.aria_snapshot`](https://playwright.dev/python/docs/api/class-locator#locator-aria-snapshot)
- [Chrome CDP DOMSnapshot](https://chromedevtools.github.io/devtools-protocol/tot/DOMSnapshot/)
- [Browser Use README](https://github.com/browser-use/browser-use/blob/main/README.md)
- [Stagehand README](https://github.com/browserbase/stagehand/blob/main/README.md)
- [Crawl4AI dynamic pages](https://docs.crawl4ai.com/core/quickstart/)
- [Предыдущий аудит специальных ChatGPT Web wrappers](../infra/orchestrator/CHATGPT_WEB_WEB01_REFERENCE_REVIEW.md)
