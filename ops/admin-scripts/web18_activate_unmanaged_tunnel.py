"""WEB-18 one-writer guarded promotion to proven Cloudflare-less HTTPS polling.

The owner has authorized this production operation. It changes only the
existing tunnel config's cloudflared.managed flag, after the isolated trial
proved /readyz=200. Preserve exact private old config for rollback. Never
read/output runtime keys or touch TaskInbox/Chrome/other services.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
TUNNEL_DIR = STATE / "tunnel"
CONFIG = TUNNEL_DIR / "config.yaml"
UNIT = "ae-web18-tunnel.service"
RUNTIME_SOURCE = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
CLIENT = ROOT / "web18-mcp/tools/v0.0.21/tunnel-client"
HEALTH = "http://127.0.0.1:9382"
SIMPLE = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def patched_config(source: bytes) -> bytes:
    old = b"cloudflared:\n  managed: true\n"
    new = b"cloudflared:\n  managed: false\n"
    if source.count(old) != 1:
        raise RuntimeError("WEB18_TUNNEL_EXPECTED_CONFIG_HOLD")
    return source.replace(old, new, 1)


def _private_regular(path: Path, uid: int, mode: int = 0o600) -> None:
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != uid
            or meta.st_nlink != 1 or stat.S_IMODE(meta.st_mode) != mode):
        raise RuntimeError("WEB18_TUNNEL_FILE_SECURITY_HOLD")


def _systemctl(*args, check=False):
    return subprocess.run(("/usr/bin/systemctl", *args), check=check,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, timeout=30)


def _ensure_baseline(expected):
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(ROOT / "current") != "releases/" + expected
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + RUNTIME_SOURCE):
        raise RuntimeError("WEB18_TUNNEL_PROMOTION_BASELINE_HOLD")
    for unit in ("ae-controller.service", "ae-backup.timer", "ae-web18-browser.service"):
        if _systemctl("is-active", "--quiet", unit).returncode != 0:
            raise RuntimeError("WEB18_TUNNEL_EXISTING_SERVICE_HOLD")
    import pwd  # Linux owner-admin runtime only
    owner = pwd.getpwnam("ae-runtime")
    for path in (CONFIG, TUNNEL_DIR / "runtime-key", STATE / "upstream-authorization"):
        _private_regular(path, owner.pw_uid)
    meta = CLIENT.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0 or stat.S_IMODE(meta.st_mode) & 0o022:
        raise RuntimeError("WEB18_TUNNEL_BINARY_HOLD")
    return owner


def _private_write(path: Path, data: bytes, owner) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, owner.pw_uid, owner.pw_gid)
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_replace(path: Path, data: bytes, owner, suffix: str) -> None:
    staging = path.with_name("." + path.name + "." + suffix)
    try:
        _private_write(staging, data, owner)
        os.replace(staging, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if staging.exists():
            staging.unlink()


def _project_health(value):
    result = {}
    components = value.get("components") if isinstance(value, dict) else None
    if not isinstance(components, dict):
        return result
    for name in ("control-plane", "mcp", "oauth", "cloudflared"):
        item = components.get(name)
        if not isinstance(item, dict):
            continue
        safe = {}
        for key in ("state", "status", "reason_code"):
            field = item.get(key)
            if isinstance(field, str) and SIMPLE.fullmatch(field):
                safe[key] = field
        if safe:
            result[name] = safe
    return result


def _wait_ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last = {}
    for _ in range(90):
        if _systemctl("is-active", "--quiet", UNIT).returncode != 0:
            raise RuntimeError("WEB18_TUNNEL_PROCESS_EXIT_HOLD")
        try:
            with opener.open(HEALTH + "/health?details=true", timeout=2) as response:
                if response.status == 200:
                    last = _project_health(json.load(response))
            with opener.open(HEALTH + "/readyz", timeout=2) as response:
                if response.status == 200:
                    if last.get("control-plane", {}).get("state") != "polling":
                        raise RuntimeError("WEB18_TUNNEL_CONTROL_PLANE_HOLD")
                    return last
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(1)
    raise RuntimeError("WEB18_TUNNEL_READINESS_HOLD")


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    request = os.environ.get("AE_REQUEST_ID", "")
    if not re.fullmatch(r"[0-9a-f]{32}", request):
        raise RuntimeError("WEB18_TUNNEL_REQUEST_HOLD")
    owner = _ensure_baseline(expected)
    if (_systemctl("is-enabled", UNIT).stdout.strip() != "disabled"
            or _systemctl("is-active", "--quiet", UNIT).returncode == 0):
        raise RuntimeError("WEB18_TUNNEL_ALREADY_ACTIVE_HOLD")
    # Ensure no existing, unrelated owner of the well-known loopback health port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", 9382))
        except OSError:
            raise RuntimeError("WEB18_TUNNEL_HEALTH_PORT_COLLISION_HOLD") from None
    original = CONFIG.read_bytes()
    candidate = patched_config(original)
    backup = TUNNEL_DIR / ("config.yaml.rollback-" + request)
    staging = TUNNEL_DIR / (".candidate-" + request)
    try:
        _private_write(staging, candidate, owner)
        doctor = subprocess.run(
            ("/usr/sbin/runuser", "-u", "ae-runtime", "--", str(CLIENT),
             "doctor", "--config", str(staging), "--explain", "--json"),
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
                 "HOME": str(TUNNEL_DIR)},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=80, check=False)
        if doctor.returncode:
            raise RuntimeError("WEB18_TUNNEL_DOCTOR_HOLD")
        _ensure_baseline(expected)
        # Durable rollback snapshot is written only AFTER doctor succeeded.
        _private_write(backup, original, owner)
        try:
            _atomic_replace(CONFIG, candidate, owner, "promotion-" + request)
            _systemctl("enable", "--now", UNIT, check=True)
            components = _wait_ready()
            _ensure_baseline(expected)
        except BaseException:
            stop = _systemctl("disable", "--now", UNIT)
            if stop.returncode != 0 or _systemctl("is-active", "--quiet", UNIT).returncode == 0:
                raise RuntimeError("WEB18_TUNNEL_ROLLBACK_STOP_FAILED") from None
            _atomic_replace(CONFIG, original, owner, "revert-" + request)
            _ensure_baseline(expected)
            if CONFIG.read_bytes() != original:
                raise RuntimeError("WEB18_TUNNEL_ROLLBACK_VERIFY_HOLD") from None
            raise
        print("WEB18_TUNNEL_UNMANAGED_ACTIVATED " + json.dumps({
            "ready": True,
            "daemon_enabled": True,
            "unmanaged_cloudflared": True,
            "components": components,
            "core_source": expected,
            "mcp_source": RUNTIME_SOURCE,
            "rollback_config": backup.name,
            "rollback_unit": "systemctl disable --now " + UNIT,
            "chatgpt_tool_call": False,
            "credentials_exported": False,
            "inference_api_used": False,
        }, sort_keys=True), flush=True)
    finally:
        if staging.exists():
            staging.unlink()


if __name__ == "__main__":
    main()
