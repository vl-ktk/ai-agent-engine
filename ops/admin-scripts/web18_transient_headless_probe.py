"""Probe headless Chromium with a session bus under minimal transient systemd.

Unlike the full persistent service, this isolates systemd-run's launch
environment. A unique 45-second unit is always stopped and not enabled.
Existing owner profile is reused; no ChatGPT navigation, Send or data export.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve().parent


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def command(args: list[str], timeout: int = 20) -> bool:
    result = subprocess.run(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=timeout, check=False)
    return result.returncode == 0


def main() -> None:
    browser = load("web18_persistent_chromium")
    direct = load("web18_existing_profile_probe")
    browser.preflight()
    browser.recover_expired_singleton()
    browser.preflight()
    request_id = os.environ["AE_REQUEST_ID"]
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise RuntimeError("authenticated owner request required")
    unit = "aeweb18-test-" + request_id[:8] + ".service"
    if browser.active(unit):
        raise RuntimeError("transient diagnostic unit already exists; HOLD")
    account = pwd.getpwnam("ae-runtime")
    xdg = Path(tempfile.mkdtemp(prefix="ae-web18-systemd-xdg-", dir="/tmp"))
    started = False
    ready = False
    ever_active = False
    active_before_cleanup = False
    try:
        os.chown(xdg, account.pw_uid, account.pw_gid)
        command_line = [
            "/usr/bin/systemd-run", "--unit=" + unit,
            "--property=RuntimeMaxSec=45s",
            "--property=Type=exec",
            "--uid=ae-runtime",
            "--setenv=HOME=/home/ae-runtime",
            "--setenv=USER=ae-runtime",
            "--setenv=LOGNAME=ae-runtime",
            "--setenv=LANG=C.UTF-8",
            "--setenv=XDG_RUNTIME_DIR=" + str(xdg),
            "--", "/usr/bin/dbus-run-session", "--", "/usr/bin/chromium",
            "--headless=new", "--no-first-run",
            "--no-default-browser-check", "--disable-gpu",
            "--user-data-dir=" + str(browser.PROFILE),
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=9222", "about:blank",
        ]
        started = command(command_line, timeout=15)
        if started:
            for tick in range(60):
                active_now = browser.active(unit)
                ever_active = ever_active or active_now
                if active_now and direct.cdp_ready():
                    ready = True
                    break
                # systemd-run may return before the unit first reaches active.
                if not active_now and (ever_active or tick >= 15):
                    break
                time.sleep(.2)
            active_before_cleanup = browser.active(unit)
    finally:
        if started:
            command(["/usr/bin/systemctl", "stop", unit], timeout=20)
        shutil.rmtree(xdg)
    browser.baseline()
    print("WEB18_SYSTEMD_RUN_PROBE " + json.dumps({
        "status": "TRANSIENT_HEADLESS_PROBE",
        "minimal_systemd_start_requested": started,
        "unit_ever_active": ever_active,
        "unit_active_before_cleanup": active_before_cleanup,
        "cdp_ready_while_unit_active": ready,
        "variant": "dbus-session-headless",
        "browser_send": False,
        "chatgpt_requested": False,
        "persistent_unit_installed": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
