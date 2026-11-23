"""WEB-18 bounded live MCP-service restart, one approved owner test task only.

Requires source-pinned Netcup owner-admin channel. No kernel/VPS reboot, no
tunnel/Chromium restart, no database writes by this script, no browser commands,
no credentials or URLs printed. Refuses every unexpected live precondition.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import build_opener, ProxyHandler

CORE = Path("/opt/ai-agent-engine/current")
ADDON = Path("/opt/ai-agent-engine/web18-mcp/current")
DB = Path("/var/lib/ai-agent-engine/web18-mcp/tasks.sqlite")
EXPECTED_ADDON = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
EXPECTED_TASK = "task_d9a1dca195394fcd89988460af785cf2"
OPEN_OP = "web18_restart_open_test_01"
CLOSE_OP = "web18_restart_close_test_01"
MCP = "ae-web18-browser.service"
TUNNEL = "ae-web18-tunnel.service"
CHROME = "ae-web18-chromium.service"
OPENER = build_opener(ProxyHandler({}))


def systemctl(verb, service=None):
    if verb not in ("is-active", "is-enabled", "show", "restart", "start"):
        raise ValueError("UNREVIEWED_SYSTEMCTL_OPERATION")
    if service not in (MCP, TUNNEL, CHROME):
        raise ValueError("UNREVIEWED_UNIT")
    if verb in ("restart", "start") and service != MCP:
        raise ValueError("ONLY_MCP_MAY_RESTART")
    args = ["/usr/bin/systemctl", verb]
    if verb == "show":
        args.extend(["--property=MainPID", "--value"])
    elif verb in ("is-active", "is-enabled"):
        args.append("--quiet")
    args.append(service)
    return subprocess.run(args, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, timeout=40 if verb in ("restart","start") else 12,
                          check=False)


def require(condition, error):
    if not condition:
        raise RuntimeError(error)


def current_versions():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    source = os.environ.get("AE_SOURCE_SHA", "")
    request = os.environ.get("AE_REQUEST_ID", "")
    require(os.geteuid() == 0
            and re.fullmatch(r"[0-9a-f]{40}", expected) is not None
            and re.fullmatch(r"[0-9a-f]{40}", source) is not None
            and re.fullmatch(r"[0-9a-f]{32}", request) is not None,
            "WEB18_RESTART_OWNER_SCOPE_HOLD")
    require(os.readlink(CORE) == "releases/" + expected
            and os.readlink(ADDON) == "releases/" + EXPECTED_ADDON,
            "WEB18_RESTART_RELEASE_DRIFT_HOLD")
    info = DB.lstat()
    runtime_uid = pwd.getpwnam("ae-runtime").pw_uid
    require(stat.S_ISREG(info.st_mode) and not DB.is_symlink()
            and info.st_uid == runtime_uid
            and stat.S_IMODE(info.st_mode) == 0o600,
            "WEB18_RESTART_DB_PRIVATE_HOLD")


def unit_inventory():
    return {
        unit: {
            "active": systemctl("is-active",unit).returncode == 0,
            "enabled": systemctl("is-enabled",unit).returncode == 0
        } for unit in (MCP,TUNNEL,CHROME)
    }


def unit_ready_for_mcp_restart(flags):
    # Chrome remains running throughout. Its boot enablement is a separate
    # full-VPS reboot question, not a precondition for a narrow MCP restart.
    return (all(flags[unit]["active"] for unit in (MCP,TUNNEL,CHROME))
            and flags[MCP]["enabled"] and flags[TUNNEL]["enabled"])


def mcp_pid():
    result = systemctl("show", MCP)
    require(result.returncode == 0 and result.stdout.strip().isdigit(),
            "WEB18_RESTART_PID_UNKNOWN")
    pid = int(result.stdout.strip())
    require(pid > 1, "WEB18_RESTART_PID_UNHEALTHY")
    return pid


def read_task_state(db_path, task_id=EXPECTED_TASK):
    """Open a second SQLite *reader*, never the exclusive TaskInbox writer."""
    uri = "file:" + quote(str(db_path), safe="/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=3)
    try:
        con.execute("PRAGMA query_only=ON")
        sessions = con.execute(
            "SELECT task_id, expires, state FROM web18_sessions WHERE state != 'ended'"
        ).fetchall()
        commands = con.execute(
            "SELECT operation_id, command, outcome FROM web18_commands "
            "WHERE task_id=? ORDER BY operation_id", (task_id,)
        ).fetchall()
    finally:
        con.close()
    return sessions, commands


def validate_pre(sessions, commands, now):
    require(len(sessions) == 1 and sessions[0][0] == EXPECTED_TASK
            and sessions[0][2] == "active" and sessions[0][1] > now + 90,
            "WEB18_RESTART_UNEXPECTED_OWNER_TASK")
    require(len(commands) == 2
            and set(commands) == {
                (OPEN_OP, "browser_open_tab", "returned"),
                (CLOSE_OP, "browser_close_tab", "returned")},
            "WEB18_RESTART_COMMAND_RECEIPT_HOLD")


def validate_post(sessions, commands, original):
    before_sessions, before_commands = original
    require(len(sessions) == 1 and sessions[0][0] == EXPECTED_TASK
            and sessions[0][2] == "hold"
            and sessions[0][1] == before_sessions[0][1],
            "WEB18_RESTART_NOT_FAIL_CLOSED")
    require(commands == before_commands, "WEB18_RESTART_COMMAND_JOURNAL_CHANGED")


def cdp_page_ids():
    with OPENER.open("http://127.0.0.1:9222/json/list", timeout=4) as response:
        require(response.status == 200, "WEB18_RESTART_CDP_HTTP_HOLD")
        data = json.loads(response.read(128*1024))
    require(isinstance(data,list), "WEB18_RESTART_CDP_DATA_HOLD")
    ids = tuple(sorted(p["id"] for p in data if isinstance(p,dict)
                       and p.get("type") == "page" and isinstance(p.get("id"),str)))
    require(len(ids) >= 1, "WEB18_RESTART_NO_CHROME_TABS")
    return ids


def mcp_auth_required():
    try:
        with OPENER.open("http://127.0.0.1:9381/mcp", timeout=4) as response:
            return False
    except HTTPError as exc:
        return exc.code == 401
    except (URLError, OSError, TimeoutError):
        return False


def tunnel_ready():
    try:
        with OPENER.open("http://127.0.0.1:9382/readyz", timeout=4) as response:
            if response.status != 200:
                return False
        with OPENER.open("http://127.0.0.1:9382/health?details=true",timeout=4) as response:
            if response.status != 200:
                return False
            blob = response.read(65_537)
        if len(blob) > 65_536:
            return False
        obj = json.loads(blob)
        control = (obj.get("components") or {}).get("control-plane") or {}
        return (obj.get("ready") is True and control.get("state") == "polling"
                and control.get("status") == "ok")
    except (HTTPError, URLError, OSError, TimeoutError, ValueError, TypeError, AttributeError):
        return False


def main():
    current_versions()
    before_units = unit_inventory()
    print("WEB18_RESTART_UNIT_FLAGS " + json.dumps(before_units,sort_keys=True),flush=True)
    require(unit_ready_for_mcp_restart(before_units),
            "WEB18_RESTART_UNIT_BASELINE_HOLD")
    require(mcp_auth_required() and tunnel_ready(),
            "WEB18_RESTART_BEFORE_HEALTH_HOLD")
    before = read_task_state(DB)
    validate_pre(*before, time.time())
    before_tabs = cdp_page_ids()
    previous_pid = mcp_pid()

    # One targeted systemd restart; leave Chrome, tunnel, core and data intact.
    current_versions()
    validate_pre(*read_task_state(DB), time.time())
    result = systemctl("restart", MCP)
    if result.returncode:
        if systemctl("is-active",MCP).returncode != 0:
            systemctl("start", MCP)  # single bounded recovery, never loop
        raise RuntimeError("WEB18_RESTART_SYSTEMD_FAILED")
    recovered = False
    for _ in range(45):
        if (systemctl("is-active",MCP).returncode == 0
                and mcp_auth_required() and tunnel_ready()):
            recovered = True
            break
        time.sleep(1)
    require(recovered, "WEB18_RESTART_READINESS_HOLD")
    after_units = unit_inventory()
    print("WEB18_RESTART_UNIT_FLAGS_AFTER " + json.dumps(after_units,sort_keys=True),flush=True)
    require(unit_ready_for_mcp_restart(after_units),
            "WEB18_RESTART_UNIT_AFTER_HOLD")
    require(mcp_pid() != previous_pid, "WEB18_RESTART_PID_UNCHANGED")
    after = read_task_state(DB)
    validate_post(*after, before)
    require(cdp_page_ids() == before_tabs, "WEB18_RESTART_TABS_CHANGED")
    current_versions()
    print("WEB18_RESTART_LIVE " + json.dumps({
        "status":"PASS", "mcp_process_restarted":True,
        "mcp_auth_required":True, "tunnel_ready_after":True,
        "mcp_unit_enabled":True, "tunnel_unit_enabled":True,
        "browser_unit_active":True, "test_session_held":True,
        "expires_unchanged":True, "command_journal_unchanged":True,
        "same_browser_tab_ids":True, "configuration_unchanged":True,
        "new_browser_commands_recorded":False, "credentials_exported":False,
        "full_vps_reboot_tested":False},sort_keys=True),flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        # Never print subprocess output, DB records, URLs or private configuration.
        code = str(exc) if re.fullmatch(r"WEB18_RESTART_[A-Z_]+", str(exc)) else type(exc).__name__
        print("WEB18_RESTART_LIVE_HOLD " + code, flush=True)
        raise SystemExit(1)
