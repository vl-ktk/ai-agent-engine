"""Read-only post-install proof of persistent WEB-18 Chromium on Netcup.

Checks service enabled/active, version, unlimited runtime, exact production
baseline and localhost CDP. No cookies, credentials or chat text are read.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
UNIT = "ae-web18-chromium.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT


def quiet_systemctl(verb: str, unit: str) -> bool:
    result = subprocess.run(["/usr/bin/systemctl", verb, "--quiet", unit],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=10, check=False)
    return result.returncode == 0


def main() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner readonly status required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("production release changed; HOLD")
    prod = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
    if not all(quiet_systemctl("is-active", x) for x in prod):
        raise RuntimeError("production services no longer match baseline; HOLD")
    if not UNIT_PATH.is_file() or UNIT_PATH.is_symlink():
        unit_text = ""
    else:
        unit_text = UNIT_PATH.read_text(encoding="utf-8")
    src = Path(__file__).with_name("web18_persistent_chromium.py")
    spec = importlib.util.spec_from_file_location("web18_persistent_chromium", src)
    assert spec and spec.loader
    browser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(browser)
    cdp_ready, chatgpt_tab = browser.installed_cdp()
    print("WEB18_PERSISTENT_STATUS " + json.dumps({
        "status": "PERSISTENT_CHROMIUM_READONLY_STATUS",
        "unit_active": quiet_systemctl("is-active", UNIT),
        "unit_enabled_for_reboot": quiet_systemctl("is-enabled", UNIT),
        "revision_v1_installed": "AE_WEB18_BROWSER_REV=web18-persistent-v1" in unit_text,
        "runtime_unlimited_in_unit": "RuntimeMaxSec=infinity" in unit_text,
        "autorestart_in_unit": "Restart=always" in unit_text,
        "user_ae_runtime_in_unit": "User=ae-runtime" in unit_text,
        "cdp_loopback_healthy": cdp_ready,
        "chatgpt_tab_present": chatgpt_tab,
        "browser_send": False,
        "production_unchanged": True,
        "raw_profile_read": False,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
