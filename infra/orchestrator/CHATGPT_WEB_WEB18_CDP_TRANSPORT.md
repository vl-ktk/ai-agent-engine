# WEB-18 — опциональный Chrome/CDP BrowserPort, без выдуманного LIVE PASS

**Источник разрешения:** владелец Владислав 21.11.2026 повторно подтвердил:
**по его сообщению, разрешение OpenAI на согласованный browser-путь ранее
получено**; прежнее отсутствие этой записи было ошибкой передачи.
В журнале отмечен `OWNER_ATTESTED`; сам текст/канал/предмет разрешения OpenAI
в переданных проектных файлах не найден, поэтому мы не цитируем и не
расширяем его предполагаемые условия. Владелец разрешил использовать уже
оплаченный Netcup без другого сервера и без новой платной API-подписки.

## Код и точная граница

- `ai_agent_engine/chatgpt_web_cdp.py`: первый **не-mock код адаптера**;
  необязательная зависимость `ai-agent-engine[web]` (Playwright), но она
  не устанавливается вместе с обычным controller wheel и не активируется
  по умолчанию. Существующий `gpt_siwc` не меняется.
- `CDPBrowserConfig` принимает **только** `http://127.0.0.1:<unprivileged port>`
  и точный уже существующий HTTPS-чат внутри конкретного `g-p-...`
  ChatGPT Project. Любой redirect, другой Project, отсутствующий или
  несовпавший видимый label проекта/model/effort → отказ **до отправки**.
  Селекторы/точные UI labels требуются из свежей ручной проверки на
  собственном аккаунте; выдуманных «дефолтных» project/model/effort нет.
- `ScopedCDPBrowserFactory` требует **отдельный CDP localhost port и
  уникальный conversation URL для каждого агента**; фактическая изоляция
  профилей браузера требует отдельно запущенных и лично авторизованных
  Chrome-процессов. Python-порт не создаёт профиль, не меняет разрешения.
- Перед отправкой проверяются URL, project/model/effort UI, доступность
  редактора и ровно одна кнопка Send. После одного click возврат только
  при наблюдаемом новом ответе, факте активной генерации, последующем
  исчезновении Stop и стабильном тексте; при таймауте/неизвестном
  результате `UNKNOWN_SEND`, без автоматического повтора/Enter-fallback.
- **Source-only обновление 22.11.2026:** отдельный режим
  `evidence_mode="gpt6_thinking_picker"` требует точных проверенных
  UI-селекторов: закрытая кнопка `Select ChatGPT model` с меткой
  `Instant`/`Medium`/`High`, единственный выбранный `menuitemradio GPT-6`,
  уникальный горизонтальный `role=slider` с границами `0..2` и значением
  `0`/`1`/`2` соответственно. Меню только открывается и закрывается
  `Escape`; **модель не выбирается, slider не двигается**. Неоднозначность,
  иной выбранный radio, несовпадение slider/метки или незакрытое меню
  → `WRONG_MODEL`/`UI_DRIFT` до Send. Для `model_id=gpt-6` обход этого
  режима невозможен. При уже существующем черновике pinned conversation
  ввод запрещён, чтобы не перезаписать текст владельца.
  Это аттестация **видимого UI**, не доказательство фактической server-side
  модели, а тем более не гарантия ChatGPT quota/policy. Живое использование
  этого обновления на Netcup и точный `/g/.../c/{id}` ещё не проверены.
- Нет private API, экспорта cookies, access token, логина, CAPTCHA solver,
  обхода rate limits, вызова инструментов от имени текста модели.
  Клиентский browser response **не является** доказательством разрешения
  провайдера или расходования именно обычного ChatGPT allowance.

## Проверки и следующий реальный шаг

`tests/test_chatgpt_web_web18_cdp.py` и
`tests/test_chatgpt_web_web18_picker_attestation.py`: mock-тесты —
конфигурация loopback/Project, один click/response, неверный проект,
модель/effort, отсутствие Send, неизвестный эффект click, неполная
генерация, эксклюзивность агентов и проход существующего
`WebAgentSessionRegistry` до non-mock `CDPBrowserPort`. Ни один не открывает
ChatGPT.

