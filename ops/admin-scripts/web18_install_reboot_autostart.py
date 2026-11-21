"""Enable WEB-18 GUI Chromium on boot without touching its live session.

Installs a pinned copy of the already-live GUI launcher and a disabled-at-
runtime systemd oneshot (enabled for NEXT boot only). No service is started,
stopped or restarted during installation, no ChatGPT message is sent, and the
owner's private profile/controller/task DB are never copied or modified.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import stat
import subprocess


HERE = Path(__file__).resolve().parent
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
CODE_DIR = Path("/usr/local/lib/ai-agent-engine-web18-boot")
UNIT = "ae-web18-gui-autostart.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT
LIVE_UNITS = (
    "aeweb18-unlimited-48d59141-xorg.service",
    "aeweb18-unlimited-48d59141-openbox.service",
    "aeweb18-unlimited-48d59141-chromium.service",
)
PINNED_FILES = (
    "web18_unlimited_gui.py",
    "web18_persistent_chromium.py",
    "web18_prepare_browser_login.py",
)


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def command(args: list[str], timeout: int = 30) -> bool:
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def current_browser_healthy() -> bool:
    launcher = module("web18_unlimited_gui")
    browser = module("web18_persistent_chromium")
    gui = module("web18_prepare_browser_login")
    return (all(browser.active(unit) and launcher.unit_unlimited(unit)
                for unit in LIVE_UNITS)
            and gui.port_busy() and gui.loopback_only()
            and gui.chatgpt_tab_present())


def preflight() -> None:
    browser = module("web18_persistent_chromium")
    browser.baseline()
    if (os.geteuid() != 0
            or not re.fullmatch(r"[0-9a-f]{40}",
                                os.environ.get("AE_SOURCE_SHA", ""))
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED):
        raise RuntimeError("authenticated immutable owner installation required")
    if (CODE_DIR.exists() or CODE_DIR.is_symlink()
            or UNIT_PATH.exists() or UNIT_PATH.is_symlink()
            or command(["/usr/bin/systemctl", "is-enabled", "--quiet", UNIT])
            or command(["/usr/bin/systemctl", "is-active", "--quiet", UNIT])):
        raise RuntimeError("autostart already installed or occupied; HOLD")
    for parent in (CODE_DIR.parent, UNIT_PATH.parent):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) & 0o022):
            raise RuntimeError("system-level install parent untrusted; HOLD")
    profile = browser.PROFILE.lstat()
    account = pwd.getpwnam("ae-runtime")
    if (not stat.S_ISDIR(profile.st_mode) or profile.st_uid != account.pw_uid
            or stat.S_IMODE(profile.st_mode) != 0o700):
        raise RuntimeError("existing owner profile permissions changed; HOLD")
    if not current_browser_healthy():
        raise RuntimeError("existing unlimited GUI is not fully healthy; HOLD")


def unit_text(boot_id: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}", boot_id):
        raise ValueError("invalid boot unit identity")
    return f"""[Unit]
Description=AI Agent Engine WEB-18 owner GUI boot launcher
Wants=network-online.target
After=network-online.target systemd-logind.service ae-controller.service ae-backup.timer ae-host-check.timer
StartLimitIntervalSec=300
StartLimitBurst=4

[Service]
Type=oneshot
RemainAfterExit=yes
User=root
Group=root
Environment=AE_EXPECTED_CURRENT={EXPECTED}
Environment=AE_REQUEST_ID={boot_id}
Environment=AE_WEB18_AUTOSTART_REV=web18-autostart-v1
UMask=0077
NoNewPrivileges=yes
RuntimeMaxSec=infinity
TimeoutStartSec=120
Restart=on-failure
RestartSec=30
ExecStart=/usr/bin/python3 -I -u {CODE_DIR}/web18_unlimited_gui.py

[Install]
WantedBy=multi-user.target
"""


def write_exclusive(path: Path, data: bytes, mode: int) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, mode)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(mode)


def matching_file(path: Path, data: bytes) -> bool:
    return (path.is_file() and not path.is_symlink()
            and hashlib.sha256(path.read_bytes()).digest()
            == hashlib.sha256(data).digest())


def install() -> None:
    preflight()
    boot_id = secrets.token_hex(16)  # Not a credential; stable across reboots.
    content = unit_text(boot_id).encode("utf-8")
    sources = {name: (HERE / name).read_bytes() for name in PINNED_FILES}
    created_files: list[tuple[Path, bytes]] = []
    created_directory = False
    created_unit = False
    try:
        CODE_DIR.mkdir(mode=0o755)
        created_directory = True
        CODE_DIR.chmod(0o755)  # The owner-admin runner enforces umask=077.
        for name in PINNED_FILES:
            destination = CODE_DIR / name
            write_exclusive(destination, sources[name], 0o644)
            created_files.append((destination, sources[name]))
            if not matching_file(destination, sources[name]):
                raise RuntimeError("pinned boot source verification failed")
        # Recheck active release and live GUI immediately before modifying
        # the systemd configuration; another deploy must not be overwritten.
        preflight_recheck = module("web18_persistent_chromium")
        preflight_recheck.baseline()
        if not current_browser_healthy() or UNIT_PATH.exists() or UNIT_PATH.is_symlink():
            raise RuntimeError("live GUI or unit path changed; HOLD")
        write_exclusive(UNIT_PATH, content, 0o644)
        created_unit = True
        if not command(["/usr/bin/systemd-analyze", "verify", str(UNIT_PATH)]):
            raise RuntimeError("new boot unit failed systemd validation")
        if not command(["/usr/bin/systemctl", "daemon-reload"]):
            raise RuntimeError("systemd reload failed")
        # IMPORTANT: enable without --now, start, reload, restart, or stop.
        # Only the *next boot* will launch new transient GUI units.
        if not command(["/usr/bin/systemctl", "enable", UNIT]):
            raise RuntimeError("autostart enable failed")
        if not command(["/usr/bin/systemctl", "is-enabled", "--quiet", UNIT]):
            raise RuntimeError("autostart enabled state not confirmed")
        if (command(["/usr/bin/systemctl", "is-active", "--quiet", UNIT])
                or not matching_file(UNIT_PATH, content)
                or not current_browser_healthy()):
            raise RuntimeError("live GUI changed during autostart installation")
        preflight_recheck.baseline()
    except Exception:
        if created_unit:
            command(["/usr/bin/systemctl", "disable", UNIT])
            if matching_file(UNIT_PATH, content):
                UNIT_PATH.unlink()
            command(["/usr/bin/systemctl", "daemon-reload"])
        for destination, source in reversed(created_files):
            if matching_file(destination, source):
                destination.unlink()
        if created_directory:
            try:
                CODE_DIR.rmdir()  # Only empty exact newly created directory.
            except OSError:
                pass
        raise

    print("WEB18_BOOT_AUTOSTART " + json.dumps({
        "status": "OWNER_GUI_AUTOSTART_ENABLED",
        "revision": "web18-autostart-v1",
        "unit": UNIT,
        "enabled_for_next_boot": True,
        "unit_running_now": False,
        "actual_reboot_tested": False,
        "browser_gui_running_unchanged": True,
        "browser_unit_runtime_unlimited": True,
        "chromium_cdp_loopback_healthy": True,
        "browser_send": False,
        "controller_and_sqlite_untouched": True,
        "old_release_for_rollback": EXPECTED,
        "rollback_disable_unit": UNIT,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    install()
