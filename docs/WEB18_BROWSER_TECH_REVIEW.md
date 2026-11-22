# WEB-18 — открытые инструменты чтения сайтов и выбор для ChatGPT UI

**22.11.2026, принято новое направление владельца:** цель расширена с
read-only evidence для одного ChatGPT message до полноценного browser
operation surface (вкладки, проекты, переходы, скриншоты, формы). Подробное
сравнение дополнительных готовых движков, выбранный базис Playwright и
source-only 17 tool API: [WEB18_BROWSER_OPERATOR.md](../infra/orchestrator/WEB18_BROWSER_OPERATOR.md).
Старый вывод ниже относится **только** к точному author/ACK evidence и не
отменяет новый универсальный браузерный слой.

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

## Дополнительный широкий обзор и интеграция 22.11.2026

**Обнаруженная live селекторная несовместимость (Netcup owner #45056348977):**
перед AX и CDP `capture_unattributed_delta` отдаёт `NO_COMPOSER`, так как
строго ожидал `#prompt-textarea` на pinned проектном чате. На исходных
вкладках уже проверена другая структура редактора: уникальный
`[contenteditable="true"][role="textbox"]`. Подготовлен source-only
fallback на объединение этих двух селекторов по идентичности одного DOM
узла. Если найдено 0 либо более 1 различных редакторов, по-прежнему HOLD.
Этот fallback не решает границ сообщений, автора или provider ACK.

Вторым проходом сверены upstream код/документация Microsoft Playwright,
Chromium DevTools Protocol, `browser-use` DOM/enhanced snapshot, Puppeteer,
Steel Browser, AgentQL, Stagehand и Crawl4AI. Результат по новому материалу:

| Источник | Реальная технология | Решение для WEB-18 |
|---|---|---|
| [Chrome CDP AX](https://chromedevtools.github.io/devtools-protocol/tot/Accessibility/) + [DOMSnapshot](https://github.com/ChromeDevTools/devtools-protocol/blob/master/pdl/domains/DOMSnapshot.pdl) | `Accessibility.getFullAXTree` содержит `backendDOMNodeId`, а `DOMSnapshot.captureSnapshot` — `backendNodeId`, `parentIndex`, `nodeName` с общей таблицей строк | **Интегрировано source-only**: строгая привязка AX к DOM под одним `main`; не полагаться на CSS/координаты для соответствия узлов |
| [Playwright CDPSession](https://playwright.dev/python/docs/api/class-cdpsession) | `context.new_cdp_session(page)`, `send` с bounded timeout в Playwright 1.65+, `detach` | **Переиспользовано** без новой runtime-зависимости; только read-only CDP методы |
| [browser-use enhanced snapshot](https://github.com/browser-use/browser-use/blob/main/browser_use/dom/enhanced_snapshot.py) | Парсинг колонок CDP DOMSnapshot, свойства интерактивности/геометрии, доступность | Структурная идея полезна; чужой агентный pipeline и дополнительные пакеты не копируем |
| [Puppeteer](https://github.com/puppeteer/puppeteer/blob/main/packages/puppeteer-core/src/cdp/Accessibility.ts) | CDP accessibility поверх Chrome | Тот же источник AX; менять Python Playwright на Node ради него нет смысла |
| [Steel Browser](https://github.com/steel-dev/steel-browser) | CDP сессии, процессы, расширения, сохранение состояния, браузерная инфраструктура | У нас уже есть owner Chromium и pinned Playwright runtime; дополнительный сервер/сессия увеличит риск для drafts/permissions |
| [AgentQL](https://github.com/tinyfish-io/agentql) | AI-поиск элементов и структурная extraction поверх Playwright/SDK | Не даёт доказательства роли/однократной отправки; отдельный AI API/ключ не разрешены и не нужны |
| [MutationObserver](https://developer.mozilla.org/en-US/docs/Web/API/MutationObserver/observe), [Playwright events](https://playwright.dev/python/docs/network) | Поток изменений DOM и сетевых событий | Кандидат следующего **source-only** исследования; событие само по себе не является provider ACK |

**Внесённый код:** `ai_agent_engine/chatgpt_web_temporal_cdp.py` добавляет
`capture_temporal_cdp_linkage` и immutable `CDPLinkageEvidence`. На переданной
уже владельцем Playwright Page выполняется hash-only DOM → две native CDP
read-only команды → hash-only DOM; объекты CDP сопоставляются строго по
положительным backend DOM ID **внутри** `main`, отдельно считаются `p/li`
листья и whitelisted роли AX. Все AX имена, приватные атрибуты, строки
DOMSnapshot, URL, raw backend IDs удаляются до выхода из обработчика.
Выход — только SHA-256 *топологии* и ограниченные счётчики. Дубли ID,
чужой route, неединственный `main`, циклы/ошибки родства, несогласованный
DOM before/after, превышение лимитов и ошибка detach → фиксированный HOLD.
Ни сообщение, ни автор, ни независимое receipt/TaskInbox ACK **не доказаны**:
три флага `boundary_proven`, `message_role_proven`, `task_inbox_ack` могут
быть только `False`. Новых зависимостей и смены production нет.

16 synthetic tests проверяют контракт, сопоставление, источники ошибок,
невывод приватных строк и строго две разрешённые CDP операции. Полный локальный
regression **1689 tests OK, 4 skipped**, компиляция, проверки boundaries
и wheel PASS. Это **не**
live ChatGPT/Netcup E2E: настоящие CDP ответы пока не получены.

**Фактический live статус до интеграции CDP:** owner-admin
[#45050381280](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050381280)
прошёл 1673 runner tests и исполнил AX child, но parent отверг metadata
`unsafe WEB-18 AX child metadata`; по этому логу нельзя доказать AX result
или cleanup. Отдельная **неинтерактивная** проверка
[#45050671837](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45050671837)
подтвердила `before_count=after_count=2`, одну главную и одну проектную
вкладку, оба непустых drafts, сохранение URL, закрытые menu и `Send=false`.
Она не сравнивает сохранённые тексты побайтово и не доказывает автора ответа.

**Следующая граница:** сначала диагностически уточнить причину AX metadata
HOLD без ослабления provider ACK, затем отдельно проверить новый CDP join
на безопасном pinned read-only окружении. Новый Send/auto-resend,
`TECH_GO/POLICY_GO/INTEGRATION_GO` и production deployment по-прежнему
заблокированы. Официальные [Terms of Use](https://openai.com/policies/terms-of-use/)
содержат запрет автоматического извлечения потребительского Output; одни
владелецские разрешения и техническая работоспособность не равны отдельному
проверяемому разрешению провайдера.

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
