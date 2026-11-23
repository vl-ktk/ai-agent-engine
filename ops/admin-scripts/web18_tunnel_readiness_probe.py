"""Bounded LIVE WEB-18 tunnel diagnostics; never print secrets or page data.

Temporarily start the already installed, disabled tunnel unit, sample local
health-component *enums only*, then stop it. Does not touch task SQLite,
browser tabs, stored credentials, or GitHub plugin configuration.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

CORE = Path("/opt/ai-agent-engine/current")
UNIT = "ae-web18-tunnel.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT
HEALTH = "http://127.0.0.1:9382"
COMPONENTS = ("mcp", "control-plane", "cloudflared", "response-delivery")
_ATOM = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def project_status(payload: object) -> dict:
    """Discard all detail, URL, key, header and free-form diagnostic fields."""
    if not isinstance(payload, dict):
        return {"health_received": False, "ready": False, "components": {}}
    src = payload.get("components")
    src = src if isinstance(src, dict) else {}
    chosen: dict[str, dict[str, str]] = {}
    for name in COMPONENTS:
        v = src.get(name)
        if not isinstance(v, dict):
            continue
        raw_status = v.get("status")
        status = raw_status if raw_status in ("ok", "degraded", "unknown", "disabled") else "unknown"
        result = {"status": status}
        for key in ("state", "reason_code"):
            value = v.get(key)
            if isinstance(value, str) and _ATOM.fullmatch(value):
                result[key] = value
        chosen[name] = result
    return {"health_received": True, "ready": payload.get("ready") is True,
            "components": chosen}


def _systemctl(*args: str, checked: bool = False):
    return subprocess.run(("/usr/bin/systemctl", *args), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, timeout=20, check=checked)


def _sample(opener):
    try:
        with opener.open(HEALTH + "/health?details=true", timeout=2) as response:
            if response.status != 200:
                return None
            raw = response.read(100001)
        if len(raw) > 100000:
            return None
        return json.loads(raw)
    except (urllib.error.URLError, ValueError, TimeoutError, OSError):
        return None


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(CORE) != "releases/" + expected
            or not UNIT_PATH.is_file() or UNIT_PATH.is_symlink()):
        raise RuntimeError("WEB18_TUNNEL_DIAGNOSTIC_BASELINE_HOLD")
    enabled = _systemctl("is-enabled", UNIT).stdout.strip()
    if enabled != "disabled" or _systemctl("is-active", "--quiet", UNIT).returncode == 0:
        raise RuntimeError("WEB18_TUNNEL_DIAGNOSTIC_ACTIVE_HOLD")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last = None
    attempted = False
    try:
        attempted = True
        _systemctl("start", UNIT, checked=True)
        for _ in range(28):
            snapshot = _sample(opener)
            if snapshot is not None:
                last = project_status(snapshot)
                if last["ready"]:
                    break
            time.sleep(2)
    finally:
        # Return the unit to its prior disabled state regardless of outcome.
        if attempted:
            _systemctl("stop", UNIT, checked=True)
    if _systemctl("is-active", "--quiet", UNIT).returncode == 0:
        raise RuntimeError("WEB18_TUNNEL_DIAGNOSTIC_STOP_HOLD")
    if os.readlink(CORE) != "releases/" + expected:
        raise RuntimeError("WEB18_TUNNEL_DIAGNOSTIC_CORE_CHANGED")
    report = last if last is not None else project_status(None)
    report.update({"unit_stopped": True, "original_state": "disabled",
                   "database_access": False, "browser_action": False,
                   "credentials_exported": False})
    print("WEB18_TUNNEL_COMPONENT_PROBE " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
