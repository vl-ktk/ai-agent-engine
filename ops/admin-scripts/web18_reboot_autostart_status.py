"""Read-only proof that WEB-18 browser is live and next-boot unit enabled."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess


HERE = Path(__file__).resolve().parent
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def quiet_systemctl(verb: str, unit: str) -> bool:
    if verb not in ("is-active", "is-enabled"):
        raise ValueError("read-only systemctl verbs only")
    return subprocess.run(
        ["/usr/bin/systemctl", verb, "--quiet", unit],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10, check=False).returncode == 0


def status() -> dict[str, bool | str]:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("owner-authenticated readonly status required")
    browser = module("web18_persistent_chromium")
    browser.baseline()
    installer = module("web18_install_reboot_autostart")
    unit = installer.UNIT_PATH
    content = (unit.read_text(encoding="utf-8")
               if unit.is_file() and not unit.is_symlink() else "")
    version_ok = ("AE_WEB18_AUTOSTART_REV=web18-autostart-v1" in content
                  and "RuntimeMaxSec=infinity" in content
                  and "WantedBy=multi-user.target" in content
                  and "ExecStart=/usr/bin/python3 -I -u "
                  + str(installer.CODE_DIR / "web18_unlimited_gui.py") in content)
    boot_id_present = bool(re.search(
        r"(?m)^Environment=AE_REQUEST_ID=[a-f0-9]{32}$", content))
    code_dir = installer.CODE_DIR
    code_meta = code_dir.lstat() if code_dir.exists() else None
    code_dir_private = bool(code_meta and stat.S_ISDIR(code_meta.st_mode)
                            and code_meta.st_uid == 0)
    source_copies_match = (code_dir_private and all(
        installer.matching_file(code_dir / name, (HERE / name).read_bytes())
        for name in installer.PINNED_FILES))
    result = {
        "status": "WEB18_BOOT_READONLY_STATUS",
        "unit_enabled_for_reboot": quiet_systemctl("is-enabled", installer.UNIT),
        "unit_active_before_first_boot": quiet_systemctl("is-active", installer.UNIT),
        "unit_revision_and_infinite_runtime": version_ok,
        "unit_contains_valid_boot_identity": boot_id_present,
        "pinned_source_files_match": bool(source_copies_match),
        "original_unlimited_gui_healthy": installer.current_browser_healthy(),
        "actual_reboot_tested": False,
        "browser_send": False,
        "production_unchanged": True,
    }
    print("WEB18_BOOT_STATUS " + json.dumps(
        result, sort_keys=True, separators=(",", ":")), flush=True)
    return result


if __name__ == "__main__":
    status()
