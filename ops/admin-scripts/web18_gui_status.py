"""Read-only Netcup status of the temporary owner Chromium units.

Never starts/stops services, opens profiles, reads browser content or prints
credentials. Used when a bounded WEB-18 browser session expires.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import subprocess


EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ROOT = Path("/opt/ai-agent-engine")
PROD = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
GUI = ("aeweb18-cde71037-xorg.service",
       "aeweb18-cde71037-openbox.service",
       "aeweb18-cde71037-chromium.service")
FIELDS = ("ActiveState", "SubState", "Result", "RuntimeMaxUSec")


def unit_status(unit: str) -> dict[str, str]:
    if unit not in PROD + GUI:
        raise ValueError("unit outside owner WEB-18 scope")
    command = ["/usr/bin/systemctl", "show", unit, "--no-pager",
               *["--property=" + item for item in FIELDS]]
    result = subprocess.run(command, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL, timeout=10, check=False)
    if result.returncode:
        raise RuntimeError("unit status unavailable")
    parsed = dict(line.split("=", 1) for line in result.stdout.splitlines()
                  if "=" in line)
    if (set(parsed) != set(FIELDS)
            or parsed["ActiveState"] not in
            {"active", "inactive", "failed", "activating", "deactivating",
             "reloading", "maintenance", "refreshing"}
            or re.fullmatch(r"[a-z-]{1,40}", parsed["SubState"]) is None
            or parsed["Result"] not in
            {"success", "timeout", "exit-code", "signal", "core-dump",
             "watchdog", "resources", "protocol", "start-limit-hit",
             "oom-kill", "exec-condition", "dependency", ""}
            or re.fullmatch(r"(?:[0-9]+(?:us|ms|s|min|h|d|y)?|infinity)",
                            parsed["RuntimeMaxUSec"]) is None):
        raise RuntimeError("untrusted unit state shape")
    return parsed


def main() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("owner-administrative read-only request required")
    current_ok = os.readlink(ROOT / "current") == "releases/" + EXPECTED
    units = {name: unit_status(name) for name in PROD + GUI}
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.settimeout(1)
        cdp_listening = connection.connect_ex(("127.0.0.1", 9222)) == 0
    prod_active = all(units[name]["ActiveState"] == "active" for name in PROD)
    gui_active = all(units[name]["ActiveState"] == "active" for name in GUI)
    result = {
        "status": "OWNER_GUI_READY" if current_ok and prod_active and gui_active
                  and cdp_listening else "OWNER_GUI_HOLD",
        "expected_release_active": current_ok,
        "production_units_active": prod_active,
        "private_gui_units_active": gui_active,
        "loopback_cdp_listening": cdp_listening,
        "unit_states": units,
        "browser_navigation": False,
        "browser_send": False,
        "production_changed": False,
        "browser_profile_accessed": False,
    }
    print("WEB18_GUI_STATUS " + json.dumps(result, sort_keys=True,
                                        separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
