# 25.11.2026 — только 2.12: TCP443 не подтверждён; нужен личный вход в SCP

**21/109, 2.12 [ ] PARTIAL / public ingress BLOCKED.** Один общий MCP-плагин, динамические logical agent_id, единое ядро; per-agent plugins не создавать. После фактической приёмки 2.12 владелец поручил продолжать план последовательно без нового «Давай». До этого других пунктов не начинать.

Прочитаны актуальные AGENTS, roadmap, HANDOFF, STATUS_REGISTER. Источник 943136bc4a7c9b7a899afa267b0233744fc32168; main во время активного admin не менялся. Оба порученных run завершены:

- [#45510993664 server](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993664) FAILURE после успешного source/build/SSH gate, 2188 Linux tests OK (64 skipped). LISTENER_READY 23:35:15.655 UTC, NO_MATCHED_PROBE 23:38:15.826, PORT_RELEASED 23:38:15.862, HOLD_EXTERNAL_INGRESS_UNVERIFIED.
- [#45510993646 external](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993646) FAILURE: SSH22_POSITIVE_CONTROL_PASS 23:33:43.590 UTC, EXTERNAL_TCP443_NOT_VERIFIED 23:40:46.789. UTC date 24.11, local date 25.11. Внешнее окно полностью перекрывает listener; это не простой рассинхрон запуска. Место потери пакетов не измерено.

Netcup probe подтвердил core symlink 0e04af007375d82daf8f7d3b36c71abb0c784e0b и active controller/backup/host-check/Keycloak до и после. Caddy inactive, TCP443 освобождён. ACME/firewall/config/credential изменений не было. Уже установленные PostgreSQL 17.12, Keycloak 26.8.2, Caddy 2.11.9 не переустанавливались. Local TLS/DB PASS #45505037052; предыдущий HTTPS diagnosis #45508416947: zero certs и ACME connection/challenge/rate-limit категории.

Свежий общий MCP status IDLE/SHARED_OWNER/conversation_attested=false. Это доступ к control channel, не agent identity/wake. Последний отдельно recorded addon 080cb34c58d276efc0bb1d37d941f615a5ec447a, rollback 582532f588e6d29dc087bbc30182fe59de70aa66 с прежними unit arguments; TCP probe addon SHA не читал. Исторические pilot tunnels/credentials сохранять, не отключать, не перевыпускать, новых agent plugins не создавать.

CI точного HEAD #45510993670: Linux 3.11/3.12/3.13, wheel PASS; mandatory SDK/HTTP48 OK; реальный disposable Keycloak signed-token/refresh двух subjects и negative PKCE/client-secret/resource PASS. Windows FAIL4/73, 374 skips — прежние POSIX/platform причины. Весь CI не зелёный.

**Конкретный блокер:** поддерживаемый CUA browser вновь доступен; открыта реальная https://www.servercontrolpanel.de/ , страница SCP | Login, authenticated session нет. Пароль/2FA не вводились, auth не менялась. Нужен личный login/2FA владельца в этой вкладке; пароль в чат не нужен. Текущие SCP rules не прочитаны. Историческая applied policy только SSH22/NTP с incoming DROP — сильная гипотеза, не свежий rule dump.

**После возврата доступа:** только VPS v2202611460959561466 / 62.83.131.128 → Firewall, прочитать current rules. Если443 отсутствует, подготовить одну INGRESS TCP ACCEPT destination443 rule этого VPS, сохранить SSH/NTP/default/egress. Security-sensitive browser edit требует action-time confirmation по computer-use policy: это не повторный общий production запрос. Не открывать80/не отключать firewall. После saved rule: overlapping bounded marker probe + fresh SSH, затем reuse установленного Caddy с фактической Retry-After проверкой. До ingress/retry PASS ACME не запускать; не менять аккаунты/CA ради обхода лимитов.

Exact provided OAuth client/callback, private realm/consent, trusted two-agent identity в одном общем plugin, stable route binding и supported ordinary-chat wake остаются критериями этого же2.12. HTTPS сам их не закрывает. Все факты/точный rollback: [доказательства](./docs/STAGE2_12_HTTPS_INGRESS.md). Roadmap и STATUS_REGISTER синхронизированы, исторические детали сохранены immutable ссылкой.

Это продолжение меняет docs, без runtime/config/DB/secrets/ACL. Source rollback parent943136bc4a7c9b7a899afa267b0233744fc32168; runtime rollback не нужен. Рабочая копия ../ai-agent-engine-https-2-12, ветка codex/stage-2-12-https-recovery. Чужие dirty workspaces не тронуты. Старая локальная untracked activation script из прежнего захода не использовалась/не публиковалась; separate-plugin путь отменён владельцем.

[Предыдущий HANDOFF](https://github.com/vl-ktk/ai-agent-engine/blob/943136bc4a7c9b7a899afa267b0233744fc32168/HANDOFF.md).
