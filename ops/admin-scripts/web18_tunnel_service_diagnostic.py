"""Read only bounded and sanitized systemd evidence for WEB-18 Tunnel.

Never print journal messages, environment, process arguments, keys, URLs,
browser content or host files. The private service must be INACTIVE, so this
audit cannot create a browser task or reconnect to OpenAI.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path("/opt/ai-agent-engine/current")
UNIT = "ae-web18-tunnel.service"
VALID_RESULTS = frozenset((
    "success", "exit-code", "signal", "core-dump", "timeout", "watchdog",
    "start-limit-hit", "resources", "protocol", "dependency", "oom-kill",
))
VALID_STATES = frozenset(("inactive", "failed", "dead", "exited", "auto-restart",
                          "running", "activating", "deactivating"))
PATTERNS = (
    ("cli_argument", (r"unknown flag", r"unknown command", r"flag provided but not defined")),
    ("config_parse", (r"invalid configuration", r"failed to parse", r"yaml:", r"unknown field")),
    ("file_permission", (r"permission denied", r"access denied", r"operation not permitted")),
    ("file_missing", (r"no such file or directory", r"cannot find", r"file not found")),
    ("network_bind", (r"address already in use", r"listen tcp", r"bind:")),
    ("control_plane", (r"control.plane", r"poll channel", r"polling")),
    ("cloudflared", (r"cloudflared", r"cloudflare", r"tunnel transport")),
    ("auth", (r"unauthori[sz]ed", r"invalid credential", r"invalid api key", r"status 401", r"status 403")),
    ("tls", (r"certificate verify", r"x509:", r"tls handshake")),
    ("process_exit", (r"main process exited", r"failed with result", r"code=exited")),
    ("general_error", (r"error", r"failed", r"fatal", r"panic")),
)


def classify_message(message: object) -> tuple[str, ...]:
    """No raw values, even when journal messages contain credentials."""
    if not isinstance(message, str) or len(message) > 32768:
        return ()
    source = message.lower()
    found = []
    for kind, patterns in PATTERNS:
        if any(re.search(pattern, source) for pattern in patterns):
            found.append(kind)
    return tuple(found)


def classify_journal(output: object) -> dict[str, object]:
    if not isinstance(output, bytes) or len(output) > 160000:
        return {"log_available": False, "message_count": 0, "categories": []}
    categories = set()
    count = 0
    for line in output.splitlines()[-180:]:
        try:
            row = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(row, dict):
            continue
        count += 1
        categories.update(classify_message(row.get("MESSAGE")))
    return {"log_available": count > 0, "message_count": count,
            "categories": sorted(categories)}


def validated_systemd_properties(source: object) -> dict[str, object]:
    if not isinstance(source, str) or len(source) > 8192:
        return {"valid": False}
    props = {}
    for line in source.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k in ("ActiveState", "SubState") and v in VALID_STATES:
            props[k] = v
        elif k == "Result" and v in VALID_RESULTS:
            props[k] = v
        elif k in ("ExecMainCode", "ExecMainStatus", "NRestarts") and v.isascii() and v.isdigit() and len(v) <= 6:
            props[k] = int(v)
    return {"valid": True, "properties": props}


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}", expected)
            or os.readlink(ROOT) != "releases/" + expected):
        raise RuntimeError("WEB18_TUNNEL_JOURNAL_BASELINE_HOLD")

    args = ["/usr/bin/systemctl", "is-active", "--quiet", UNIT]
    if subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=10).returncode == 0:
        raise RuntimeError("WEB18_TUNNEL_JOURNAL_ACTIVE_HOLD")

    # Systemd's bounded named scalar properties only, no Environment or ExecStart.
    info = subprocess.run(("/usr/bin/systemctl", "show", UNIT,
        "-p", "ActiveState", "-p", "SubState", "-p", "Result",
        "-p", "ExecMainStatus", "-p", "ExecMainCode", "-p", "NRestarts"),
        capture_output=True, timeout=15)
    props = validated_systemd_properties(info.stdout.decode("utf-8", errors="replace"))
    if info.returncode:
        props = {"valid": False}

    journal = subprocess.run(("/usr/bin/journalctl", "--unit=" + UNIT,
        "--since=2026-11-23 00:00:00", "-n", "180", "-o", "json", "--no-pager"),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    notes = classify_journal(journal.stdout if journal.returncode == 0 else None)
    if subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=10).returncode == 0:
        raise RuntimeError("WEB18_TUNNEL_JOURNAL_RACE_HOLD")
    if os.readlink(ROOT) != "releases/" + expected:
        raise RuntimeError("WEB18_TUNNEL_JOURNAL_BASELINE_CHANGED")
    print("WEB18_TUNNEL_SERVICE_DIAGNOSTIC " + json.dumps({
        "read_only": True, "unit_inactive": True, "systemd": props,
        "journal": notes, "browser_actions": False,
        "credentials_read": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
