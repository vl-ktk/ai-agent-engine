"""Read-only owner check: installed private WEB-18 tunnel + real poll receipt.

A successful /readyz is necessary but does not prove control-plane polling.
Inspect the official v0.0.21 control-plane health schema for last_success,
without sending an MCP command, copying a key, logging raw URLs, or mutating
the original browser or TaskInbox.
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

ROOT = Path("/opt/ai-agent-engine")
UNIT = "ae-web18-tunnel.service"
ADDON = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
HEALTH = "http://127.0.0.1:9382"
ATOM = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def project_health(body):
    if not isinstance(body, dict):
        return {"observed": False, "poll_success": False}
    details = body.get("details")
    if not isinstance(details, dict):
        details = {}
    status = body.get("status")
    state = body.get("state")
    reason = body.get("reason_code")
    result = {
        "observed": body.get("component") == "control-plane"
                    and body.get("schema_version") == 1,
        "poll_success": isinstance(details.get("last_success"), str)
                        and bool(details.get("last_success")),
        "poll_attempted": isinstance(details.get("last_attempt"), str)
                          and bool(details.get("last_attempt")),
    }
    for key, value in (("status", status), ("state", state),
                       ("reason_code", reason),
                       ("failure_category", details.get("failure_category"))):
        if isinstance(value, str) and ATOM.fullmatch(value):
            result[key] = value
    for key in ("consecutive_failures", "http_status"):
        value = details.get(key)
        if type(value) is int and 0 <= value <= 1000000:
            result[key] = value
    return result


def _status(*args):
    return subprocess.run(("/usr/bin/systemctl", *args),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, timeout=10)


def _http(opener, path):
    try:
        with opener.open(HEALTH + path, timeout=3) as response:
            if response.status != 200:
                return None
            if path == "/readyz":
                return True
            data = response.read(32769)
            if len(data) > 32768:
                return None
            return json.loads(data)
    except (urllib.error.URLError, ValueError, TimeoutError, OSError):
        return None


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(ROOT / "current") != "releases/" + expected
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON):
        raise RuntimeError("WEB18_SUSTAINED_BASELINE_HOLD")
    if (_status("is-active", "--quiet", UNIT).returncode
            or _status("is-enabled", UNIT).stdout.strip() != "enabled"):
        raise RuntimeError("WEB18_TUNNEL_SERVICE_INACTIVE_HOLD")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    projected = {"observed": False, "poll_success": False}
    ready = False
    for _ in range(30):
        if _status("is-active", "--quiet", UNIT).returncode:
            raise RuntimeError("WEB18_TUNNEL_DIED_AFTER_ACTIVATION_HOLD")
        ready = _http(opener, "/readyz") is True
        control = _http(opener, "/health/control-plane")
        if isinstance(control, dict):
            projected = project_health(control)
        if ready and projected.get("poll_success"):
            break
        time.sleep(2)
    if (os.readlink(ROOT / "current") != "releases/" + expected
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON):
        raise RuntimeError("WEB18_SUSTAINED_SOURCE_CHANGED_HOLD")
    receipt = {
        "systemd_active": _status("is-active", "--quiet", UNIT).returncode == 0,
        "systemd_enabled": _status("is-enabled", UNIT).stdout.strip() == "enabled",
        "ready": ready,
        "control_plane": projected,
        "chatgpt_tool_call": False,
        "browser_action": False,
        "secrets_exported": False,
        "runtime_changed": False,
    }
    print("WEB18_SUSTAINED_TUNNEL " + json.dumps(receipt, sort_keys=True), flush=True)
    if not (receipt["ready"] and projected.get("poll_success")
            and receipt["systemd_active"] and receipt["systemd_enabled"]):
        raise RuntimeError("WEB18_SUSTAINED_POLL_NOT_CONFIRMED")


if __name__ == "__main__":
    main()
