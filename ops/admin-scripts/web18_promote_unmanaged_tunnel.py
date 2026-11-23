"""WEB-18: promote a VERIFIED cloudflared-free private Tunnel Client config.

The live disposable trial (#45165243453) reached /readyz with managed=false.
Change exactly that one scalar in the existing private config, retaining the
existing API key reference, MCP endpoint, tunnel ID and systemd unit. Preserve
an owner-only rollback copy; if startup fails, stop/disable and restore it.
Never print config, private API credentials, browser content or raw logs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
WORK = STATE / "tunnel"
CONFIG = WORK / "config.yaml"
UNIT = "ae-web18-tunnel.service"
UNIT_FILE = Path("/etc/systemd/system") / UNIT
TOOLS = ROOT / "web18-mcp/tools/v0.0.21"
RUNTIME_SOURCE = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
SERVER = "http://127.0.0.1:9382"
EXPECTED_ORIGINAL = "cloudflared:\n  managed: true\n"
EXPECTED_REPLACEMENT = "cloudflared:\n  managed: false\n"


def apply_unmanaged(original: bytes) -> bytes:
    old, new = EXPECTED_ORIGINAL.encode(), EXPECTED_REPLACEMENT.encode()
    if original.count(old) != 1 or new in original:
        raise RuntimeError("WEB18_PROMOTE_UNEXPECTED_CONFIG_HOLD")
    return original.replace(old, new, 1)


def _run(*argv: str, timeout: int = 30):
    return subprocess.run(argv, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, timeout=timeout, check=False)


def _systemctl(*args: str):
    return _run("/usr/bin/systemctl", *args)


def _metadata(path: Path, owner_uid: int):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != owner_uid
                or metadata.st_nlink != 1 or stat.S_IMODE(metadata.st_mode) != 0o600):
            raise RuntimeError("WEB18_PROMOTE_CONFIG_METADATA_HOLD")
        return os.read(fd, 131073)
    finally:
        os.close(fd)


def _private_new(path: Path, raw: bytes, owner):
    if len(raw) > 131072:
        raise RuntimeError("WEB18_PROMOTE_CONFIG_TOO_LARGE")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                 os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        os.fchown(fd, owner.pw_uid, owner.pw_gid)
        with os.fdopen(fd, "wb", closefd=False) as output:
            output.write(raw)
            output.flush()
            os.fsync(fd)
    finally:
        os.close(fd)


def _replace_config(raw: bytes, owner, suffix: str):
    temp = WORK / ("." + suffix)
    _private_new(temp, raw, owner)
    try:
        os.replace(temp, CONFIG)
    finally:
        if temp.exists():
            temp.unlink()
    dfd = os.open(WORK, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _check_baseline(expected: str):
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(ROOT / "current") != "releases/" + expected
            or os.readlink(ROOT / "web18-mcp/current") !=
            "releases/" + RUNTIME_SOURCE):
        raise RuntimeError("WEB18_PROMOTE_LIVE_BASELINE_HOLD")
    owner = pwd.getpwnam("ae-runtime")
    parent = WORK.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != owner.pw_uid
            or stat.S_IMODE(parent.st_mode) & 0o077):
        raise RuntimeError("WEB18_PROMOTE_WORKDIR_HOLD")
    unit = UNIT_FILE.lstat()
    if (not stat.S_ISREG(unit.st_mode) or unit.st_uid != 0
            or stat.S_IMODE(unit.st_mode) & 0o022):
        raise RuntimeError("WEB18_PROMOTE_UNIT_METADATA_HOLD")
    unit_text = UNIT_FILE.read_text()
    required = (
        "User=ae-runtime\n",
        "Group=ae-runtime\n",
        f"ExecStart={TOOLS}/tunnel-client run --config {CONFIG}\n",
        f"ReadWritePaths={WORK}\n",
        "NoNewPrivileges=yes\n",
    )
    if not all(unit_text.count(x) == 1 for x in required):
        raise RuntimeError("WEB18_PROMOTE_UNIT_CHANGED_HOLD")
    if _systemctl("is-enabled", UNIT).stdout.strip() != "disabled":
        raise RuntimeError("WEB18_PROMOTE_TUNNEL_ENABLED_HOLD")
    if _systemctl("is-active", "--quiet", UNIT).returncode == 0:
        raise RuntimeError("WEB18_PROMOTE_TUNNEL_ACTIVE_HOLD")
    if _systemctl("is-active", "--quiet", "ae-web18-browser.service").returncode:
        raise RuntimeError("WEB18_PROMOTE_BROWSER_MCP_HOLD")
    return owner


def _health():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(SERVER + "/health?details=true", timeout=3) as response:
            if response.status != 200:
                return None
            data = response.read(65_537)
        if len(data) > 65_536:
            return None
        payload = json.loads(data)
        if not isinstance(payload, dict):
            return None
        return payload
    except (ValueError, urllib.error.URLError, TimeoutError, OSError):
        return None


def _ready_and_disabled(payload):
    if not isinstance(payload, dict) or payload.get("ready") is not True:
        return False
    components = payload.get("components")
    if not isinstance(components, dict):
        return False
    child = components.get("cloudflared")
    control = components.get("control-plane")
    return (isinstance(child, dict) and
            child.get("status") == "disabled" and
            child.get("state") == "disabled" and
            isinstance(control, dict) and
            control.get("state") == "polling")


def _wait_ready():
    deadline = time.monotonic() + 80
    consecutive = 0
    while time.monotonic() < deadline:
        payload = _health()
        if _ready_and_disabled(payload) and _systemctl("is-active", "--quiet", UNIT).returncode == 0:
            consecutive += 1
            if consecutive >= 2:
                return True
        else:
            consecutive = 0
        time.sleep(1)
    return False


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    request_id = os.environ.get("AE_REQUEST_ID", "")
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise RuntimeError("WEB18_PROMOTE_REQUEST_ID_HOLD")
    owner = _check_baseline(expected)
    original = _metadata(CONFIG, owner.pw_uid)
    modified = apply_unmanaged(original)
    # Original remains intact as private rollback evidence, never exported.
    backup = WORK / ("config.rollback-before-unmanaged-" + request_id + ".yaml")
    _private_new(backup, original, owner)
    changed = False
    promoted = False
    try:
        # Fence rollback before entering the atomic replace. An fsync failure
        # can occur *after* rename committed; always restore original bytes.
        changed = True
        _replace_config(modified, owner, "config-promoting-" + request_id)
        doctor = _run("/usr/sbin/runuser", "-u", "ae-runtime", "--",
                      str(TOOLS / "tunnel-client"), "doctor",
                      "--config", str(CONFIG), "--explain", "--json",
                      timeout=90)
        if doctor.returncode != 0:
            raise RuntimeError("WEB18_PROMOTE_DOCTOR_HOLD")
        # Start without enabling. Leave persistent startup disabled on failure.
        if _systemctl("start", UNIT).returncode != 0:
            raise RuntimeError("WEB18_PROMOTE_START_HOLD")
        if not _wait_ready():
            raise RuntimeError("WEB18_PROMOTE_READINESS_HOLD")
        if _systemctl("enable", UNIT).returncode != 0:
            raise RuntimeError("WEB18_PROMOTE_ENABLE_HOLD")
        if (not _ready_and_disabled(_health())
                or _systemctl("is-active", "--quiet", UNIT).returncode != 0
                or _systemctl("is-enabled", UNIT).stdout.strip() != "enabled"
                or os.readlink(ROOT / "current") != "releases/" + expected
                or os.readlink(ROOT / "web18-mcp/current") !=
                "releases/" + RUNTIME_SOURCE):
            raise RuntimeError("WEB18_PROMOTE_FINAL_VALIDATION_HOLD")
        promoted = True
    finally:
        if not promoted:
            # Fail closed and restore the exact original private bytes.
            _systemctl("disable", "--now", UNIT)
            if changed:
                _replace_config(original, owner, "config-rollback-" + request_id)
            if _systemctl("is-active", "--quiet", UNIT).returncode == 0:
                raise RuntimeError("WEB18_PROMOTE_ROLLBACK_SERVICE_HOLD")
    report = {
        "promoted": True, "ready": True, "cloudflared": "disabled",
        "control_plane": "polling", "service": UNIT,
        "unit_active": True, "unit_enabled": True,
        "previous_config_preserved_private": True,
        "rollback_config_file": backup.name,
        "browser_mcp_unchanged": True, "core_unchanged": True,
        "credentials_exported": False, "chatgpt_tool_call_verified": False,
        "rollback": "stop+disable unit, restore private saved config, keep service disabled"
    }
    print("WEB18_TUNNEL_PROMOTED " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
