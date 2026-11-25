"""Phase 2: delete only retired, dedicated Keycloak infrastructure.

Owner requested permanent removal. Do not read secrets, alter the shared
application database, remove general OS packages, or change the MCP release.
Preflight every target before irreversible deletion. No automatic rollback
of the intentionally deleted Keycloak database or credentials.
"""
import grp
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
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
KEEP = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-web18-chromium.service", UNIT, *TUNNELS)
PGDATA = Path("/var/lib/postgresql/17/aekeycloak")
PGCONF = Path("/etc/postgresql/17/aekeycloak")
EDGE_STATE = Path("/var/lib/ae-oauth-edge")
EDGE_PRIVATE = Path("/var/lib/private/ae-oauth-edge")
DIRS = tuple(map(Path, ("/opt/ae-keycloak", "/etc/ae-keycloak", "/var/lib/ae-keycloak",
                       "/opt/ae-oauth-edge", "/etc/ae-oauth-edge", str(EDGE_PRIVATE))))
UNIT_FILES = tuple(Path("/etc/systemd/system") / u for u in (EDGE, KC))
OAUTH_CONFIG = STATE / "agent-oauth.json"
TRACE_TIMER = "aie-oauth-status-trace-restore"


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def report(code):
    print("KEYCLOAK_PURGE " + code, flush=True)


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def present(path):
    return os.path.lexists(path)


def validate_cluster(rows):
    matches = [x.split() for x in rows if x.split()[:2] == ["17", "aekeycloak"]]
    need(len(matches) == 1, "DEDICATED_CLUSTER_COUNT_HOLD")
    row = matches[0]
    need(len(row) >= 7 and row[:5] == ["17", "aekeycloak", "15432", "down", "postgres"]
         and row[5] == str(PGDATA), "DEDICATED_CLUSTER_PATH_HOLD")


def validate_target(path, *, directory, required=False):
    if not present(path):
        need(not required, "REQUIRED_TARGET_ABSENT")
        return
    # Reject symlinked parents, mountpoints, and unexpected file types.
    need(path.resolve() == path, "TARGET_SYMLINK_HOLD")
    mode = path.lstat().st_mode
    need(stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode), "TARGET_TYPE_HOLD")
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    for row in mounts:
        mount = row.split()[4]
        need(mount != str(path) and not mount.startswith(str(path) + "/"), "TARGET_MOUNT_HOLD")


