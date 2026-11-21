"""Replace the expired WEB-18 login browser with a persistent private service.

The existing owner-authenticated Chromium profile is reused without reading,
copying, deleting or exporting its contents. Only one new, dedicated headless
Chromium service is installed. No ChatGPT prompt is sent, and production core,
SQLite, secrets and three existing production units are not modified.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import errno
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import subprocess
import time


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
PROFILE = ROOT / "owner-web18-chromium-2"
PROC = Path("/proc")
UNIT = "ae-web18-chromium.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT
PROD = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
OLD_GUI = ("aeweb18-cde71037-xorg.service",
           "aeweb18-cde71037-openbox.service",
           "aeweb18-cde71037-chromium.service")


def command(args: list[str], timeout: int = 20) -> bool:
    result = subprocess.run(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=timeout, check=False)
    return result.returncode == 0


def active(unit: str) -> bool:
    return command(["/usr/bin/systemctl", "is-active", "--quiet", unit])


def port_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conn:
        conn.settimeout(.5)
        return conn.connect_ex(("127.0.0.1", 9222)) == 0


def baseline() -> None:
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner deployment required")
    if (os.readlink(ROOT / "current") != "releases/" + EXPECTED
            or not all(active(unit) for unit in PROD)):
        raise RuntimeError("production baseline changed; HOLD")


def preflight() -> None:
    baseline()
    if (UNIT_PATH.exists() or UNIT_PATH.is_symlink() or active(UNIT)
            or any(active(unit) for unit in OLD_GUI) or port_busy()
            or Path("/tmp/.X11-unix/X18").exists()):
        raise RuntimeError("browser unit, CDP port or former GUI still occupied; HOLD")
    owner = pwd.getpwnam("ae-runtime")
    info = PROFILE.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != owner.pw_uid
            or stat.S_IMODE(info.st_mode) != 0o700
            or not Path("/usr/bin/chromium").is_file()):
        raise RuntimeError("existing private owner browser profile unavailable; HOLD")


def recover_expired_singleton() -> bool:
    """Remove only a proven orphaned Chromium lock symlink, never profile data.

    Chromium's own POSIX ProcessSingleton::Create replaces the old socket and
    cookie symlinks after acquiring its lock. We neither touch those symlinks
    nor their targets. If another process might own the profile, fail closed.
    """
    lock = PROFILE / "SingletonLock"
    if not lock.is_symlink():
        return False
    old_target = os.readlink(lock)
    match = re.fullmatch(r"([A-Za-z0-9._-]{1,100})-([1-9][0-9]{0,8})",
                         old_target)
    if not match or match[1] != socket.gethostname():
        raise RuntimeError("browser lock belongs to unknown host; HOLD")
    old_pid = int(match[2])
    try:
        os.kill(old_pid, 0)
    except ProcessLookupError:
        pass
    else:
        raise RuntimeError("browser lock PID may still be active; HOLD")
    # Even a stale PID is not enough: another live process may have reused
    # this profile without its old lock. Inspect identity only, never log it.
    for entry in PROC.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            args = (entry / "cmdline").read_bytes()
        except FileNotFoundError:
            continue  # Process exited while enumerating.
        except OSError as exc:
            raise RuntimeError("unable to prove browser profile unused; HOLD") from exc
        if str(PROFILE).encode() in args:
            raise RuntimeError("another process uses the browser profile; HOLD")
    link = PROFILE / "SingletonSocket"
    if link.is_symlink():
        target = os.readlink(link)
        if not target.startswith("/tmp/") or len(target.encode()) > 103:
            raise RuntimeError("browser singleton socket path unexpected; HOLD")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            status = probe.connect_ex(target)
        if status not in (errno.ENOENT, errno.ECONNREFUSED):
            raise RuntimeError("browser singleton socket might be live; HOLD")
    preflight()
    if (os.readlink(lock) != old_target
            or lock.lstat().st_uid != PROFILE.lstat().st_uid):
        raise RuntimeError("browser singleton ownership changed; HOLD")
    lock.unlink()  # ONLY the symlink; never its target or profile contents.
    return True


def unit_text() -> str:
    return """[Unit]
Description=AI Agent Engine owner private Chromium (WEB-18)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
User=ae-runtime
Group=ae-runtime
WorkingDirectory=/home/ae-runtime
Environment=HOME=/home/ae-runtime
Environment=USER=ae-runtime
Environment=LOGNAME=ae-runtime
Environment=LANG=C.UTF-8
Environment=AE_WEB18_BROWSER_REV=web18-persistent-v1
Environment=XDG_RUNTIME_DIR=/run/ae-web18-chromium
RuntimeDirectory=ae-web18-chromium
RuntimeDirectoryMode=0700
UMask=0077
# Chromium's existing ProcessSingleton links use the host /tmp namespace.
PrivateTmp=no
# Retain Chromium's own sandbox. The ae-runtime profile started directly,
# but exited under the additional systemd restrictions. Their individual
# effects have not been isolated; match the proven unprivileged launch first.
KillMode=control-group
Restart=always
RestartSec=10
RuntimeMaxSec=infinity
TimeoutStopSec=25
ExecStart=/usr/bin/chromium --headless=new --no-first-run --no-default-browser-check --disable-gpu --user-data-dir=/opt/ai-agent-engine/owner-web18-chromium-2 --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222 https://chatgpt.com/

