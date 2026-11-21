"""Start a private, time-limited ChatGPT Chromium login on the existing VPS.

Owner logs in through the existing Netcup SCP Screen (guest VT7). No login
automation, credentials, profile export, model invocation, public CDP socket,
production release activation, database migration or service restart.
"""

from __future__ import annotations

import json
import http.client
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import socket
import stat
import subprocess
import time


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
# The first attempt stopped before Xorg/browser launch because a root-owned
# run directory prevented xauth's unprivileged lock-file creation. Use fresh
# paths: never remove or silently re-purpose a possibly occupied profile.
PROFILE = ROOT / "owner-web18-chromium-2"
RUNTIME = Path("/run/ae-web18-browser-2")
AUTH = RUNTIME / "Xauthority"
DISPLAY = ":18"
XSOCKET = Path("/tmp/.X11-unix/X18")
PORT = 9222
SESSION_SECONDS = 7200
BASELINE_UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")


def command(args: list[str], *, timeout: int = 20,
            env: dict[str, str] | None = None) -> bool:
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, check=False,
                                timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def active(unit: str) -> bool:
    return command(["/usr/bin/systemctl", "is-active", "--quiet", unit])


def baseline() -> None:
    if os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED:
        raise RuntimeError("owner-authorized exact previous release required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("active release changed; HOLD")
    if not all(active(unit) for unit in BASELINE_UNITS):
        raise RuntimeError("production service preflight failed; HOLD")


def memory_mb() -> int:
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise RuntimeError("unknown available RAM; HOLD")


def installed(package: str) -> bool:
    try:
        result = subprocess.run(
            ["/usr/bin/dpkg-query", "-W", "-f=${Status}", package],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "install ok installed"


def port_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        client.settimeout(0.4)
        return client.connect_ex(("127.0.0.1", PORT)) == 0


def chatgpt_tab_present() -> bool:
    """Inspect only in-memory CDP tab metadata; never print/store page data."""
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
    try:
        connection.request("GET", "/json/list")
        response = connection.getresponse()
        if response.status != 200:
            return False
        payload = response.read(32769)
        if len(payload) > 32768:
            return False
        pages = json.loads(payload)
        return (type(pages) is list and any(
            type(page) is dict and page.get("type") == "page"
            and type(page.get("url")) is str
            and (page["url"] == "https://chatgpt.com/"
                 or page["url"].startswith("https://chatgpt.com/"))
            for page in pages))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def loopback_only() -> bool:
    """Reject 0.0.0.0/IPv6 public CDP bindings even if localhost works."""
    try:
        output = subprocess.run(
            ["/usr/bin/ss", "-H", "-lnt"], check=True,
            capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False
    listening = [line.split()[3] for line in output.splitlines()
                 if len(line.split()) >= 4
                 and line.split()[3].rsplit(":", 1)[-1] == str(PORT)]
    return bool(listening) and all(address in
                                   (f"127.0.0.1:{PORT}", f"[::1]:{PORT}")
                                   for address in listening)


def guest_console_is_idle() -> bool:
    try:
        result = subprocess.run(
            ["/usr/bin/fgconsole"], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "1"


def preflight() -> None:
    baseline()
    if (not all(installed(name) for name in
                ("xserver-xorg-core", "openbox", "xauth", "dbus-x11"))
            or not Path("/dev/tty7").exists()
            or not Path("/usr/bin/chvt").is_file()
            or not Path("/usr/bin/xauth").is_file()
            or not Path("/usr/bin/ss").is_file()
            or not (Path("/usr/lib/xorg/Xorg").is_file()
                    or Path("/usr/bin/Xorg").is_file())):
        raise RuntimeError("existing private Netcup GUI prerequisites missing; HOLD")
    if (RUNTIME.exists() or PROFILE.exists() or XSOCKET.exists()
            or port_busy() or any(active(unit) for unit in
                               ("ae614-xorg.service", "ae614-fix-openbox.service",
                                "ae614-fix-firefox.service"))
            or command(["/usr/bin/pgrep", "-f", "^/usr/lib/xorg/Xorg|^/usr/bin/Xorg"])):
        raise RuntimeError("an existing browser/display needs owner review; HOLD")
    if shutil.disk_usage(ROOT).free < 3 * 1024**3 or memory_mb() < 2048:
        raise RuntimeError("insufficient resources for graphical Chromium; HOLD")
    account = pwd.getpwnam("ae-runtime")
    home = Path(account.pw_dir)
    info = home.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != account.pw_uid:
        raise RuntimeError("service account home is unsuitable; HOLD")
    if not guest_console_is_idle():
        raise RuntimeError("Netcup guest console is in use; HOLD")


def prepare_packages() -> bool:
    if installed("chromium"):
        return False
    env = dict(os.environ)
    env.update({"DEBIAN_FRONTEND": "noninteractive",
                "APT_LISTCHANGES_FRONTEND": "none", "NEEDRESTART_MODE": "l"})
    if not command(["/usr/bin/apt-get", "update", "-qq"], timeout=270, env=env):
        raise RuntimeError("Debian Chromium package metadata update failed")
    if not command(["/usr/bin/apt-get", "install", "-y",
                    "--no-install-recommends", "chromium"], timeout=750, env=env):
        raise RuntimeError("Debian Chromium install failed; active release unchanged")
    if not installed("chromium"):
        raise RuntimeError("Chromium binary not installed")
    return True


def transient(unit: str, args: list[str], *, user: str | None = None,
              env: dict[str, str] | None = None) -> None:
    cmd = ["/usr/bin/systemd-run", "--unit=" + unit,
           "--property=RuntimeMaxSec=" + str(SESSION_SECONDS),
           "--property=NoNewPrivileges=yes"]
    if user:
        cmd.append("--uid=" + user)
    for key, value in (env or {}).items():
        cmd.append("--setenv=" + key + "=" + value)
    if not command([*cmd, "--", *args], timeout=25):
        raise RuntimeError("private WEB18 graphical unit could not start")


def configure_xauthority(uid: int, gid: int) -> None:
    # Xauthority updates create lock files in its parent directory. That
    # directory is root-owned; write as root, then transfer ONLY the completed
    # new cookie file to the unprivileged browser account at private mode.
    AUTH.touch(mode=0o600)
    cookie = secrets.token_hex(16)
    if not command(["/usr/bin/xauth", "-f", str(AUTH), "add", DISPLAY,
                    ".", cookie]):
        raise RuntimeError("private Xauthority could not be configured")
    os.chown(AUTH, uid, gid)
    AUTH.chmod(0o600)


def start_login() -> dict[str, object]:
    account = pwd.getpwnam("ae-runtime")
    PROFILE.mkdir(mode=0o700)
    os.chown(PROFILE, account.pw_uid, account.pw_gid)
    RUNTIME.mkdir(mode=0o755)
    RUNTIME.chmod(0o755)
    (RUNTIME / "xdg-runtime").mkdir(mode=0o700)
    os.chown(RUNTIME / "xdg-runtime", account.pw_uid, account.pw_gid)
    configure_xauthority(account.pw_uid, account.pw_gid)
    suffix = os.environ["AE_REQUEST_ID"][:8]
    if not re.fullmatch(r"[0-9a-f]{8}", suffix):
        raise RuntimeError("invalid owner request ID")
    prefix = "aeweb18-" + suffix
    xorg = "/usr/lib/xorg/Xorg" if Path("/usr/lib/xorg/Xorg").is_file() else "/usr/bin/Xorg"
    environment = {"HOME": account.pw_dir, "USER": "ae-runtime",
                   "LOGNAME": "ae-runtime", "DISPLAY": DISPLAY,
                   "XAUTHORITY": str(AUTH),
                   "XDG_RUNTIME_DIR": str(RUNTIME / "xdg-runtime"),
                   "LANG": "C.UTF-8"}
    started: list[str] = []
    try:
        xunit = prefix + "-xorg"
        transient(xunit, [xorg, DISPLAY, "vt7", "-nolisten", "tcp",
                          "-auth", str(AUTH), "-noreset"])
        started.append(xunit + ".service")
        for _ in range(15):
            if XSOCKET.is_socket() and active(xunit + ".service"):
                break
            time.sleep(1)
        else:
            raise RuntimeError("private Xorg did not become available")
        wunit = prefix + "-openbox"
        transient(wunit, ["/usr/bin/openbox"], user="ae-runtime", env=environment)
        started.append(wunit + ".service")
        cunit = prefix + "-chromium"
        transient(cunit, ["/usr/bin/dbus-run-session", "--", "/usr/bin/chromium",
                          "--no-first-run", "--no-default-browser-check",
                          "--user-data-dir=" + str(PROFILE),
                          "--remote-debugging-address=127.0.0.1",
                          "--remote-debugging-port=" + str(PORT),
                          "--new-window", "https://chatgpt.com/"],
                  user="ae-runtime", env=environment)
        started.append(cunit + ".service")
        for _ in range(20):
            if (port_busy() and chatgpt_tab_present()
                    and all(active(unit) for unit in started)):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Chromium ChatGPT tab/CDP did not start; HOLD")
        if not loopback_only():
            raise RuntimeError("CDP listener is not proven localhost-only; HOLD")
        timer = prefix + "-console-return"
        if not command(["/usr/bin/systemd-run", "--unit=" + timer,
                        "--on-active=6900s", "--", "/usr/bin/chvt", "1"]):
            raise RuntimeError("automatic Netcup console return not scheduled")
        started.append(timer + ".timer")
        if not command(["/usr/bin/chvt", "7"]):
            raise RuntimeError("Netcup console could not show owner login")
        baseline()
    except Exception:
        # Only stop transient units created by this exact request. The new
        # private profile remains untouched; never delete possible login data.
        for unit in reversed(started):
            command(["/usr/bin/systemctl", "stop", unit], timeout=20)
        raise
    return {"status": "OWNER_BROWSER_LOGIN_SCREEN_READY", "browser": "chromium",
            "display": DISPLAY, "netcup_guest_vt": 7, "cdp_loopback_port": PORT,
            "profile_separate_and_private": True, "login_completed": False,
            "browser_send": False, "public_ports_opened": False,
            "active_release_changed": False, "session_max_seconds": SESSION_SECONDS}


def main() -> None:
    if (not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))
            or not re.fullmatch(r"[0-9a-f]{40}", os.environ.get("AE_SOURCE_SHA", ""))):
        raise RuntimeError("authenticated owner request required")
    preflight()
    installed_now = prepare_packages()
    # A GUI or owner console session may appear while apt is installing.
    # Re-evaluate the complete read-only gate immediately before launch.
    preflight()
    if not Path("/usr/bin/chromium").is_file():
        raise RuntimeError("Debian Chromium binary unavailable")
    report = start_login()
    report["chromium_installed_now"] = installed_now
    print("WEB18_CHROMIUM_LOGIN " + json.dumps(report, sort_keys=True,
                                               separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
