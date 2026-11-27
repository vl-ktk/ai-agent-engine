"""Read-only diagnosis of the private WEB-18 browser service and CDP port.

Answers one question for the owner: why can the delivery browser not be
started right now. It only reads unit metadata, a bounded journal excerpt
and private directory metadata. It never starts, stops, enables, masks or
restarts anything, never reads profile contents, cookies or chat text, and
prints only booleans, unit states and classified error categories.
"""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
BROWSER = "ae-web18-chromium.service"
MCP = "ae-web18-browser.service"
UNIT_PATH = Path("/etc/systemd/system") / BROWSER
PROFILE = Path("/opt/ai-agent-engine/owner-web18-chromium-2")
ALLOWED_STATE = ("active", "inactive", "activating", "deactivating", "failed",
                 "unknown", "masked", "maintenance", "reloading")
ALLOWED_RESULT = ("success", "exit-code", "signal", "timeout", "core-dump",
                  "start-limit-hit", "oom-kill", "resources")
CATEGORIES = {
    "systemd_exited": r"Main process exited|Failed with result|Deactivated successfully",
    "address_in_use": r"address already in use|bind.*9222|port.*in use",
    "chromium_crash": r"segmentation fault|signal 11|core dump|trace/breakpoint trap",
    "profile_locked": r"ProcessSingleton|SingletonLock|profile.*in use",
    "failed_start": r"Failed to start|start request repeated too quickly|Start request repeated",
    "missing_binary": r"No such file or directory|executable file not found",
    "profile_absent": r"profile|user-data-dir",
}


def systemctl(*args):
    result = subprocess.run(("/usr/bin/systemctl", *args), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=15, text=True, check=False)
    return result.returncode, result.stdout


def unit_state():
    code, out = systemctl("show", BROWSER, "--no-pager", "--property=ActiveState,"
                          "--property=SubState,--property=Result,--property=MainPID,"
                          "--property=ExecMainStatus,--property=UnitFileState,"
                          "--property=NRestarts")
    fields = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    state = fields.get("ActiveState", "")
    result = fields.get("Result", "")
    return {
        "readable": code == 0,
        "active_state": state if state in ALLOWED_STATE else "unknown",
        "result": result if result in ALLOWED_RESULT else "unknown",
        "has_main_pid": bool(re.fullmatch(r"[1-9][0-9]{0,9}",
                                          fields.get("MainPID", "0"))),
        "unit_file_state": fields.get("UnitFileState", "unknown")[:32],
        "restarts_known": fields.get("NRestarts", "0").isdigit(),
    }


def enabled_state():
    code, _ = systemctl("is-enabled", BROWSER)
    return {"enabled": code == 0}


def unit_file():
    if not UNIT_PATH.exists() or UNIT_PATH.is_symlink():
        return {"present": False}
    try:
        info = UNIT_PATH.lstat()
    except OSError:
        return {"present": False}
    lines = []
    try:
        with open(UNIT_PATH, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith(("ExecStart=", "User=", "Restart=",
                                    "Environment=", "EnvironmentFile=")):
                    # Only the shape of the line is reported, never its values.
                    lines.append(line.split("=", 1)[0])
    except OSError:
        return {"present": True, "readable": False}
    return {"present": True, "readable": True, "directives": sorted(set(lines)),
            "size_positive": info.st_size > 0}


def profile_state():
    try:
        info = PROFILE.lstat()
    except OSError:
        return {"present": False}
    return {"present": True, "directory": info.st_mode & 0o170000 == 0o040000,
            "mode_0700": info.st_mode & 0o777 == 0o700}


def cdp_state():
    try:
        with socket.create_connection(("127.0.0.1", 9222), timeout=3) as conn:
            conn.sendall(b"GET /json/version HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            head = conn.recv(64)
            return {"listening": True, "answers": b"200" in head}
    except OSError:
        return {"listening": False, "answers": False}


def journal_categories():
    result = subprocess.run(["/usr/bin/journalctl", "-u", BROWSER, "--no-pager",
                             "--output=cat", "--lines=80"],
                            capture_output=True, text=True, timeout=20, check=False)
    if result.returncode or len(result.stdout) > 131072:
        return {"readable": False, "signals": {}}
    return {"readable": True,
            "signals": {key: bool(re.search(pattern, result.stdout, re.IGNORECASE))
                        for key, pattern in CATEGORIES.items()}}


def chromium_binary():
    return {"present": Path("/usr/bin/chromium").is_file()}


def main():
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    report = {
        "status": "DIAGNOSED",
        "browser_unit": unit_state(),
        "browser_enabled": enabled_state(),
        "browser_unit_file": unit_file(),
        "profile": profile_state(),
        "chromium_binary": chromium_binary(),
        "cdp": cdp_state(),
        "journal": journal_categories(),
        "mcp_active": systemctl("is-active", "--quiet", MCP)[0] == 0,
    }
    print("WEB18_BROWSER_DIAGNOSIS " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("WEB18_BROWSER_DIAGNOSIS HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
