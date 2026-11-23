"""WEB-18 post-activation READ-ONLY owner tunnel health and poll receipt.

No credentials, browser content, raw control-plane responses, or internal
diagnostic payloads are exported. Only bounded status enums, booleans and
failure counters. Never restart or alter a systemd service.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request

CORE = Path("/opt/ai-agent-engine/current")
ADDON = Path("/opt/ai-agent-engine/web18-mcp/current")
ADDON_RELEASE = "27fade1999fb2fd7591df6e307f40a6aee3f8932"
TUNNEL = "ae-web18-tunnel.service"
MCP = "ae-web18-browser.service"
ORIGIN = "http://127.0.0.1:9382"
ATOM = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
COMPONENTS = ("control-plane", "cloudflared", "mcp", "oauth", "response-delivery")


def _systemctl(*args):
    return subprocess.run(("/usr/bin/systemctl", *args),
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, timeout=15, check=False)


def _get(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(ORIGIN + path, timeout=5) as response:
            if response.status != 200:
                return None
            blob = response.read(65_537)
        if len(blob) > 65_536:
            return None
        return blob
    except (urllib.error.URLError, OSError, TimeoutError):
        return None


def project_health(raw):
    if not isinstance(raw, dict):
        return {"json_valid": False, "ready": False, "components": {},
                "successful_poll_observed": False}
    data = raw.get("components")
    data = data if isinstance(data, dict) else {}
    components = {}
    for key in COMPONENTS:
        v = data.get(key)
        if not isinstance(v, dict):
            continue
        item = {}
        for field in ("status", "state", "reason_code"):
            value = v.get(field)
            if isinstance(value, str) and ATOM.fullmatch(value):
                item[field] = value
        if item:
            components[key] = item
    control = data.get("control-plane")
    details = control.get("details") if isinstance(control, dict) else None
    details = details if isinstance(details, dict) else {}
    last_success = details.get("last_success")
    failures = details.get("consecutive_failures")
    return {
        "json_valid": True, "ready": raw.get("ready") is True,
        "components": components,
        "successful_poll_observed": isinstance(last_success, str)
                                   and len(last_success) >= 12
                                   and len(last_success) <= 80
                                   and last_success.endswith("Z"),
        "consecutive_poll_failures": failures if isinstance(failures, int)
                                    and not isinstance(failures, bool)
                                    and 0 <= failures <= 100000 else None,
    }


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(CORE) != "releases/" + expected
            or os.readlink(ADDON) != "releases/" + ADDON_RELEASE):
        raise RuntimeError("WEB18_TUNNEL_STABILITY_BASELINE_HOLD")
    active = _systemctl("is-active", "--quiet", TUNNEL).returncode == 0
    enabled = _systemctl("is-enabled", TUNNEL).stdout.strip() == "enabled"
    mcp_active = _systemctl("is-active", "--quiet", MCP).returncode == 0
    healthz = _get("/healthz") is not None if active else False
    readyz = _get("/readyz") is not None if active else False
    if active:
        try:
            raw = json.loads(_get("/health?details=true") or b"")
        except (ValueError, TypeError):
            raw = None
    else:
        raw = None
    projected = project_health(raw)
    result = {
        "tunnel_active": active, "tunnel_enabled": enabled,
        "mcp_active": mcp_active, "healthz": healthz, "readyz": readyz,
        "core_unchanged": True, "addon_unchanged": True,
        "credentials_exported": False, "runtime_changed": False,
        "chatgpt_tool_call": False, **projected,
    }
    print("WEB18_TUNNEL_STABILITY " + json.dumps(result, sort_keys=True),
          flush=True)


if __name__ == "__main__":
    main()
