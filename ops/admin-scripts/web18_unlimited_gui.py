"""Restore the proven WEB-18 GUI browser without its two-hour expiry.

Creates three uniquely named transient units (Xorg, Openbox, Chromium), all
with RuntimeMaxSec=infinity. Reuses the owner's private Chrome profile without
copying credentials or sending ChatGPT messages. Production controller and
SQLite are not touched. On failure only these newly created units are stopped.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import subprocess
import time


HERE = Path(__file__).resolve().parent
XSOCKET = Path("/tmp/.X11-unix/X18")
DISPLAY = ":18"


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def command(args: list[str], timeout: int = 20) -> bool:
    result = subprocess.run(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=timeout, check=False)
    return result.returncode == 0


def unit_unlimited(unit: str) -> bool:
    """Verify the effective systemd value; do not trust only launch flags."""
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "show", unit,
             "--property=RuntimeMaxUSec", "--value"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "infinity"


def systemd_flags(unit: str) -> dict[str, bool | int | None]:
    """Only boolean/byte-sized exit diagnostics; never emit unit text."""
    result = subprocess.run(
        ["/usr/bin/systemctl", "show", unit,
         "--property=ActiveState,Result,MainPID,ExecMainStatus,NRestarts"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=8, check=False)
    values = dict(line.split("=", 1) for line in result.stdout.splitlines()
                  if line.count("=") == 1) if result.returncode == 0 else {}
    exit_string = values.get("ExecMainStatus", "")
    exit_code = int(exit_string) if (exit_string.isdecimal()
                                     and int(exit_string) <= 255) else None
    return {
        "active": values.get("ActiveState") == "active",
        "failed": values.get("ActiveState") == "failed",
        "result_exit_code": values.get("Result") == "exit-code",
        "result_success": values.get("Result") == "success",
        "main_pid_running": values.get("MainPID", "0").isdecimal()
        and int(values.get("MainPID", "0")) > 0,
        "main_exit_zero": values.get("ExecMainStatus") == "0",
        "exit_status": exit_code,
        "restarted": values.get("NRestarts", "0").isdecimal()
        and int(values.get("NRestarts", "0")) > 0,
    }


def x11_accessible(env: dict[str, str], *, unprivileged: bool = True
                   ) -> tuple[bool, bool]:
    """Read-only X11 handshake as root or ae-runtime, no screen data."""
    runuser = Path("/usr/sbin/runuser")
    xset = Path("/usr/bin/xset")
    xdpyinfo = Path("/usr/bin/xdpyinfo")
    probe = xset if xset.is_file() else xdpyinfo
    if (unprivileged and not runuser.is_file()) or not probe.is_file():
        return False, False
    cmd = ([str(runuser), "-u", "ae-runtime", "--"]
           if unprivileged else [])
    cmd.extend(["/usr/bin/env",
                *[key + "=" + value for key, value in env.items()], str(probe)])
    cmd.extend(["q"] if probe == xset else ["-display", DISPLAY])
    return True, command(cmd, timeout=10)


def x11_auth_readable(auth: Path) -> bool:
    """Check the unprivileged file access bit without reading the cookie."""
    return command(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                    "/usr/bin/test", "-r", str(auth)], timeout=8)


def prepare_runtime_dir(runtime: Path) -> None:
    """The owner runner has umask 077; user needs traverse-only parent."""
    runtime.mkdir(mode=0o755)
    runtime.chmod(0o755)  # mkdir mode is masked by the owner runner's umask.


def start_unit(unit: str, args: list[str], *, user: str | None = None,
               env: dict[str, str] | None = None) -> None:
    cmd = ["/usr/bin/systemd-run", "--unit=" + unit,
           "--property=RuntimeMaxSec=infinity",
           "--property=Restart=always", "--property=RestartSec=10",
           "--property=NoNewPrivileges=yes"]
    if user is not None:
        cmd.append("--uid=" + user)
    for key, value in (env or {}).items():
        cmd.append("--setenv=" + key + "=" + value)
    if not command([*cmd, "--", *args], timeout=25):
        raise RuntimeError("private unlimited GUI unit could not start")


def main() -> None:
    browser = module("web18_persistent_chromium")
    gui = module("web18_prepare_browser_login")
    browser.preflight()  # Exact active release, all prod units and private profile.
    if (not gui.guest_console_is_idle()
            or any(not gui.installed(package) for package in
                   ("xserver-xorg-core", "openbox", "xauth", "dbus-x11", "chromium"))
            or command(["/usr/bin/pgrep", "-f", "^/usr/lib/xorg/Xorg|^/usr/bin/Xorg"])):
        raise RuntimeError("Netcup GUI console or dependencies not idle; HOLD")
    browser.recover_expired_singleton()
    browser.preflight()
    request_id = os.environ["AE_REQUEST_ID"]
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise RuntimeError("authenticated owner request required")
    suffix = request_id[:8]
    names = ("aeweb18-unlimited-" + suffix + "-xorg",
             "aeweb18-unlimited-" + suffix + "-openbox",
             "aeweb18-unlimited-" + suffix + "-chromium")
    if any(browser.active(name + ".service") for name in names):
        raise RuntimeError("one requested browser unit already exists; HOLD")
    runtime = Path("/run") / ("aeweb18-unlimited-" + suffix)
    if runtime.exists() or runtime.is_symlink():
        raise RuntimeError("browser runtime already exists; HOLD")
    account = pwd.getpwnam("ae-runtime")
    started: list[str] = []
    x11_probe_available = False
    x11_auth_works = False
    x11_root_works = False
    x11_auth_file_readable = False
    try:
        prepare_runtime_dir(runtime)
        xdg = runtime / "xdg-runtime"
        xdg.mkdir(mode=0o700)
        os.chown(xdg, account.pw_uid, account.pw_gid)
        auth = runtime / "Xauthority"
        auth.touch(mode=0o600)
        if not command(["/usr/bin/xauth", "-f", str(auth), "add", DISPLAY,
                        ".", secrets.token_hex(16)]):
            raise RuntimeError("private Xauthority creation failed")
        os.chown(auth, account.pw_uid, account.pw_gid)
        auth.chmod(0o600)
        environment = {"HOME": account.pw_dir, "USER": "ae-runtime",
                       "LOGNAME": "ae-runtime", "LANG": "C.UTF-8",
                       "DISPLAY": DISPLAY, "XAUTHORITY": str(auth),
                       "XDG_RUNTIME_DIR": str(xdg)}
        xorg = ("/usr/lib/xorg/Xorg" if Path("/usr/lib/xorg/Xorg").is_file()
                else "/usr/bin/Xorg")
        started.append(names[0] + ".service")
        start_unit(names[0], [xorg, DISPLAY, "vt7", "-nolisten", "tcp",
                              "-auth", str(auth), "-noreset"])
        for _ in range(20):
            if XSOCKET.is_socket() and browser.active(started[0]):
                break
            time.sleep(.5)
        else:
            raise RuntimeError("unlimited Xorg not healthy")
        x11_auth_file_readable = x11_auth_readable(auth)
        for _ in range(12):
            x11_probe_available, x11_auth_works = x11_accessible(environment)
            _, x11_root_works = x11_accessible(
                environment, unprivileged=False)
            if x11_auth_works:
                break
            time.sleep(.5)
        if not x11_auth_works:
            raise RuntimeError("X11 connection denied to ae-runtime; HOLD")
        started.append(names[1] + ".service")
        start_unit(names[1], ["/usr/bin/openbox"], user="ae-runtime",
                   env=environment)
        started.append(names[2] + ".service")
        start_unit(names[2], ["/usr/bin/dbus-run-session", "--",
                              "/usr/bin/chromium", "--no-first-run",
                              "--no-default-browser-check",
                              "--user-data-dir=" + str(browser.PROFILE),
                              "--remote-debugging-address=127.0.0.1",
                              "--remote-debugging-port=9222",
                              "--new-window", "https://chatgpt.com/"],
                   user="ae-runtime", env=environment)
        for _ in range(40):
            if (gui.port_busy() and gui.chatgpt_tab_present()
                    and all(browser.active(unit) for unit in started)):
                break
            time.sleep(.5)
        else:
            raise RuntimeError("unlimited graphical Chromium/CDP not ready")
        if not gui.loopback_only():
            raise RuntimeError("CDP not proven localhost-only; HOLD")
        if not all(unit_unlimited(unit) for unit in started):
            raise RuntimeError("systemd does not confirm unlimited runtime; HOLD")
        time.sleep(2)
        if (not all(browser.active(unit) for unit in started)
                or not gui.chatgpt_tab_present()):
            raise RuntimeError("GUI browser failed short stability check; HOLD")
        browser.baseline()
    except Exception:
        if started:
            # Capture only fixed booleans BEFORE stopping our failed units.
            # No journal/profile/tab text, process argv or credentials leave host.
            try:
                print("WEB18_UNLIMITED_GUI_HEALTH " + json.dumps({
                    "units": [systemd_flags(unit) for unit in started],
                    "unlimited": [unit_unlimited(unit) for unit in started],
                    "x_socket_present": XSOCKET.is_socket(),
                    "x11_probe_available": x11_probe_available,
                    "x11_auth_works": x11_auth_works,
                    "x11_root_works": x11_root_works,
                    "x11_auth_file_readable": x11_auth_file_readable,
                    "cdp_port_reachable": gui.port_busy(),
                    "chatgpt_tab_present": gui.chatgpt_tab_present(),
                }, sort_keys=True, separators=(",", ":")), flush=True)
            except Exception:
                pass  # A diagnostics failure must not prevent scoped rollback.
        for unit in reversed(started):
            command(["/usr/bin/systemctl", "stop", unit], timeout=20)
        if (runtime.is_dir() and not runtime.is_symlink()
                and not any(browser.active(unit) for unit in started)):
            shutil.rmtree(runtime)
        raise

    print("WEB18_UNLIMITED_GUI " + json.dumps({
        "status": "UNLIMITED_GUI_BROWSER_ACTIVE",
        "browser_revision": "web18-unlimited-gui-v1",
        "runtime_max_seconds": None,
        "xorg_active": browser.active(started[0]),
        "openbox_active": browser.active(started[1]),
        "chromium_active": browser.active(started[2]),
        "cdp_loopback_only": True,
        "chatgpt_tab_present": True,
        "start_on_reboot": False,
        "browser_send": False,
        "production_unchanged": True,
        "rollback_units": started,
        "rollback_release": browser.EXPECTED,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
