"""WEB-18 non-mutating systemd tunnel postmortem.

Only allowlisted systemd enum/numeric properties and classified log categories
are returned. Never print raw journal, config, environment, secrets, browser
state or task data. Requires the expected live core SHA and inactive unit.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

CORE = Path("/opt/ai-agent-engine/current")
UNIT = "ae-web18-tunnel.service"
_KEYS = ("LoadState", "ActiveState", "SubState", "Result", "ExecMainCode",
         "ExecMainStatus", "NRestarts", "UnitFileState")
_ALLOWED = {
    "LoadState": {"loaded", "not-found", "error", "masked"},
    "ActiveState": {"active", "inactive", "failed", "activating", "deactivating", "reloading"},
    "SubState": {"dead", "failed", "running", "auto-restart", "exited", "start", "stop", "stop-sigterm"},
    "Result": {"success", "exit-code", "signal", "timeout", "resources", "protocol", "core-dump", "watchdog", "start-limit-hit"},
    "ExecMainCode": {"0", "1", "2", "3"},
    "UnitFileState": {"enabled", "disabled", "static", "masked", "indirect", "generated"},
}
_PATTERNS = (
    ("CLI_USAGE", re.compile(r"unknown (?:command|flag)|invalid argument|unrecognized option", re.I)),
    ("CONFIG_PARSE", re.compile(r"(?:yaml|config(?:uration)?).{0,55}(?:error|invalid|parse|decode|unmarshal)|(?:failed to |cannot )?parse [^\\n]{0,70}config", re.I)),
    ("FILE_OR_PATH_MISSING", re.compile(r"no such file or directory|file not found|not found in path", re.I)),
    ("FILE_ACCESS_DENIED", re.compile(r"permission denied|access denied|read-only file system|operation not permitted", re.I)),
    ("LISTEN_PORT_COLLISION", re.compile(r"address already in use|bind:.*in use|listen tcp.*in use", re.I)),
    ("TRANSPORT_AUTH", re.compile(r"unauthori[sz]ed|forbidden|\b401\b|\b403\b", re.I)),
    ("TLS_OR_DNS", re.compile(r"tls handshake|x509:|certificate verify|no such host|dns lookup|lookup .* failed", re.I)),
    ("CONNECTIVITY", re.compile(r"failed to connect|connection refused|connection reset|network is unreachable|could not connect", re.I)),
    ("TIMEOUT", re.compile(r"deadline exceeded|timed out|timeout", re.I)),
    ("PROCESS_EXIT", re.compile(r"main process exited|control process exited|start request repeated too quickly|failed with result", re.I)),
)


def safe_properties(text: str) -> dict:
    result = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key not in _KEYS:
            continue
        if key == "NRestarts" or key == "ExecMainStatus":
            if re.fullmatch(r"\d{1,6}", value):
                result[key] = min(int(value), 100000)
        elif value in _ALLOWED.get(key, set()):
            result[key] = value
        else:
            result[key] = "unknown"
    return result


def safe_journal_categories(raw: str) -> dict:
    counters: dict[str, int] = {}
    for line in raw.splitlines()[-200:]:
        for code, pattern in _PATTERNS:
            if pattern.search(line):
                counters[code] = min(200, counters.get(code, 0) + 1)
                break
    return counters


def _run(*args: str):
    return subprocess.run(args, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, timeout=30, check=False)


def main() -> None:
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0
            or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(CORE) != "releases/" + expected):
        raise RuntimeError("WEB18_POSTMORTEM_BASELINE_CHANGED")
    if _run("/usr/bin/systemctl", "is-active", "--quiet", UNIT).returncode == 0:
        raise RuntimeError("WEB18_POSTMORTEM_ACTIVE_HOLD")
    properties = _run("/usr/bin/systemctl", "show", UNIT, *[
        "-p" + key for key in _KEYS])
    if properties.returncode:
        raise RuntimeError("WEB18_POSTMORTEM_SYSTEMD_UNAVAILABLE")
    logs = _run("/usr/bin/journalctl", "--unit", UNIT, "--no-pager",
                "--output", "cat", "--lines", "200")
    # The raw journal is held solely within this process. No snippets,
    # unknown fields or exception strings are returned.
    categories = safe_journal_categories(logs.stdout) if logs.returncode == 0 else {}
    status = safe_properties(properties.stdout)
    report = {"core_baseline_unchanged": True,
              "unit_inactive": True,
              "systemd": status,
              "journal_readable": logs.returncode == 0,
              "journal_categories": categories,
              "raw_log_exported": False,
              "secrets_exported": False,
              "runtime_changes": False}
    print("WEB18_TUNNEL_POSTMORTEM " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