`ops/admin-scripts/web18_chrome_probe.py` под действующим owner-admin
workflow только проверяет установленный Chrome/Chromium и TCP-listener на
127.0.0.1:9222–9224. Он **не** обращается к CDP HTTP, не читает сессии,
не запускает браузер и не отправляет GPT-запрос; два offline теста.
Результат этого **реального Netcup inventory** должен быть внесён
отдельно после GitHub Actions. До проверки вручную авторизованного
отдельного Chrome-профиля, точного UI и E2E response пункт WEB-18 остаётся
`[ ] PARTIAL`, никакого `TECH_GO`/`LIVE_PASS`.

**Для переключения core** также нужна проверенная миграция работающей
TaskInbox v14→v17 с восстановлением и прежним release
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` для отката кода;
совместимый backup hook сам по себе не подтверждает безопасность этой
миграции. Не менять активный controller, пока живой канал не готов.

### Отдельная диагностика ссылок без изменения браузера (22.11.2026)

`web18_sidebar_pin_candidates.py` в уже авторизованном Chromium при ровно
двух исходных вкладках и двух защищённых черновиках ограниченно проверяет
ссылки `a[href]` проектной страницы. Само приложение ChatGPT показывает
разговоры в проекте, но это **не гарантирует**, что конкретная ссылка видна
в DOM или принадлежит ранее проверенной переписке.

- Строгая классификация только same-origin `/g/<точный project>/c/<uuid>`;
  глобальные `/c/<uuid>` не превращаются в проектный pin по догадке.
- Наружу выходят только счётчики и SHA-256 **единственного** подходящего URL;
  ни ссылки, ни названия/тексты сообщений не печатаются и не сохраняются.
- Не происходит click, navigation, create/close tab, Send, model/slider
  changes, доступа к cookie, профилю или рабочей базе.
- При отсутствии однозначного кандидата — HOLD. Наличие одного кандидата
  требует **отдельной** подтверждённой проверки перед `CDPBrowserConfig`.

После live-инвентаризации 22.11.2026 найдено **4 same-project ссылки**.
Следующий диагностический вариант ограничивает чтение названий **логическим
сравнением на стороне Chromium** с одной точной известной строкой
`Exact Token Reply`: значения других `title`/`aria-label`/`innerText` не
передаются в Python/логи, только `true/false` для каждого `href`. Наружу
выходят число whitelisted совпадений и хеш уникального совпавшего scoped URL.
Это **не подтверждение** нужной переписки, поскольку данное название не
было отдельно доказано на Netcup. Любое Send остаётся заблокировано.

Это диагностический source/live gate **внутри незакрытого WEB-18**, не
доказательство действующего канала GPT и не самостоятельный GO.

### Одноразовая read-only сверка тестового ACK (source-only, 22.11.2026)

`web18_pinned_ack_readonly.py` допускает **только** ранее обнаруженный
единственный `Exact Token Reply` и точный SHA-256 его same-project URL
`e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432`.
При одном context, двух исходных вкладках и сохранённых непустых черновиках
создаёт **одну временную третью вкладку**, открывает только этот URL и
сравнивает внутри браузера известный исходный prompt и отдельный точный
`WEB18_OK_7f4e97d3c218`. Атрибуция требует DOM-роли `user` у запроса и
`assistant` у отдельного ACK. Выводит исключительно флаги и ограниченные
счётчики; не экспортирует сообщения, URL, cookie или credentials. В `finally`
закрывает только созданную вкладку и перепроверяет две исходные вкладки,
формы, URL и черновики. При redirect, иной разметке, неуникальности или
неподтверждённом закрытии возвращает HOLD; **повторно выполнять после
неподтверждённого cleanup запрещено**. Никаких click/type/Send, переключения
модели, production release/SQLite/controller. Доказанный тестовый ACK ещё
не равен `TaskInbox → CDP → ACK` и не даёт `TECH_GO`/`POLICY_GO`.

Live owner-admin [#45014216799](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45014216799)
открыл один проверенный по title+SHA URL; `main` присутствовал, но ограниченный
DOM matcher не увидел prompt/ACK (0/0 nodes). Временная вкладка успешно
закрылась, исходные две вкладки/черновики остались неизменны. Это
`PINNED_ACK_HOLD`, **не отрицание существования ответа**: владелец показал
скриншот iOS с исходным prompt и отдельным точным GPT ACK внутри проекта.
URL на снимке не виден, его равенство pinned Netcup URL ещё неизвестно.
Причины расхождения (загрузка, DOM-структура) пока только гипотезы.
Для следующей проверки нужен новый ограниченный source/read-only owner-run,
без Send или просмотра других чатов.

Следующая source-only ревизия того же read-only probe заменяет фиксированную
паузу 1 с на ожидание до 20 с только **известного** prompt и двух появлений
ACK в `body.innerText`. Снаружи появляются лишь ограниченные числовые/логические
свидетельства: сравнение prompt/token в `main`/`body`, длины текста, количество
DOM-сообщений `user/assistant`, document ready и challenge title. Точный
conversation URL повторно сверяется после ожидания; никакой сырой текст или
URL не покидают browser process. PIN подтверждается только прежним строгим
правилом отдельных user/assistant DOM-ролей, не по двум совпадениям в body.

Live owner-admin [#45016191559](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45016191559)
подтвердил `content_wait_met=true` (известный prompt и минимум 2 появления
ACK в видимом `body.innerText`), но затем URL стал отличаться от исходного.
Поэтому текстовые узлы/роли не читались, `conversation_pin_verified=false`;
временная вкладка закрыта, две исходные вкладки и drafts сохранились.
Следующая source-only ревизия возвращает **только** enum класса конечного URL,
логическое равенство chat UUID с исходным разрешённым target и SHA-256
узнаваемого same-chat canonical URL. Запрещено печатать URL, UUID, query,
fragment или содержимое переписки. Доступ к DOM только если конечный URL
содержит **тот же chat UUID** и допустимый project/global route; другие
разговоры/проекты — HOLD без чтения. Даже тот же chat под global URL не даёт
автоматически `conversation_pin_verified` для project-scoped адаптера.

Live [#45018815838](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45018815838)
уточнил: конечный URL — `same_project_variant` **того же chat UUID**, а
проект не изменился. В `main` уже видны исходный whitelisted prompt и отдельный
точный ACK (по 1 text-node, 2 marker occurrences), но **никаких**
`[data-message-author-role]` (`user=0`, `assistant=0`). Это не даёт
безопасно различить реального автора текста; прежний strict role matcher
поэтому возвращает HOLD. Сохранены исходные вкладки/черновики, временная
закрыта, Send не выполнялся. Дальше допустима только узкая read-only
проверка санитизированных предков двух известных text-node и их порядка,
потом staged аттестация новой разметки и canonical project URL; raw content,
URL/UUID/credentials не выводить, чужие чаты и production не трогать.

Для этого следующая source-only ревизия добавляет **один** разрешённый
`structure_observation` только при ровно одном original-prompt-node и одном
standalone-ACK-node на том же chat UUID. В Chromium строятся не более 12
предков для каждого узла; наружу выходят лишь категории tag/role/testid
family/class family и ограниченные счётчики дочерних элементов, а также
относительный порядок двух узлов. Значения атрибутов/тексты/UUID/URL
не экспортируются; родитель Python строго проверяет whitelist enum.
Это диагностические признаки, **не автоматическое доказательство assistant
role**, и не разрешение на новый Send или promoted adapter.

Live owner-admin [#45019908752](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45019908752)
подтвердил разные ветви DOM: известный prompt имеет несколько предков с
category-hint `user`, самостоятельный ACK — с `markdown` и `prose`;
`prompt_before_ack=true`, `same_turn_container=false`. Обе цепочки без
атрибутов `role` и `data-message-author-role`, поэтому старый строгий matcher
всё ещё HOLD. Данные выводились только в виде whitelisted enum, оба исходных
черновика сохранены, временная вкладка закрыта, Send не было. До принятия
нового matcher требуются независимые структурные гарантии message-boundary,
негативные тесты на цитаты/дубли и staged read-only проверка на canonical
project chat. Эти результаты **не разрешают** самостоятельную отправку.

Следующая source-only версия добавляет `ROLE_MATCHER_JS` внутрь прежнего
одноразового read-only pinned ACK probe. Он утверждает роль только при одном
`main`, одном prompt-node и одном ACK-node, двух отдельных видимых
`data-testid=conversation-turn...` и единственном явном
`data-message-author-role` для каждого: `user` у запроса и `assistant` у
ACK. Код, цитата, editor, duplicate, nested/unknown author, URL change в
ходе probe → фиксированный `HOLD`, без retry и Send. Выход — только
`message_pair_verified`, три вспомогательных булевых флага и whitelist
`role_match_reason`; никаких DOM/URL/UUID/сообщений. Старый CDP sender
**не** переключён на этот matcher; проверка его на Netcup **ещё впереди**.
Результаты живой структуры с `user_role_count=assistant_role_count=0`
сами по себе не могут пройти новое требование. Нет `TECH_GO/POLICY_GO`.

Результат первого staged live запуска нового matcher —
[#45026574414](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45026574414),
`PINNED_ACK_HOLD`, `role_match_reason=NO_TURN`: исходный one-message prompt и
отдельный точный ACK найдены вновь, внутри того же project conversation,
но `data-testid=conversation-turn...` и явных `data-message-author-role`
в соответствующей реальной разметке нет. `message_pair_verified=false`,
при этом два исходных draft/URL/tab preserved, temporary tab закрыта,
`browser_send=false`. Принцип default-deny сработал как задумывалось.
Следующая отдельная source-only работа — безопасно исследовать независимые
семантические признаки авторства вокруг двух **уже известных** DOM-узлов;
классы `user`/`markdown`/`prose`, порядок и точное совпадение текста сами
по себе не могут заменить доказательство роли. Production `0.3.11a0`
не менялся, `TECH_GO/POLICY_GO/INTEGRATION_GO` отсутствуют.

Следующий source-only probe исследует только **кнопки внутри эксклюзивных
предков** двух уже известных nodes до их общего родителя: `aria-label/title`
сопоставляются только внутри Chromium с малым закрытым словарём
`copy/edit/good/bad/read_aloud/retry/more`. Наружу идут лишь категории,
ограниченные числа controls/children, boolean author-attribute и coarse layout.
Никаких сырых названий кнопок, HTML, классов, текстов и URL. Это не
приравнивает `copy` к assistant или `edit` к user; только следующий staged
read-only live результат позволит оценить независимость этих сигналов.
Текущий `CDPBrowserPort`, production, SQLite и условие `POLICY_GO` неизменны.

Live sanitized-controls gate [#45027941597](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45027941597)
подтвердил `edit/copy` и coarse right alignment в **пользовательской**
ветви запроса; отдельный ACK — full-width markup без собственных buttons
в десяти проверенных эксклюзивных предках. Это информативная асимметрия,
но не строгий message author contract: явных author/turn attrs нет.
Результат `PINNED_ACK_HOLD/NO_TURN`, оригинальные draft/tabs сохранены,
Send и production writes отсутствовали. Дальнейшее добавление CSS
эвристик как `VERIFIED` без независимого proof запрещено.

Предлагаемое следующее source-only направление — temporal baseline/delta:
надёжно зафиксировать состояние конкретного разговора до единственного
owner-approved Send, затем однозначно привязать новые user/assistant DOM
ветви к тому же task, проверить completion/stream stop и стабильность,
при любых повторениях/цитатах/дрейфе/unknown send вернуть HOLD без auto-retry.
Такой механизм ещё не реализован и не проходил live E2E, и не обходит
требования `TECH_GO/POLICY_GO/INTEGRATION_GO`.

### Temporal source-only contract (22.11.2026; not connected to CDP)

`ai_agent_engine/chatgpt_web_temporal.py` реализует изолированный одноразовый
`TemporalSendCorrelation`: неизменяемый снимок известного разговора/страницы,
уникальные идентификаторы и SHA-256 **целых контейнеров** существующих сообщений,
filled composer с точным SHA-256 prompt, проверенное исключительное владение
агентом и атомарность снимка. После `begin_send_attempt` нет повторного Send;
первый новый контейнер должен иметь SHA ожидаемого исходящего prompt, второй —
быть единственным отдельным ответным кандидатом. Старые контейнеры не могут
исчезнуть/измениться, URL/page scope не может смениться, двойная ветвь и
неизвестный результат клика остаются HOLD. Требуются наблюдавшийся `stop`,
его исчезновение и неизменный SHA ответа минимум `settle_ms`; цитаты,
код, редактор, неизвестная граница сообщения, ошибка UI/lease и любые
неожиданные мутации запрещают положительную аттестацию.

Выход намеренно **только `CANDIDATE/TEMPORAL_PAIR_ONLY`** с SHA и длиной,
без текста ответа; он **не** подтверждает автора, не выдаёт provider ACK и
не даёт `TECH_GO`. `boundary_proven=True`, `atomic_capture=True`, pins и lease
в тестах являются **искусственными допущениями**: доказанного реального
single-evaluate collector для текущего DOM ChatGPT нет. Этот модуль не
подключён к `CDPBrowserPort`, не открывает Chromium, не выполняет Send и
не изменяет production/SQLite. Перед возможным подключением отдельно нужны
проверяемые message boundaries, durable pre-click journal и policy gate.

**Policy check, 22.11.2026:** действующие [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/) (effective 01.01.2026)
запрещают автоматически или программно извлекать Output из потребительского
ChatGPT. Свидетельства владельца о ранее полученном разрешении без
проверяемых условий недостаточно для `POLICY_GO`; новый live Send,
автоматический extraction и production promotion здесь **не разрешались**.

### Atomic temporal DOM collector (source-only follow-up)

`ai_agent_engine/chatgpt_web_temporal_dom.py` теперь содержит
`TEMPORAL_DOM_JS` и строгий Python `capture_temporal_dom`:

- Единственная операция JS собирает **синхронно до первого await** снимок
  `main`, bounded top-level `conversation-turn` с единственным явным
  `user/assistant` region и отдельным `message-body`, composer/stop, exact
  project URL. Только после завершения чтений хеширует замороженный снимок
  через WebCrypto SHA-256; raw strings/URL/role attr наружу не возвращаются.
- Python принимает **строго перечисленные** поля `status/document_sha256/nodes/
  composer_state/composer_sha256/stop_visible`, сверяет допустимые SHA/размеры,
  привязывает их к заранее доверенному task/conversation/lease и создаёт
  неизменяемый `TemporalFrame`. Любые unexpected fields/exception,
  quote/code, скрытая или повторяющаяся ветвь, unknown ancestor, role drift,
  page change → `TemporalCaptureHold`, без повторной отправки.
- `tests/test_chatgpt_web_web18_temporal_dom.py` и
  `tests/fixtures/web18_temporal_dom_harness.js` дают 13 offline сценариев,
  включая сквозную synthetic последовательность collector→temporal candidate.

**Ограничение:** показанный Netcup DOM не имел `conversation-turn` и
`data-message-author-role`; новая реализация **на нём не прошла бы** strict
boundary proof. Реальный Chromium не запускали, никакого браузерного
подключения/Send/ответа/TaskInbox ACK нет. Без нового independently-proven
boundary contract и отдельного `POLICY_GO` нет разрешённого live integration.

### Durable pre-click SQLite journal (source-only follow-up)

`ai_agent_engine/chatgpt_web_temporal_journal.py` — отдельный, не подключённый
к CDP/TaskInbox Linux-only слой сохранения одноразового Send intent. Точный
trusted owner/project/agent/task и уникальные conversation/attempt SHA хранятся
в SQLite вне рабочей task DB; baseline сериализуется **только в SHA-256**.
Каталог 0700, файл 0600, `flock` на всё время владения, проверка inode/schema,
`synchronous=FULL`. На подготовке записывается `ARMED`, непосредственно **до**
любого будущего внешнего клика отдельный caller обязан выполнить и дождаться
commit `begin_send_attempt → UNKNOWN_SEND`. Повтор даже из оставшегося `ARMED`
после crash/restart запрещён, автоматического повторного Send нет. После
доказанного temporal settle можно записать `CANDIDATE` (но не ACK) либо sticky
`HOLD`; ни одна запись не даёт новую попытку или право на live extraction.

`tests/test_chatgpt_web_web18_temporal_journal.py`: 13 offline тестов,
включая `os._exit(37)` между journal commit и имитированным click,
повторные процессы, дубли scope/attempt, wrong identity, file permissions,
symlink/hardlink, неизвестную схему и отсутствие raw response/prompt в DB.
Эта ветвь **не внедрена** в живой transport, не даёт `TECH_GO/POLICY_GO` и не
решает проблему отсутствия independently-proven message boundaries.

### Journaled temporal cycle (source-only follow-up)

`ai_agent_engine/chatgpt_web_temporal_cycle.py` компонует три изолированных
контракта в один offline test-double lifecycle. Перед `arm_once` связывает
`task_id → SHA`, exact ChatGPT Project ID и pinned DOM scope; захватывает
strict synthetic baseline, проверяет уникальный filled composer.
`mark_send_intent` сначала проверяет in-memory age/phase, затем ожидает
`UNKNOWN_SEND` SQLite commit **прежде**, чем возвращает статус PENDING;
никакого Send/click API, токена retry или browser credentials здесь нет.
`observe` берёт следующий bounded synthetic DOM snapshot, persist
`CANDIDATE/TEMPORAL_PAIR_ONLY` только при stop→settle либо sticky `HOLD`
на mismatch/exception/повторе. Crash и reopening после intent не
переармируют task. Это **не** реальный Web E2E и не верифицированный ACK:
пока отсутствуют независимая real-DOM атрибуция и `POLICY_GO`, запускать
unattended ChatGPT Web transport нельзя.

### Crash/race hardening (source-only follow-up)

Журнал теперь отвергает доступ через унаследованный после `fork` fd:
пин `os.getpid()` не даёт дочернему процессу использовать право родителя.
Каждый новый SQLite access дополнительно валидирует приватность файла
(0600), каталога (0700), owner, одно-ссылочный original inode и
`application_id/user_version=AWTJ/1`. Права или schema, изменённые
после открытия, равно как file-swap при живом lock, прекращают обработку.
В тестах отдельно проверяется отказ второго процесса с независимым fd.
Детерминированный перебор 8³=512 synthetic DOM sequences и reopen
после каждого сценария проверяют отсутствие second Send permission и
provider ACK, сохраняя потенциальный результат только `CANDIDATE`.
Ни внешний браузер, ни real ChatGPT messages при этих тестах не читались.

### Independent boundary topology inventory (source-only)

`web18_pinned_ack_readonly.py` дополнен `BOUNDARY_PROBE_JS` поверх уже
закреплённого ограниченного read-only Netcup протокола. Он находит только
единственные известные prompt/standalone ACK text-node в `main`, не выводит
их содержимое и вычисляет на месте LCA и две эксклюзивные child branches:
whitelisted tag family, bounded direct-child count и ancestor depths.
Неизвестный DOM, скопированный/цитируемый токен, скрытые или повторные узлы,
общее дерево без независимых ветвей → redacted HOLD. **Даже успешный
`TOPOLOGY_ONLY` никогда не даёт `boundary_proven`, role proof или ACK.**
URL pin и сохранение исходных вкладок/черновиков проверяются как раньше.
Сценарий двух разных `<p>` внутри *одного* message container специально
доказывает недостаточность topology для авторства: нельзя повышать статус
пока не найден независимый семантический message boundary contract.

### Accessibility-label probe (source-only follow-up)

Подтверждённые live ветви DOM (`div/div`, depth 9/9) дополнены узким
поиском exact `h4/h5/h6.sr-only` accessible speaker headings на каждой
ветви. Сравнение с фиксированными en/ru/uk фразами — только внутри
Chromium; выводом служат enum `user/assistant/none/ambiguous` и
`semantic_label_pair`. Никакой произвольный `aria-label`, DOM text,
сырое имя класса или URL наружу не выходит; quote/code, отсутствующие,
дублированные и переставленные headings не удостоверяют пару.
Даже при `semantic_label_pair=true` это **не** разрешение устанавливать
`boundary_proven`, sender `VERIFIED` либо TaskInbox ACK. Перед решением
нужны live результат и независимая проверка полноты сообщения.
