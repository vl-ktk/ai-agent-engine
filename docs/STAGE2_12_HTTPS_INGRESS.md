# 25.11.2026 — current ingress LIVE PASS

**25.11.2026 — HTTPS LIVE PASS:** [Netcup admin #45514389515](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389515) at request 058d791b9fdc352d73b204eee13936236abdd5fe: 2194 Linux tests OK (64 skipped); NO_CA_RATE_LIMIT_RECORDED, EXISTING_SERVICE_STARTED, PUBLIC_TRUSTED_IP_TLS_404_PASS, EXISTING_SERVICE_RENEWAL_ENABLED, PASS_REUSED_BINARY_CONFIG_ACCOUNT_AND_STATE. Existing Caddy 2.11.9, public IP TLS via system CA, root/admin/master/agent discovery all 404, local Keycloak and core checked. [CI #45514389567](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45514389567): Linux 3.11/3.12/3.13 and isolated wheel PASS, Windows FAIL. Server-side trusted IP TLS verified; independent remote HTTPS check still needed (TCP marker had external PASS, web fetch unavailable). HTTPS prerequisite complete, not OAuth or 2.12 acceptance. Candidate realm frontendUrl and re-encrypt proxy renderer/tests now prepared; private master/administration stays local. No public route, credential, or MCP changes in this commit. Exact client/callback still requires actual app management input; one-plugin identity and ordinary-chat wake remain unproved. 21/109.


Owner completed SCP login. Actual policy386818 was assigned only to VPS v2202611460959561466, with SSH22/NTP and implicit incoming DROP;443 absent. After explicit action-time confirmation, added one INCOMING TCP ACCEPT source/sourceport any (empty fields), destination62.83.131.128/32, port443. SCP success toast and saved rule observed. Other rules and egress preserved,80 not opened. Initial literal '*' input rejected by validation, corrected before successful save.

Post-save fresh SSH22 PASS. [Owner admin #45513516508](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45513516508) SUCCESS at request6a4df89b5714633d6c0ca86618b547d1d5834467/source93cf21236c2c4d74234cae1e0351b086fda4f472: 2188Linux tests OK (64 skipped), listener23:53:43.329 UTC, matched external marker23:53:43.415, port released/PASS23:53:43.461. Windows-host external client obtained exact reply, its clock23:53:44.154 UTC. Core unchanged, Keycloak/core timers active before/after. No ACME in probe. [Machine-readable verified receipt](../ops/evidence/stage2_12_tcp443.json).

Public TLS is still pending. Reviewed resume candidate reuses installed Caddy2.11.9 and exact existing404 config/unit/state, checks actual CA Retry-After before one start, validates system-trusted TLS and denied admin/master/realm paths, enables renewal only after checks. Unknown/future CA retry deadline HOLD. Failure stop/disable only dedicated edge; do not reinstall or reset account/state. Local10 focused tests PASS; exact source CI/live run still required. 2.12 remains PARTIAL21/109; OAuth identity/wake not accepted.

Firewall rollback removes only newly added HTTPS443 rule, preserves SSH/NTP/default/egress and verifies fresh SSH. Source rollback parent6a4df89b5714633d6c0ca86618b547d1d5834467; binaries/DB untouched. The earlier diagnosis and login blocker below are historical, superseded by this result.

---

# 2.12 — HTTPS ingress: verified result and recovery boundary

Date: 25.11.2026 Europe/Bucharest; timestamps below are 24.11.2026 UTC.
Source/request HEAD: `943136bc4a7c9b7a899afa267b0233744fc32168`.
Current task remains **2.12 [ ] PARTIAL / public ingress BLOCKED**, total **21/109**.

## Two completed runs

| Evidence | Actual result |
|---|---|
| [Server admin #45510993664](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993664) | Failed after a successful source/build/SSH gate; `LISTENER_READY` 23:35:15.655, `NO_MATCHED_PROBE` 23:38:15.826, `PORT_RELEASED` 23:38:15.862, `HOLD_EXTERNAL_INGRESS_UNVERIFIED`. |
| [External probe #45510993646](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993646) | Fresh SSH banner: `SSH22_POSITIVE_CONTROL_PASS` 23:33:43.590. TCP443 retries continued until `EXTERNAL_TCP443_NOT_VERIFIED` 23:40:46.789. |

The external retry window contains the entire three-minute server listener
window. This is not simply a probe scheduled before the listener existed.
The marker roundtrip was not observed; neither script measured a packet drop
location. Current Netcup SCP policy has **not** yet been inspected, so an
upstream firewall remains a supported diagnosis, not a proven current rule dump.

The admin script checked core symlink
`0e04af007375d82daf8f7d3b36c71abb0c784e0b` and active controller, backup timer,
host-check timer and Keycloak both before and after the listener. Caddy was
inactive at entry; TCP443 was released at exit. It did not start Caddy, issue an
ACME order, change firewall/credentials, or proxy Keycloak.

The request selected source `8e8be68e93f221e07586fe8b5376795d45be3c88` and
`stage2_12_https_ingress_probe.py` SHA256
`ac60a5aa71771695a8bb39f4168da56bcbf40cbaa62550265dd492ac9238bc6c`.
Its Linux admin gate passed **2188 tests (64 skipped)**. Administrative work
was complete before this documentation update; main was left unchanged while
it was active.

## Current known installation and limits of the observation

PostgreSQL **17.12**, Keycloak **26.8.2** and Caddy **2.11.9** are already installed.
Keycloak local TLS/database acceptance passed [#45505037052](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45505037052).
No component was reinstalled in this continuation. Earlier [HTTPS diagnosis
#45508416947](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45508416947)
found no public certificate and ACME connection/challenge/rate-limit categories.
Do not restart issuance merely to reproduce the failure.

Existing shared MCP was checked read-only during this continuation:
`IDLE`, `SHARED_OWNER`, `conversation_attested=false`. This confirms the
existing control channel responds; it does not confirm per-agent OAuth,
ordinary-chat activation, or deployed SHA. The last separately recorded addon
SHA is `080cb34c58d276efc0bb1d37d941f615a5ec447a`, rollback
`582532f588e6d29dc087bbc30182fe59de70aa66` with the original service arguments.
The addon symlink was not re-read by the TCP probe.

Exact HEAD [CI #45510993670](https://github.com/vl-ktk/ai-agent-engine/actions/runs/45510993670):
Linux Python 3.11/3.12/3.13 and isolated wheel PASS, 48 mandatory SDK/HTTP tests
PASS, actual disposable Keycloak two-subject signed-token/refresh fixture PASS.
Windows FAIL: 4 failures, 73 errors, 374 skipped (POSIX modules and existing
platform assumptions). Do not describe the whole CI as green.

## Specific remaining owner action

The supported browser is available again. Opening the real Netcup SCP reached
**SCP | Login** at `https://www.servercontrolpanel.de/`; no authenticated SCP
session was available. No password, 2FA, reset or firewall change was performed.
The owner must complete the personal login/2FA in that page. Do not request a
password in chat or change authentication credentials to work around this.

Then inspect **only** VPS `v2202611460959561466` / `62.83.131.128` → Firewall.
The [historical live policy](../infra/firewall/NETCUP_SCP_ROLLOUT.md) allowed
TCP22 and NTP replies with implicit incoming DROP. Check the current rule list
and whether any HTTPS rule already exists before proposing an edit.

If absent, the narrowly prepared change is one **INGRESS / TCP / ACCEPT** rule:
source any, source port any, destination this VPS IPv4, destination port **443**.
Preserve SSH, NTP, defaults, other policies and egress; do not open port 80 or
disable the firewall. A security-sensitive browser access change requires
action-time confirmation under the computer-use confirmation policy, distinct
from the existing general production authorization. First prepare and inspect
the concrete rule. [Official Netcup firewall documentation](https://www.netcup.com/en/helpcenter/documentation/server/firewall).

After a saved rule is confirmed, repeat the bounded non-ACME marker probe with
overlapping server/external windows and a fresh SSH positive control. Reuse the
installed Caddy only after ingress passes and actual ACME retry timing has been
checked. Preserve issuer/account state and honor Retry-After; do not weaken TLS
verification, rotate accounts or use a different CA to evade a limit.
[Caddy retry behavior](https://caddyserver.com/docs/automatic-https#errors).

Public HTTPS is only a prerequisite: exact provided OAuth client/callback,
private realm provisioning, two trusted logical identities through **one common
plugin**, stable agent_id/route binding and supported ordinary-chat activation
remain acceptance work in 2.12. Do not create per-agent plugins or claim this
network check accepts identity/wake. Other roadmap tasks were not started.

## Rollback

This continuation changed documentation only; source rollback is the parent
`943136bc4a7c9b7a899afa267b0233744fc32168` (revert the documentation commit).
The diagnostic socket was already closed. No runtime/configuration/DB restore
is required. If a future approved TCP443 rule must be rolled back, remove only
that newly added rule and save, verify fresh SSH, stop the dedicated edge if it
was started, retain its installed binaries/state and the local Keycloak/DB.
