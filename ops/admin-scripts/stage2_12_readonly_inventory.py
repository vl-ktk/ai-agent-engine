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
TUNNEL_CONFIG = Path("/var/lib/ai-agent-engine/web18-mcp/tunnel/config.yaml")


def classify_tunnel_config(text):
    """Recognize only known installer lines, not arbitrary YAML semantics."""
    channels = re.findall(r"(?m)^    - channel: ([a-z][a-z0-9_-]{0,31})[ \t]*$", text)
    return {
        "private_config_readable": True,
        "known_channel_entry_count": min(99, len(channels)),
        "known_main_channel_only": channels == ["main"],
        "known_static_owner_header_line": bool(re.search(
            r"(?m)^    Authorization: file:/var/lib/ai-agent-engine/web18-mcp/upstream-authorization[ \t]*$", text)),
    }


def tunnel_summary():
    unknown = dict(private_config_readable=False, known_channel_entry_count=0,
                   known_main_channel_only=False, known_static_owner_header_line=False)
    try:
        import pwd
        fd = os.open(TUNNEL_CONFIG, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
                    or info.st_nlink != 1 or not 1 <= info.st_size <= 65536
                    or info.st_uid != pwd.getpwnam("ae-runtime").pw_uid):
                return unknown
            raw = os.read(fd, 65537)
        finally:
            os.close(fd)
        if len(raw) > 65536:
            return unknown
        return classify_tunnel_config(raw.decode("utf-8"))
    except (OSError, ValueError, KeyError, ImportError):
        return unknown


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
    tunnel = tunnel_summary()
    if release_sha(CORE) != core or release_sha(ADDON) != addon:
        raise RuntimeError("RELEASE_CHANGED_DURING_INSPECTION")
    return dict(core_sha=core, addon_sha=addon, main_pid=pid,
                service_active=fields["ActiveState"] == "active",
                service_runtime_user=fields["User"] == "ae-runtime",
                process_config_argument_matches=command_ok,
                private_config_metadata=private, configured_scope_matches=scope_ok,
                tunnel_config_shape=tunnel,
                browser_connected=False, runtime_changed=False)


if __name__ == "__main__":
    try:
        result = inspect()
    except Exception:
        # Never export driver/filesystem/config exception text.
        print("STAGE2_12_INVENTORY_HOLD", flush=True)
        raise SystemExit(1)
    print("STAGE2_12_INVENTORY " + json.dumps(result, sort_keys=True), flush=True)
