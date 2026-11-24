"""Read-only stage 2.12 inventory through the existing owner-admin channel.

No browser connection, database opens, token reads, or service changes.
Only fixed booleans, a PID, and validated release SHAs leave this script.
"""
import json
import os
from pathlib import Path
import re
import stat
import subprocess

CORE = Path("/opt/ai-agent-engine/current")
ADDON = Path("/opt/ai-agent-engine/web18-mcp/current")
CONFIG = Path("/var/lib/ai-agent-engine/web18-mcp/config.json")
UNIT = "ae-web18-browser.service"


def release_sha(link):
    target = os.readlink(link)
    match = re.fullmatch(r"releases/([0-9a-f]{40})", target)
    if not match:
        raise RuntimeError("UNRECOGNIZED_RELEASE_LINK")
    return match[1]


def inspect():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    core = release_sha(CORE)
    if core != expected:
        raise RuntimeError("CORE_CHANGED_HOLD")
    addon = release_sha(ADDON)
    raw = subprocess.run(
        ["/usr/bin/systemctl", "show", UNIT, "--no-pager",
         "--property=ActiveState", "--property=MainPID", "--property=User"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=10, check=True).stdout
    fields = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    if set(fields) != {"ActiveState", "MainPID", "User"}:
        raise RuntimeError("UNRECOGNIZED_UNIT_STATUS")
    if not re.fullmatch(r"[0-9]{1,10}", fields["MainPID"]):
        raise RuntimeError("INVALID_MAIN_PID")
    pid = int(fields["MainPID"])
    command_ok = False
    if pid > 0:
        argv = Path("/proc", str(pid), "cmdline").read_bytes().split(b"\0")
        expected_args = [b"-I", b"-m", b"ai_agent_engine.browser_runtime",
                         b"--config", str(CONFIG).encode()]
        command_ok = argv[1:6] == expected_args
    info = CONFIG.lstat()
    private = (stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
               and info.st_nlink == 1 and info.st_size <= 65536)
    scope_ok = False
    if private:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        scope_ok = (config.get("owner_id") == "vl-ktk"
                    and config.get("project_id") == "ai-agent-engine"
                    and config.get("worker_id") == "web18-browser")
    if release_sha(CORE) != core or release_sha(ADDON) != addon:
        raise RuntimeError("RELEASE_CHANGED_DURING_INSPECTION")
    return dict(core_sha=core, addon_sha=addon, main_pid=pid,
                service_active=fields["ActiveState"] == "active",
                service_runtime_user=fields["User"] == "ae-runtime",
                process_config_argument_matches=command_ok,
                private_config_metadata=private, configured_scope_matches=scope_ok,
                browser_connected=False, runtime_changed=False)


if __name__ == "__main__":
    try:
        result = inspect()
    except Exception:
        # Never export driver/filesystem/config exception text.
        print("STAGE2_12_INVENTORY_HOLD", flush=True)
        raise SystemExit(1)
    print("STAGE2_12_INVENTORY " + json.dumps(result, sort_keys=True), flush=True)