def main():
    base = load("web18_authorized_project_bind")
    auth = load("stage2_12_activate_mailbox_auth")
    rollout = load("web18_mail_runtime_rollout")
    tunnel = load("stage2_12_connect_agent_tunnels")
    edge = load("stage2_12_keycloak_https_edge")
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE, "REQUEST_HOLD")
    need(os.readlink(ROOT / "current") == "releases/" + CORE and
         os.readlink(APP / "current") == "releases/" + ADDON, "RELEASE_CHANGED")
    ctl = lambda *a: base.external(["/usr/bin/systemctl", *a], timeout=90)
    def value(unit, prop):
        return ctl("show", "--property=" + prop, "--value", unit).decode().strip()
    active = base.system_active
    before = {u: active(u) for u in KEEP}
    need(all(before[u] for u in ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer",
                                  UNIT, TUNNELS[0])), "PRIVATE_BASELINE_HOLD")
    need(not any(active(u) for u in (EDGE, KC, DB, TRACE_TIMER + ".timer", TRACE_TIMER + ".service")),
         "RETIRED_SERVICE_ACTIVE")
    need(not present(Path("/run/aie-oauth-status-trace")) and
         not present(Path("/run/systemd/system/ae-oauth-edge.service.d/90-aie-status-trace.conf")),
         "TRACE_NOT_RESTORED")
    for u in (EDGE, KC):
        need(value(u, "UnitFileState") == "disabled" and not value(u, "DropInPaths"), "RETIRED_UNIT_HOLD")
    raw = auth.unit_bytes(auth.UNIT_PATH)
    need([x for x in raw.decode().splitlines() if x.startswith("ExecStart=")] == [auth.AUTH_EXEC],
         "PRIVATE_UNIT_HOLD")
    need(not value(UNIT, "DropInPaths"), "PRIVATE_OVERRIDE_HOLD")
    routes = rollout.fingerprint()
    def verify_private():
        base.http_health()
        base.mcp_idle(APP / "current/venv/bin/python")
        for u, port in zip(TUNNELS, (9382, 9383, 9384)):
            if before[u]:
                tunnel.ready(port, attempts=5)
        need(all(active(u) == before[u] for u in KEEP) and rollout.fingerprint() == routes
             and auth.unit_bytes(auth.UNIT_PATH) == raw
             and os.readlink(ROOT / "current") == "releases/" + CORE
             and os.readlink(APP / "current") == "releases/" + ADDON, "PRIVATE_PRESERVATION_HOLD")
    def cluster_rows():
        return base.external(["/usr/bin/pg_lsclusters", "--no-header"], timeout=15).decode().splitlines()
    validate_cluster(cluster_rows())
    validate_target(PGDATA, directory=True, required=True)
    validate_target(PGCONF, directory=True, required=True)
    need(not (PGDATA / "pg_wal").is_symlink() and
         (PGDATA / "pg_tblspc").is_dir() and not (PGDATA / "pg_tblspc").is_symlink() and
         not any((PGDATA / "pg_tblspc").iterdir()), "EXTERNAL_PG_STORAGE_HOLD")
    for p in DIRS:
        validate_target(p, directory=True, required=p in DIRS[:2] or p in DIRS[3:5])
    for p in (*UNIT_FILES, OAUTH_CONFIG):
        validate_target(p, directory=False, required=True)
    need(UNIT_FILES[0].read_text() == edge.render_unit(), "EDGE_UNIT_CHANGED")
    source_unit = Path(__file__).resolve().parents[2] / "infra/keycloak/ae-keycloak.service"
    need(UNIT_FILES[1].read_bytes() == source_unit.read_bytes(), "KEYCLOAK_UNIT_CHANGED")
    if present(EDGE_STATE):
        if EDGE_STATE.is_symlink():
            need(EDGE_STATE.resolve() == EDGE_PRIVATE and EDGE_PRIVATE.is_dir(), "EDGE_LINK_HOLD")
        else:
            validate_target(EDGE_STATE, directory=True)
            need(not present(EDGE_PRIVATE), "EDGE_DUAL_STATE_HOLD")
    user = pwd.getpwnam("ae-keycloak")
    group = grp.getgrnam("ae-keycloak")
    need(user.pw_gid == group.gr_gid and user.pw_dir == "/nonexistent"
         and user.pw_shell == "/usr/sbin/nologin" and not set(group.gr_mem) - {"ae-keycloak"}
         and not any(u.pw_gid == group.gr_gid and u.pw_name != user.pw_name for u in pwd.getpwall()),
         "SERVICE_ACCOUNT_HOLD")
    # The prior job installed this dedicated cluster for Keycloak alone.
    # Never drop any other cluster or use package-wide PostgreSQL removal.
    verify_private()
    base.compare_main()
    validate_cluster(cluster_rows())
    need(not any(active(u) for u in (EDGE, KC, DB)), "RETIRED_SERVICE_RACE")
    report("ALL_EXACT_TARGETS_PREFLIGHT_PASS")
    base.external(["/usr/bin/pg_dropcluster", "17", "aekeycloak"], timeout=120)
    need(not any(x.split()[:2] == ["17", "aekeycloak"] for x in cluster_rows())
         and not present(PGDATA) and not present(PGCONF), "CLUSTER_PURGE_HOLD")
    report("DEDICATED_CLUSTER_PURGED")
    for p in UNIT_FILES:
        p.unlink()
    ctl("daemon-reload")
    if present(EDGE_STATE):
        if EDGE_STATE.is_symlink():
            EDGE_STATE.unlink()
        else:
            shutil.rmtree(EDGE_STATE)
    for p in DIRS:
        if present(p):
            shutil.rmtree(p)
    OAUTH_CONFIG.unlink()
    need(not any(present(p) for p in (*DIRS, *UNIT_FILES, EDGE_STATE, OAUTH_CONFIG)), "FILES_PURGE_HOLD")
    report("DEDICATED_FILES_PURGED")
    base.external(["/usr/sbin/userdel", "ae-keycloak"], timeout=30)
    try:
        grp.getgrnam("ae-keycloak")
    except KeyError:
        pass
    else:
        base.external(["/usr/sbin/groupdel", "ae-keycloak"], timeout=30)
    try:
        pwd.getpwnam("ae-keycloak")
    except KeyError:
        pass
    else:
        raise RuntimeError("USER_STILL_PRESENT")
    report("SERVICE_ACCOUNT_PURGED")
    verify_private()
    base.compare_main()
    report(json.dumps({"status": "PHASE2_PASS", "core": CORE, "addon": ADDON,
                       "dedicated_database_deleted": True, "dedicated_files_deleted": True,
                       "private_mcp_preserved": True, "routes_preserved": True,
                       "shared_os_packages_retained": True}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        report("HOLD_" + (code if re.fullmatch(r"[A-Z0-9_]{1,100}", code) else type(exc).__name__))
        raise SystemExit(1) from None
