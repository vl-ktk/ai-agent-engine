"""WEB-18: recover verified Tunnel Client with supported direct HTTPS polling.

The private logical OpenAI tunnel does not have managed Cloudflare runtime
material (live HTTP 404). The companion is optional in official v0.0.21.
Patch ONLY managed: true -> false on the already installed loopback service.
Keep the runtime API key file, tunnel ID, upstream bearer, one SQLite writer
and browser unchanged. Fail closed and restore exact prior YAML if not ready.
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
WORK = Path("/var/lib/ai-agent-engine/web18-mcp/tunnel")
CONFIG = WORK / "config.yaml"
BACKUP = WORK / "config.before-direct-poll.yaml"
BINARY = ROOT / "web18-mcp/tools/v0.0.21/tunnel-client"
UNIT = "ae-web18-tunnel.service"
ADDON_SHA = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
TUNNEL = "tunnel_6b040df11c508191936117f9eac0d6d2"
EXPECTED_LINE = ("cloudflared:\n  managed: true\n  path: "
                 "/opt/ai-agent-engine/web18-mcp/tools/v0.0.21/cloudflared\n")
DIRECT_LINE = ("cloudflared:\n  managed: false\n  path: "
               "/opt/ai-agent-engine/web18-mcp/tools/v0.0.21/cloudflared\n")
HEALTH = "http://127.0.0.1:9382"
_ATOM = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def rewrite_config(existing: str) -> str:
    if (existing.count(EXPECTED_LINE) != 1 or DIRECT_LINE in existing
            or existing.count("tunnel_id: " + TUNNEL) != 1
            or existing.count("url: http://127.0.0.1:9381/mcp") != 1
            or existing.count("api_key: file:" + str(WORK / "runtime-key")) != 1
            or existing.count("Authorization: file:/var/lib/ai-agent-engine/web18-mcp/upstream-authorization") != 1):
        raise RuntimeError("WEB18_DIRECT_POLL_CONFIG_NOT_EXACT")
    return existing.replace(EXPECTED_LINE, DIRECT_LINE)


def health_projection(data: object) -> dict:
    if not isinstance(data, dict):
        return {"received": False, "ready": False, "components": {}}
    components = data.get("components")
    components = components if isinstance(components, dict) else {}
    selected = {}
    for name in ("control-plane", "mcp", "cloudflared", "response-delivery"):
        value = components.get(name)
        if not isinstance(value, dict):
            continue
        entry = {}
        for key in ("status", "state", "reason_code"):
            v = value.get(key)
            if isinstance(v, str) and _ATOM.fullmatch(v):
                entry[key] = v
        selected[name] = entry
    return {"received": True, "ready": data.get("ready") is True,
            "components": selected}


def _sys(*args: str, check: bool = False):
    return subprocess.run(["/usr/bin/systemctl", *args],
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, timeout=30,
                          check=check)


def _private_data(path: Path, uid: int) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        meta = os.fstat(descriptor)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != uid
                or meta.st_nlink != 1 or stat.S_IMODE(meta.st_mode) != 0o600
                or meta.st_size > 8192):
            raise RuntimeError("WEB18_TUNNEL_PRIVATE_CONFIG_HOLD")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            data = stream.read(8193)
        if len(data) > 8192:
            raise RuntimeError("WEB18_TUNNEL_PRIVATE_CONFIG_OVERSIZE")
        return data
    finally:
        os.close(descriptor)


def _create_private(path: Path, data: bytes, uid: int, gid: int):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                         os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fchown(descriptor, uid, gid)
            os.fchmod(descriptor, 0o600)
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _sample(opener):
    try:
        with opener.open(HEALTH + "/health?details=true", timeout=3) as response:
            if response.status != 200:
                return None
            payload = response.read(100001)
        if len(payload) > 100000:
            return None
        return json.loads(payload)
    except (OSError, urllib.error.URLError, ValueError, TimeoutError):
        return None


def main():
    baseline = os.environ.get("AE_EXPECTED_CURRENT", "")
    request_id = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[a-f0-9]{40}", baseline)
            or not re.fullmatch(r"[a-f0-9]{32}", request_id)
            or os.readlink(ROOT / "current") != "releases/" + baseline
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON_SHA):
        raise RuntimeError("WEB18_DIRECT_POLL_BASELINE_CHANGED")
    if (_sys("is-active", "--quiet", UNIT).returncode == 0
            or _sys("is-enabled", UNIT).stdout.strip() != "disabled"):
        raise RuntimeError("WEB18_DIRECT_POLL_UNIT_NOT_DISABLED")
    for dep in ("ae-controller.service", "ae-backup.timer", "ae-web18-browser.service"):
        _sys("is-active", "--quiet", dep, check=True)
    work_meta = WORK.lstat()
    if not stat.S_ISDIR(work_meta.st_mode):
        raise RuntimeError("WEB18_TUNNEL_WORK_DIRECTORY_UNTRUSTED")
    owner = pwd.getpwnam("ae-runtime")
    if work_meta.st_uid != owner.pw_uid or stat.S_IMODE(work_meta.st_mode) != 0o700:
        raise RuntimeError("WEB18_TUNNEL_WORK_DIRECTORY_UNTRUSTED")
    if BACKUP.exists() or BACKUP.is_symlink():
        raise RuntimeError("WEB18_DIRECT_POLL_BACKUP_ALREADY_EXISTS")
    original = _private_data(CONFIG, owner.pw_uid)
    try:
        changed = rewrite_config(original.decode("utf-8")).encode("utf-8")
    except UnicodeError:
        raise RuntimeError("WEB18_DIRECT_POLL_CONFIG_ENCODING_HOLD") from None
    # The approved owner unit and private service configuration already exist.
    _create_private(BACKUP, original, owner.pw_uid, owner.pw_gid)
    temporary = WORK / ("config.direct-poll." + request_id + ".tmp")
    changed_written = False
    activated = False
    try:
        _create_private(temporary, changed, owner.pw_uid, owner.pw_gid)
        os.replace(temporary, CONFIG)
        changed_written = True
        env = {"PATH": "/opt/ai-agent-engine/web18-mcp/tools/v0.0.21:/usr/sbin:/usr/bin:/sbin:/bin",
               "HOME": str(WORK), "LANG": "C.UTF-8"}
        doctor = subprocess.run(
            ("/usr/sbin/runuser", "-u", "ae-runtime", "--", str(BINARY),
             "doctor", "--config", str(CONFIG), "--explain", "--json"),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env=env, timeout=75, check=False)
        if doctor.returncode != 0:
            raise RuntimeError("WEB18_DIRECT_POLL_DOCTOR_HOLD")
        _sys("start", UNIT, check=True)
        activated = True
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        ready = False
        last = None
        for _ in range(45):
            snapshot = _sample(opener)
            if snapshot is not None:
                last = health_projection(snapshot)
                if last["ready"]:
                    ready = True
                    break
            time.sleep(2)
        if not ready:
            print("WEB18_DIRECT_POLL_HEALTH_HOLD " +
                  json.dumps(last if last else health_projection(None),
                             sort_keys=True), flush=True)
            raise RuntimeError("WEB18_DIRECT_POLL_NOT_READY")
        _sys("enable", UNIT, check=True)
        if (_sys("is-active", "--quiet", UNIT).returncode != 0
                or _sys("is-enabled", UNIT).stdout.strip() != "enabled"):
            raise RuntimeError("WEB18_DIRECT_POLL_SERVICE_STATE_HOLD")
        if (os.readlink(ROOT / "current") != "releases/" + baseline
                or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON_SHA):
            raise RuntimeError("WEB18_DIRECT_POLL_POSTCHECK_HOLD")
        report = {"tunnel_id": TUNNEL, "ready": True,
                  "transport": "direct_control_plane_https_poll",
                  "managed_cloudflared": False,
                  "browser_mcp_service_active": True,
                  "original_core": baseline,
                  "addon_source": ADDON_SHA,
                  "runtime_api_key_reused": True,
                  "inference_api_used": False,
                  "chatgpt_tool_call_verified": False,
                  "health": last,
                  "rollback_service": "systemctl disable --now " + UNIT,
                  "backup_config_created": True}
        print("WEB18_DIRECT_POLL_CONNECTED " + json.dumps(report, sort_keys=True), flush=True)
    except BaseException:
        if activated or changed_written:
            _sys("disable", "--now", UNIT)
            _sys("stop", UNIT)
        if changed_written:
            # If startup, health or enablement fails, restore exact old bytes.
            tmp_rollback = WORK / ("config.rollback." + request_id + ".tmp")
            _create_private(tmp_rollback, original, owner.pw_uid, owner.pw_gid)
            os.replace(tmp_rollback, CONFIG)
        raise


if __name__ == "__main__":
    main()