[Install]
WantedBy=multi-user.target
"""


def installed_cdp() -> tuple[bool, bool]:
    if not active(UNIT) or not port_busy():
        return False, False
    result = subprocess.run(["/usr/bin/ss", "-H", "-lnt"],
                            capture_output=True, text=True, timeout=8, check=False)
    if result.returncode:
        return False, False
    listening = [line.split()[3] for line in result.stdout.splitlines()
                 if len(line.split()) >= 4
                 and line.split()[3].rsplit(":", 1)[-1] == "9222"]
    if (not listening or any(address not in
            ("127.0.0.1:9222", "[::1]:9222") for address in listening)):
        return False, False
    try:
        conn = http.client.HTTPConnection("127.0.0.1", 9222, timeout=4)
        try:
            conn.request("GET", "/json/list")
            response = conn.getresponse()
            raw = response.read(65537)
        finally:
            conn.close()
        tabs = json.loads(raw)
    except (OSError, ValueError, http.client.HTTPException):
        return False, False
    if response.status != 200 or len(raw) > 65536 or type(tabs) is not list:
        return False, False
    has_chatgpt = any(type(tab) is dict and tab.get("type") == "page"
                      and type(tab.get("url")) is str
                      and tab["url"].startswith("https://chatgpt.com/") for tab in tabs)
    return True, has_chatgpt


def health_failure_diagnostics() -> dict[str, bool]:
    """Only fixed booleans, never systemd logs, profile data or CDP URLs."""
    flags = {"unit_active": active(UNIT), "port_9222_reachable": port_busy()}
    command_line = ["/usr/bin/systemctl", "show", UNIT,
                    "--property=ActiveState,Result,MainPID,ExecMainStatus,NRestarts"]
    try:
        info = subprocess.run(command_line, capture_output=True, text=True,
                              timeout=8, check=False)
        data = dict(line.split("=", 1) for line in info.stdout.splitlines()
                    if line.count("=") == 1) if info.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired):
        data = {}
    flags.update({
        "systemd_active_state_active": data.get("ActiveState") == "active",
        "systemd_result_exit_code": data.get("Result") == "exit-code",
        "systemd_result_success": data.get("Result") == "success",
        "systemd_main_pid_nonzero": data.get("MainPID", "0").isdecimal()
        and int(data.get("MainPID", "0")) > 0,
        "systemd_main_exit_zero": data.get("ExecMainStatus") == "0",
        "systemd_restarted_at_least_once": data.get("NRestarts", "0").isdecimal()
        and int(data.get("NRestarts", "0")) > 0,
    })
    try:
        conn = http.client.HTTPConnection("127.0.0.1", 9222, timeout=2)
        try:
            conn.request("GET", "/json/version")
            reply = conn.getresponse()
            flags["cdp_version_http_200"] = reply.status == 200
            reply.read(8193)
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        flags["cdp_version_http_200"] = False
    flags["cdp_list_health_ready"] = installed_cdp()[0]
    return flags


def install() -> None:
    preflight()
    content = unit_text().encode("utf-8")
    temp = UNIT_PATH.with_name(UNIT_PATH.name + "." + os.environ["AE_REQUEST_ID"] + ".tmp")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temp, flags, 0o644)
    created = False
    stale_lock_recovered = False
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        preflight()
        stale_lock_recovered = recover_expired_singleton()
        # link(2) refuses an already installed unit, unlike rename(2) which
        # could overwrite another administrator's concurrent change.
        os.link(temp, UNIT_PATH, follow_symlinks=False)
        created = True
        temp.unlink()
        if not command(["/usr/bin/systemctl", "daemon-reload"]):
            raise RuntimeError("systemd reload failed")
        if not command(["/usr/bin/systemctl", "enable", "--now", UNIT]):
            raise RuntimeError("owner browser could not start")
        has_chatgpt_tab = False
        for _ in range(35):
            cdp_ready, has_chatgpt_tab = installed_cdp()
            if cdp_ready:
                break
            time.sleep(1)
        else:
            print("WEB18_CHROMIUM_HEALTH_DIAG " + json.dumps(
                health_failure_diagnostics(), sort_keys=True,
                separators=(",", ":")), flush=True)
            raise RuntimeError("persistent Chromium health check failed")
        baseline()
    except Exception:
        # Roll back only this newly created unit. Keep the private profile,
        # old expired GUI and the production release untouched.
        if created:
            command(["/usr/bin/systemctl", "disable", "--now", UNIT])
            try:
                if (UNIT_PATH.is_file() and not UNIT_PATH.is_symlink()
                        and hashlib.sha256(UNIT_PATH.read_bytes()).digest()
                        == hashlib.sha256(content).digest()):
                    UNIT_PATH.unlink()
            finally:
                command(["/usr/bin/systemctl", "daemon-reload"])
        elif temp.exists():
            temp.unlink()
        raise

    print("WEB18_PERSISTENT_CHROMIUM " + json.dumps({
        "status": "PRIVATE_CHROMIUM_PERSISTENT_ACTIVE",
        "unit": UNIT,
        "browser_service_revision": "web18-persistent-v1",
        "runtime_max_seconds": None,
        "restarts_when_exited": True,
        "start_on_reboot": True,
        "cdp_loopback_only": True,
        "profile_reused_without_reading": True,
        "expired_singleton_lock_recovered": stale_lock_recovered,
        "chatgpt_tab_present": has_chatgpt_tab,
        "chatgpt_auth_verified": False,
        "browser_send": False,
        "production_unchanged": True,
        "old_release_for_rollback": EXPECTED,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    install()
