"""Phase 1 of owner-approved Keycloak retirement.

Close the dedicated public OAuth edge before detaching OAuth from the
existing authenticated private MCP. Preserve its release, private credentials,
route database and prior tunnel states. Do not delete anything yet: test
the independent private access first, with reversible service changes.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "0aaa709b60173dc752951143badb7617ebab4245"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
EDGE = "ae-oauth-edge.service"
KC = "ae-keycloak.service"
DB = "postgresql@17-aekeycloak.service"
TUNNELS = ("ae-web18-tunnel.service", "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")
KEEP = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-web18-chromium.service")
FLAG = " --agent-oauth-config-file " + str(STATE / "agent-oauth.json")


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def report(code):
    print("KEYCLOAK_RETIRE " + code, flush=True)


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def detach(raw, auth_exec):
    lines = raw.decode("utf-8").splitlines()
    need([x for x in lines if x.startswith("ExecStart=")] == [auth_exec + FLAG], "EXACT_EXEC_HOLD")
    need(lines.count("User=ae-runtime") == 1 and lines.count("Group=ae-runtime") == 1,
         "RUNTIME_IDENTITY_HOLD")
    need(raw.count(FLAG.encode()) == 1 and (auth_exec + FLAG + "\n").encode() in raw,
         "UNIT_FORMAT_HOLD")
    return raw.replace((auth_exec + FLAG + "\n").encode(), (auth_exec + "\n").encode(), 1)


def main():
    base = load("web18_authorized_project_bind")
    auth = load("stage2_12_activate_mailbox_auth")
    tunnel = load("stage2_12_connect_agent_tunnels")
    rollout = load("web18_mail_runtime_rollout")
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE, "REQUEST_HOLD")
    need(os.readlink(ROOT / "current") == "releases/" + CORE and
         os.readlink(APP / "current") == "releases/" + ADDON, "RELEASE_CHANGED")
    ctl = lambda *a: base.external(["/usr/bin/systemctl", *a], timeout=90)
    def value(unit, prop):
        return ctl("show", "--property=" + prop, "--value", unit).decode().strip()
    active = base.system_active
    python = APP / "current/venv/bin/python"
    raw = auth.unit_bytes(auth.UNIT_PATH)
    desired = detach(raw, auth.AUTH_EXEC)
    before = {u: active(u) for u in (*KEEP, *TUNNELS, UNIT, EDGE, KC, DB)}
    need(all(before[u] for u in (*KEEP[:3], UNIT, EDGE, KC, DB, TUNNELS[0])), "BASELINE_SERVICES_HOLD")
    for u in (UNIT, EDGE, KC):
        need(value(u, "FragmentPath") == "/etc/systemd/system/" + u and
             not value(u, "DropInPaths"), "UNIT_OVERRIDE_HOLD")
    for u in (EDGE, KC, DB):
        for prop in ("RequiredBy", "BoundBy", "ConsistsOf"):
            need(set(value(u, prop).split()) <= {EDGE, KC, DB}, "UNEXPECTED_DEPENDENCY_HOLD")
    enabled = {u: value(u, "UnitFileState") for u in (EDGE, KC)}
    need(all(x in ("enabled", "disabled") for x in enabled.values()), "ENABLE_STATE_HOLD")
    listing = base.external(["/usr/bin/pg_lsclusters", "--no-header"], timeout=15).decode().splitlines()
    rows = [x.split() for x in listing if x.split()[:2] == ["17", "aekeycloak"]]
    need(len(rows) == 1 and rows[0][:4] == ["17", "aekeycloak", "15432", "online"]
         and rows[0][5] == "/var/lib/postgresql/17/aekeycloak", "DEDICATED_DB_HOLD")
    # No database reads or writes, credential reads or exports in this script.
    # Existing MCP acceptance probe uses its established local authenticated client
    # and emits only the fixed PASS marker.
    routes = rollout.fingerprint()
    def probe():
        base.http_health()
        base.mcp_idle(python)
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": str(STATE)}
        out = base.external(["/usr/sbin/runuser", "-u", "ae-runtime", "--", str(python),
                             "-I", "-c", auth.PROBE], env=env, timeout=100)
        need(out.strip() == b"MAILBOX_AUTH_LOCAL_3_PASS", "PRIVATE_AUTH_HOLD")
    def restore_tunnels():
        for u, port in zip(TUNNELS, (9382, 9383, 9384)):
            if before[u] and not active(u):
                ctl("start", u)
            need(active(u) == before[u], "TUNNEL_STATE_HOLD")
            if before[u]:
                tunnel.ready(port, attempts=45)
    def preserved():
        need(os.readlink(ROOT / "current") == "releases/" + CORE and
             os.readlink(APP / "current") == "releases/" + ADDON and
             rollout.fingerprint() == routes and all(active(u) == before[u] for u in KEEP),
             "PRESERVATION_HOLD")
    base.compare_main()
    probe()
    restore_tunnels()
    preserved()
    report("PRIVATE_BASELINE_PASS")
    base.compare_main()
    need(auth.unit_bytes(auth.UNIT_PATH) == raw, "UNIT_CHANGED")
    edge_stopped = unit_stopped = unit_changed = kc_stopped = db_stopped = False
    try:
        edge_stopped = True
        ctl("disable", "--now", EDGE)
        need(not active(EDGE), "PUBLIC_EDGE_STILL_ACTIVE")
        unit_stopped = True
        ctl("stop", UNIT)
        need(not active(UNIT), "WRITER_STILL_ACTIVE")
        auth.replace_unit(auth.UNIT_PATH, raw, desired)
        unit_changed = True
        ctl("daemon-reload")
        ctl("start", UNIT)
        restore_tunnels()
        probe()
        preserved()
        kc_stopped = True
        ctl("disable", "--now", KC)
        db_stopped = True
        ctl("stop", DB)
        need(not any(active(u) for u in (EDGE, KC, DB)), "RETIRED_SERVICE_ACTIVE")
        need(all(value(u, "UnitFileState") == "disabled" for u in (EDGE, KC)), "AUTOSTART_HOLD")
        # The cluster may auto-start on reboot until the separate, reviewed purge.
        base.compare_main()
        probe()
        restore_tunnels()
        preserved()
        need(auth.unit_bytes(auth.UNIT_PATH) == desired, "FINAL_UNIT_HOLD")
        report(json.dumps({"status": "PHASE1_PASS", "core": CORE, "addon": ADDON,
                           "public_oauth_disabled": True, "keycloak_stopped": True,
                           "dedicated_db_stopped": True, "private_mcp_preserved": True,
                           "routes_preserved": True, "tunnels_preserved": True,
                           "files_deleted": False, "db_autostart_not_changed": True}, sort_keys=True))
    except BaseException:
        # Restore the exact previous unit and service state. Never reopen the
        # edge unless its original protected MCP is back and validated.
        if db_stopped:
            ctl("start", DB)
        if kc_stopped:
            if enabled[KC] == "enabled":
                ctl("enable", KC)
            ctl("start", KC)
        if unit_stopped:
            ctl("stop", UNIT)
            if unit_changed:
                auth.replace_unit(auth.UNIT_PATH, desired, raw)
                ctl("daemon-reload")
            ctl("start", UNIT)
            restore_tunnels()
            probe()
        if edge_stopped:
            if enabled[EDGE] == "enabled":
                ctl("enable", EDGE)
            ctl("start", EDGE)
        report("ROLLBACK_SERVICE_STATE_RESTORED")
        raise


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        report("HOLD_" + (code if re.fullmatch(r"[A-Z0-9_]{1,100}", code) else type(exc).__name__))
        raise SystemExit(1) from None
