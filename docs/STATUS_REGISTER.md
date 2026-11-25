# AI Agent Engine — актуальный реестр статусов

25.11.2026. **21/109, текущий 2.12 [ ] PARTIAL / HTTPS LIVE PASS.** Единственный рабочий план — [IMPLEMENTATION_ROADMAP.md](../IMPLEMENTATION_ROADMAP.md).

**25.11.2026 — HTTPS LIVE PASS:** [Netcup admin #45514389515](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389515) at request 058d791b9fdc352d73b204eee13936236abdd5fe: 2194 Linux tests OK (64 skipped); NO_CA_RATE_LIMIT_RECORDED, EXISTING_SERVICE_STARTED, PUBLIC_TRUSTED_IP_TLS_404_PASS, EXISTING_SERVICE_RENEWAL_ENABLED, PASS_REUSED_BINARY_CONFIG_ACCOUNT_AND_STATE. Existing Caddy 2.11.9, public IP TLS via system CA, root/admin/master/agent discovery all 404, local Keycloak and core checked. [CI #45514389567](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389567): Linux 3.11/3.12/3.13 and isolated wheel PASS, Windows FAIL. Server-side trusted IP TLS verified; independent remote HTTPS check still needed (TCP marker had external PASS, web fetch unavailable). HTTPS prerequisite complete, not OAuth or 2.12 acceptance. Candidate realm frontendUrl and re-encrypt proxy renderer/tests now prepared; private master/administration stays local. No public route, credential, or MCP changes in this commit. Exact client/callback still requires actual app management input; one-plugin identity and ordinary-chat wake remain unproved. 21/109.

**Последнее подтверждение 25.11:** личный SCP login восстановлен; actual policy SSH/NTP/default DROP прочитана. Владелец отдельно подтвердил одно INGRESS TCP443 ACCEPT на62.83.131.128/32, SCP сохранил правило; SSH/NTP/default/egress неизменны. [Admin #45513516508](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45513516508) SUCCESS (2188tests/64skips): MATCHED_EXTERNAL_PROBE, PORT_RELEASED, PASS. Внешний клиент получил точный marker, свежий SSH22 PASS. Это supersedes старый ingress BLOCKED ниже; HTTPS/TLS ещё не принят. Подготовлен reuse существующего Caddy с проверкой CA Retry-After и stop/disable rollback, локально10 focused tests PASS, CI/live pending. Новых ACME orders пока не было.

## Предыдущие проверенные факты (до применения443)

Один общий MCP-плагин, единое ядро, dynamic logical agent_id и стабильный ID при смене чата. Per-agent plugins не создавать. Обычные ChatGPT чаты не заменять inference API/Work/Codex. Новых искусственных лимитов нет.

PostgreSQL 17.12, Keycloak 26.8.2, Caddy 2.11.9 уже установлены. Local Keycloak TLS/DB PASS #45505037052. Ничего не переустанавливали. Публичный HTTPS ещё не принят.

- [Server #45510993664](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993664): source/build/SSH gate PASS, 2188 Linux tests OK (64 skipped). Listener 24.11 23:35:15–23:38:15 UTC; NO_MATCHED_PROBE, PORT_RELEASED, HOLD_EXTERNAL_INGRESS_UNVERIFIED. Core/backup/host-check/Keycloak active проверены до и после.
- [External #45510993646](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993646): SSH22_POSITIVE_CONTROL_PASS, EXTERNAL_TCP443_NOT_VERIFIED. Окно 23:33:43–23:40:46 UTC полностью перекрывает listener. Место потери пакетов не измерено. Историческая SCP policy SSH/NTP/default DROP — гипотеза до чтения текущих правил.
- [Exact HEAD CI #45510993670](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993670): Linux 3.11/3.12/3.13, wheel PASS, SDK/HTTP48 OK; real disposable Keycloak signed-token/refresh двух subjects и negative PKCE/client-secret/resource PASS. Windows FAIL4/73, 374 skipped (прежние platform/POSIX причины).
- Подтверждённый probe core 0e04af007375d82daf8f7d3b36c71abb0c784e0b. Свежий общий MCP status IDLE/SHARED_OWNER/conversation_attested=false. Последний отдельно recorded addon 080cb34c58d276efc0bb1d37d941f615a5ec447a, rollback 582532f588e6d29dc087bbc30182fe59de70aa66 с прежними unit arguments; TCP probe addon SHA не измерял.
- Поддерживаемый браузер доступен, Netcup SCP показывает страницу входа. Нужен личный login/2FA владельца, затем actual Firewall rules данного VPS. До ingress/retry проверки Caddy/ACME повторно не запускать. Realm/consent, trusted agent identity через один plugin, stable route binding и supported chat wake ещё не приняты. Другие задачи не начинались.

Main не менялся во время активного admin. Это продолжение меняет только docs; rollback parent 943136bc4a7c9b7a899afa267b0233744fc32168. Runtime/config/credentials/ACL/DB не менялись. [Полные доказательства и точный порядок восстановления](./STAGE2_12_HTTPS_INGRESS.md), [HANDOFF](../HANDOFF.md).

| Этап | Принято / всего | Статус |
|---|---:|---|
| 1. Готовая основа (историческая приёмка) | 10/10 | В прежнем объёме |
| 2. Диспетчер обычных чатов — текущий этап | 11/22 | PARTIAL, текущий |
| 3. Архитектура и права | 0/8 | Открыт; прежние наработки сохранены |
| 4. Постоянный оркестратор | 0/11 | Открыт; прежние наработки сохранены |
| 5. Единое хранилище секретов | 0/7 | Открыт; прежние наработки сохранены |
| 6. Общение, диагностика и QA | 0/11 | Открыт; прежние наработки сохранены |
| 7. Интеграции и рабочая панель | 0/12 | Открыт; прежние наработки сохранены |
| 8. Память, школа и университет | 0/14 | Открыт; прежние наработки сохранены |
| 9. Пилот и приёмка | 0/9 | Открыт; прежние наработки сохранены |
| 10. Финальный город агентов | 0/5 | Открыт; прежние наработки сохранены |

## История

2.1–2.11 приняты только в указанном offline/synthetic объёме; это не production Send/ACK или живая смена чата. Прежние pilot transports сохраняются как резерв, не являются identity общего плагина. Исходные чаты/черновики сохранять, uncertain create не повторять.

[Immutable предыдущий реестр](https://github.com/vl-ktk/ai-agent-engine/blob/943136bc4a7c9b7a899afa267b0233744fc32168/docs/STATUS_REGISTER.md) сохраняет полные детали проверок, prior CI и промежуточные состояния. Его устаревшие фразы «AS не установлен» и старый addon SHA не описывают текущую установку. [Исходный исторический реестр](https://github.com/vl-ktk/ai-agent-engine/blob/545ee435eb4bcd9f4315e7bbd48679072b95392a/docs/STATUS_REGISTER.md). Старые группы не повышены до новой live приёмки.


**25.11.2026:** admin [#45517040918](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45517040918) SUCCESS: 2198 tests OK (64 skipped), actual Caddy candidate validation PASS, local Keycloak and HTTPS preserved; CI [#45517040871](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45517040871) Linux/wheel PASS, Windows FAIL. Signed synthetic OAuth profiles on existing runtime writer PASS. Exact realm builder/RFC9207 callback fixture updated, CI pending. Existing plugin 1.0.0 OAuth management fields not exposed by available tools, browser context unavailable; no live realm/client or route activation. Owner clarified use own permitted send-only browser dispatcher, not native MCP Events; supported actual chat activation still needs evidence. 21/109.


**25.11.2026 — OAuth realm LIVE PASS:** [Netcup admin #45519131800](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45519131800) 2198 Linux tests OK (64 skips), client secret root-only, realm import/local discovery/public JWKS PASS, master/admin/MCP not exposed. Actual owner-confirmed provided-client setup and callback registered. [CI #45519131792](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45519131792) all Linux/wheel PASS, Windows FAIL. Public /mcp still 404. Added source-only private CLI opt-in on existing runtime writer, separate exact MCP/metadata Caddy routes, no implicit agent grants, CLI HTTP smoke; CI pending. Need live addon inventory, rollout with exact current release/rollback, Keycloak users and verified subject grants, private secret transfer to owner UI, actual two profiles and permitted send-only dispatcher proof. No changes to existing MCP or public MCP routes yet. 2.12 PARTIAL 21/109.


**25.11.2026 — LIVE public MCP rollout PASS:** [Netcup #45573272247](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45573272247) 2200 Linux tests OK (65 skips), actual Caddy validation, local legacy/OAuth and public discovery/auth negatives PASS. Addon ca406a95ee48cd24a7ec9daeda591fe242d8043e, rollback 080cb34c58d276efc0bb1d37d941f615a5ec447a; core unchanged 0e04af007375d82daf8f7d3b36c71abb0c784e0b. All three tunnels active; Chromium inactive, untouched. CI #45573272130 isolated wheel/Keycloak and Linux 3.11/3.13 PASS; 3.12 separate controller heartbeat fixture error, Windows FAIL. No real users or grants yet. New owner-requested profile provisioning candidate uses temporary local Keycloak service admin, root-only profile credentials, exact public PKCE login/refresh for two real logical users, checks signed subject equals created user, stops existing writer only for initial scoped grants, verifies real profile and cross-role denial through public MCP, removes temporary admin; no actual ChatGPT callback or sends. Exact scope agent.mailbox without openid added to real CI fixture; result pending. Keep old plugin. Need actual two ChatGPT profile logins and dispatcher proof; owner must enter existing secret privately in UI, no credentials in chat. 2.12 PARTIAL 21/109.
