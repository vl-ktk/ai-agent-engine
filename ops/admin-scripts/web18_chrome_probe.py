"""Read-only Netcup browser runtime inventory for WEB-18.

No browser is launched, no CDP HTTP endpoint is queried, no tabs/sessions,
tokens, cookies, process command lines or protected project data are read.
Only known binary paths and localhost TCP listener availability are checked.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess


ROOT = Path("/opt/ai-agent-engine")
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
CHROME_CANDIDATES = (
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
    Path("/usr/bin/google-chrome"),
    Path("/opt/google/chrome/chrome"),
)
LOOPBACK_CDP_PORTS = (9222, 9223, 9224)


def _installed() -> list[str]:
    names = []
    for path in CHROME_CANDIDATES:
        try:
            info = path.stat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_mode & 0o111:
            names.append(path.name)
    return names


def _tcp_listeners() -> list[int]:
    detected = []
    for port in LOOPBACK_CDP_PORTS:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.35):
                detected.append(port)
        except OSError:
            continue
    return detected


def main() -> None:
    if (os.geteuid() != 0 or not all(os.environ.get(key) for key in
            ("AE_REQUEST_SHA", "AE_SOURCE_SHA", "AE_EVIDENCE"))):
        raise RuntimeError("owner-admin authorization required")
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(ROOT / "current") != "releases/" + expected):
        raise RuntimeError("live Netcup release changed; HOLD")
    for unit in UNITS:
        if subprocess.run(("/usr/bin/systemctl", "is-active", "--quiet", unit),
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=10, check=False).returncode:
            raise RuntimeError("live Netcup service unhealthy; HOLD")

    binaries = _installed()
    listeners = _tcp_listeners()
    report = {
        "checkpoint": "WEB18_BROWSER_RUNTIME_INVENTORY",
        "live_release": expected,
        "chrome_candidate_binaries": binaries,
        "loopback_tcp_listeners_on_known_cdp_ports": listeners,
        "browser_authentication": "NOT_CHECKED",
        "chatgpt_project_model_effort": "NOT_CHECKED",
        "browser_send": False,
        "production_changed": False,
    }
    evidence = Path(os.environ["AE_EVIDENCE"])
    info = evidence.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise RuntimeError("unsafe owner evidence directory")
    with (evidence / "web18-browser-inventory.json").open("x", encoding="utf-8") as output:
        json.dump(report, output, sort_keys=True, separators=(",", ":"))
        output.write("\n")
    print("WEB18_BROWSER_INVENTORY " + json.dumps(report, sort_keys=True,
                                                   separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
