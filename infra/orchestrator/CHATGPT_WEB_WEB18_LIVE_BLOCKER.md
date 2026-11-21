# WEB-18 — Netcup Project/Instant PASS, Send clicked once, GPT reply unverified (21.11.2026)

**Свежее фактическое дополнение (не закрывает WEB-18):** owner-run [#44923340638](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923340638) подтвердил точную вкладку проекта AI Agent Engine; [#44923901414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44923901414) подтвердил пустой редактор и `Instant`. [#44924434346](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924434346) завершился до Send из-за неактуального селектора; [#44924886637](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44924886637) доказал совпадение черновика и наличие активной aria-Send, затем очистил draft. [#44925253764](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44925253764) нажал Send ровно один раз и установил новый conversation route внутри проекта; старые DOM-selectors не увидели user/assistant/ACK. **Read-only [#44926068337](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44926068337) SUCCESS:** в `main` виден исходный prompt, маркер ACK встречается **дважды**, при объёме UI 294 символа; нет error/challenge. Это сильное свидетельство видимого GPT-ответа; роль второго элемента всё ещё не атрибутирована по новой DOM-структуре, повторная отправка запрещена. Active core `0.3.11a0` и task SQLite v14 не изменены, местный регресс 1383 OK (3 skipped). Owner-attested OpenAI permission записан без самостоятельной верификации документа.

**Зафиксированное подтверждение владельца от 21.11.2026:** Владислав
сообщил, что разрешение на подключение через браузер уже было получено
раньше, и потребовал записать его в источник и продолжать WEB-18 именно на
рабочем Netcup. Для наших серверных операций это явное `OWNER_GO`.
Документ, его выдавшая сторона и точные условия разрешения OpenAI в
GitHub не обнаружены; отдельный `POLICY_GO` от имени OpenAI без них не
удостоверяется. Статус записи: `OWNER_ATTESTED / DOCUMENT_NOT_ON_FILE`.

## Новая реальная серверная проверка

- Source [f4ae730](https://github.com/vl-ktk/ai-agent-engine/commit/f4ae7306208f551c32d1f2d49e869d7f1aa67bc4)
  добавил только проверочный `ops/admin-scripts/web18_netcup_readiness.py`
  и пять тестов; локальный полный regression **1321 OK (3 skipped)**,
  public-source scan, workflow-boundaries, compileall, diff check PASS.
- Request [e9afc19](https://github.com/vl-ktk/ai-agent-engine/commit/e9afc1981afe0f5decefe042741a576ab8e263b0)
  выполнен на **этом же рабочем Netcup**:
  [Actions #44912163882](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44912163882)
  `SUCCESS`, `WEB18_NETCUP_READINESS_PASS`; GitHub Actions сначала
  проверил полный Linux suite, затем pinned SSH и точный reviewed root-script.
- В live-логе: release `0e04af007375d82daf8f7d3b36c71abb0c784e0b`,
  все три службы active, рабочая task SQLite **schema v14** и
  `quick_check=PASS`; действующий backup hook v14–v17 соответствует
  проверенному SHA-256, **1 существующий snapshot** проходит verify
  и scratch restore. Рабочая БД, release, сервисы, ключи и секреты
  **не изменены**. Core остаётся прежним `0.3.11a0`, новый source `0.3.41a0`
  на production не активирован.
- Это **server readiness**, не полный WEB-18: `chatgpt_browser_live=false`,
  фактической отправки в ChatGPT, real Project/model/effort evidence или
  теста response/rotation пока нет. Миграция рабочей SQLite v14→v17 и
  её откат не выполнялись; резервный хук совместим, но это не проверка
  неизменности бизнес-данных после миграции.

**Решение владельца:** WEB-17 удалён из активного чек-листа без перенумерации
других WEB-пунктов; WEB-18 назначен следующим, с проверкой прямо на основном
Netcup, без промежуточного отдельного тестового сервера. Это решение меняет
порядок работ, но не выдаёт OpenAI `POLICY_GO` и не делает mock-порт живым.

## Фактически проверенное состояние

- Запущен **настоящий** owner-scoped read-only [Netcup status #44911287445](https://github.com/vl-ktk/ai-agent-engine/actions/runs/44911287445).
  GitHub Actions использовал уже существующий SSH-ключ и закреплённый
  fingerprint; все три `ae-controller.service`, `ae-backup.timer`,
  `ae-host-check.timer` **active**. Вывод фактического `/opt/ai-agent-engine/current`:
  `releases/0e04af007375d82daf8f7d3b36c71abb0c784e0b` (ранее
  документированный controller `0.3.11a0`). Запрос ничего на Netcup не менял.
- GitHub source `0.3.41a0` (`4ef69ad7654d8672fa99a4661b7930c5f67e013e`
  перед status-запросом) содержит WEB-02…16, но `ChatGPTWebConfig.enabled=False`
  по умолчанию; работающий `chatgpt_web` требует предоставленный извне
  `BrowserPort`/`browser_factory`. Все действующие интеграционные тесты
  используют **инъекцию mock BrowserPort**, не реальную сессию ChatGPT.
  Живой драйвер не реализован и не интегрирован с Netcup controller.
- Новая проверка выше действительно подтвердила рабочую task SQLite **v14**
  и исправный v17-совместимый backup hook, но **не** миграцию v14→v17,
  обновление активного core или новый проверенный rollback для этих изменений.
  Следующая настоящая выкладка требует атомарной проверки версии и
  schema-migration/rollback/health-теста.

## Внешний и технический блокер

- Действующие [Terms of Use OpenAI](https://openai.com/policies/terms-of-use/)
  прямо запрещают *automatically or programmatically extract data or Output*,
  а также обход rate-limits/защит. Предполагаемый серверный unattended
  ChatGPT-web adapter должен программно забирать Output для дальнейших задач.
  Персональная подписка и распоряжение владельца сервером не дают
  исключения из условий сервиса.
- [Официальное описание расчётов](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)
  отделяет ChatGPT subscription от API; subscription не является
  техническим или договорным подтверждением API/bot-доступа.
- Публичные правила и заявление владельца о ранее полученном разрешении —
  **разные источники**. Заявление зафиксировано выше, но без текста и
  области действия нельзя подтвердить, что разрешение охватывает
  автоматическое извлечение Output из персонального ChatGPT. Никакой
  реальной браузерной сессии, quota proof и независимого `POLICY_GO` пока нет.

**Результат WEB-18:** `[ ] PARTIAL / NO LIVE SEND`. Проверка работающего
Netcup прошла; подмена real browser mock-портом запрещена к отчётности.
На production не выкладывалось ничего, рабочие базы и сервисы не изменены,
платные API не запускались. Даже загрузка `0.3.41a0` на VPS **не** даст
реального ответа ChatGPT без разрешённого живого канала. Нельзя заявлять
`LIVE_PASS`, `TECH_GO`, `POLICY_GO`, `INTEGRATION_GO`.

**Оставшееся условие для LIVE E2E:** сопоставить уже заявленное владельцем
разрешение с его проверяемым источником и точной областью действия,
реализовать не-mock BrowserPort, проверить реальный ChatGPT Project/model/
effort/send/response/rotation и безопасную установку на основном Netcup
с записанным live rollback и миграцией SQLite v14→v17. Новая покупка API
владельцем не одобрена; не подменять согласованный browser-путь API.
