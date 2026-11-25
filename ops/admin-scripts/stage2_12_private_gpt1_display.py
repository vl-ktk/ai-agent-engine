"""Owner-requested one-time display on the authenticated provider KVM console.

This is NOT a login session or root shell. Only root can read the source
credential, and the exact text is written solely to an unused root-controlled
VT. No network endpoint, authentication change, secret copy, or log of values.
The owner explicitly requested delivery through the Netcup SCP Screen.
Anyone authorized to view that provider console can see its screen.
"""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import stat
import struct
import subprocess
import sys
import time

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "ca406a95ee48cd24a7ec9daeda591fe242d8043e"
TTY = "/dev/tty8"
VT = 8
SECRET = "/etc/ae-keycloak/agent-profile-credentials.json"
CLEAR = b"\x1b[0m\x1b[2J\x1b[3J\x1b[H"
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer",
         "ae-web18-browser.service", "ae-keycloak.service", "ae-oauth-edge.service")


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run(args, *, check=True, timeout=12):
    r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=timeout, check=False)
    if check:
        need(r.returncode == 0, "CONSOLE_COMMAND_HOLD")
    return r


def active(unit):
    return run(["/usr/bin/systemctl", "is-active", "--quiet", unit],
               check=False).returncode == 0


def baseline():
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and os.readlink("/opt/ai-agent-engine/current") == "releases/"+CORE
         and os.readlink("/opt/ai-agent-engine/web18-mcp/current") == "releases/"+ADDON,
         "RELEASE_HOLD")
    need(all(active(u) for u in UNITS), "SERVICE_HOLD")
    spec = importlib.util.spec_from_file_location(
        "owner_base", Path(__file__).with_name("web18_authorized_project_bind.py"))
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    base.compare_main()


def current_vt():
    s = run(["/usr/bin/fgconsole"]).stdout.strip()
    need(re.fullmatch(rb"[1-9][0-9]?", s) is not None, "FOREGROUND_VT_HOLD")
    return int(s)


def ensure_unused(fd):
    # Kernel allocation bit + login/session and getty checks; do not hijack an
    # existing user's terminal or stop any existing service.
    buf = bytearray(6)
    fcntl.ioctl(fd, 0x5603, buf, True)  # VT_GETSTATE
    _, _, mask = struct.unpack("HHH", buf)
    need(not (mask & (1 << VT)), "VT_ALREADY_ALLOCATED")
    need(not active("getty@tty8.service") and not active("autovt@tty8.service"),
         "VT_GETTY_PRESENT")
    who = run(["/usr/bin/who"]).stdout.splitlines()
    need(not any(b"tty8" in x.split()[1:2] for x in who), "VT_LOGIN_PRESENT")
    sessions = run(["/usr/bin/loginctl", "list-sessions", "--no-legend",
                    "--no-pager"]).stdout.splitlines()
    for row in sessions:
        if not row.split():
            continue
        sid = row.split()[0].decode("ascii")
        need(re.fullmatch("[A-Za-z0-9_-]{1,64}", sid) is not None, "SESSION_HOLD")
        tty = run(["/usr/bin/loginctl", "show-session", sid, "--value",
                   "-p", "TTY"]).stdout.strip()
        need(tty != b"tty8", "VT_SESSION_PRESENT")


def write_all(fd, data):
    while data:
        n = os.write(fd, data)
        need(n > 0, "TTY_WRITE_HOLD")
        data = data[n:]


def poke(fd):
    subprocess.run(["/usr/bin/setterm", "--blank", "poke"], stdin=fd, stdout=fd,
                   stderr=subprocess.DEVNULL,
                   env={"TERM":"linux","PATH":"/usr/bin:/bin"},
                   timeout=5, check=False)


def get_secret():
    fd = os.open(SECRET, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
             and stat.S_IMODE(st.st_mode) == 0o600 and 32 <= st.st_size <= 4096,
             "SECRET_METADATA_HOLD")
        accounts = json.loads(os.read(fd, 4097))
        need(set(accounts) == {"gpt1", "gpt2"} and accounts["gpt1"]["username"] == "gpt1", "PROFILE_FORMAT_HOLD")
        value = accounts["gpt1"]["password"]
        need(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is not None, "SECRET_FORMAT_HOLD")
        return value.encode("ascii")
    finally:
        os.close(fd)


def display(marker):
    baseline()
    previous = current_vt()
    need(previous != VT, "DISPLAY_VT_ALREADY_ACTIVE")
    control = os.open("/dev/tty0", os.O_RDONLY | os.O_NOCTTY | os.O_NOFOLLOW)
    try:
        ensure_unused(control)
    finally:
        os.close(control)
    fd = os.open(TTY, os.O_RDWR | os.O_NOCTTY | os.O_NOFOLLOW)
    switched = False
    try:
        info = os.fstat(fd)
        need(os.isatty(fd) and stat.S_ISCHR(info.st_mode) and info.st_uid == 0
             and os.major(info.st_rdev) == 4 and os.minor(info.st_rdev) == VT
             and not (stat.S_IMODE(info.st_mode) & 0o047),
             "PRIVATE_TTY_DEVICE_HOLD")
        baseline()
        fcntl.ioctl(fd, 0x4B3A, 0)  # KDSETMODE, KD_TEXT, only new VT
        run(["/usr/bin/chvt", str(VT)])
        switched = True
        need(current_vt() == VT, "VT_SWITCH_HOLD")
        poke(fd)
        write_all(fd, CLEAR + b"AI Agent Engine - private owner console\r\n")
        time.sleep(.4)
        # Confirm the kernel text buffer, never send its contents to logs.
        vf = os.open("/dev/vcs8", os.O_RDONLY | os.O_NOFOLLOW)
        try:
            screen = os.read(vf, 16384)
            need(b"AI Agent Engine" in screen, "VT_TEXT_BUFFER_HOLD")
        finally:
            os.close(vf)
        baseline()
        need(current_vt() == VT, "VT_CHANGED")
        value = get_secret()
        write_all(fd, b"\r\nUsername: gpt1\r\nPassword:\r\n\r\n" + value
                  + b"\r\n\r\nCopy to the Keycloak sign-in form. Do not screenshot.\r\n"
                    b"This screen clears automatically after 10 minutes.\r\n")
        del value
        marker.write_text("DISPLAYED\n", encoding="ascii")
        end = time.monotonic() + 600
        while time.monotonic() < end and current_vt() == VT:
            time.sleep(1)
    finally:
        # Never switch away from another VT selected by the owner.
        try:
            write_all(fd, CLEAR)
        finally:
            os.close(fd)
            if switched and current_vt() == VT:
                run(["/usr/bin/chvt", str(previous)])
            run(["/usr/bin/deallocvt", str(VT)], check=False)


def main():
    baseline()
    req = os.environ.get("AE_REQUEST_ID", "")
    need(re.fullmatch("[0-9a-f]{32}", req) is not None, "REQUEST_HOLD")
    marker = Path("/run/ae-owner-display-" + req)
    unit = "ae-owner-scp-display-" + req[:16]
    need(not marker.exists() and not active(unit+".service"), "DISPLAY_EXISTS")
    # No secret values in arguments or environment. One private, bounded
    # service with a fixed program and an independently readable status marker.
    args = ["/usr/bin/systemd-run", "--unit="+unit,
            "--property=RuntimeMaxSec=630", "--property=TimeoutStopSec=10",
            "--property=UMask=0077", "--property=StandardOutput=null",
            "--property=StandardError=null",
            *["--setenv="+key+"="+os.environ[key] for key in
              ("AE_EXPECTED_CURRENT", "AE_REQUEST_SHA", "AE_REQUEST_ID")],
            "--", "/usr/bin/python3", "-I", str(Path(__file__).resolve()), "--display"]
    run(args)
    for _ in range(25):
        if marker.is_file():
            state = marker.read_text(encoding="ascii").strip()
            need(state == "DISPLAYED", state if re.fullmatch("[A-Z0-9_]{1,80}", state)
                 else "DISPLAY_WORKER_HOLD")
            print("OWNER_SCP_DISPLAY DISPLAYED_KERNEL_BUFFER_VERIFIED TTL_600S", flush=True)
            return
        if not active(unit+".service"):
            break
        time.sleep(1)
    raise RuntimeError("DISPLAY_WORKER_NOT_READY")


def stop(_signum, _frame):
    raise SystemExit(0)


if __name__ == "__main__":
    if sys.argv[1:] == ["--display"]:
        signal.signal(signal.SIGTERM, stop)
        marker = Path("/run/ae-owner-display-" + os.environ["AE_REQUEST_ID"])
        try:
            display(marker)
        except Exception as e:
            if not marker.exists():
                code = str(e)
                marker.write_text(code if re.fullmatch("[A-Z0-9_]{1,80}", code)
                                  else "DISPLAY_WORKER_ERROR", encoding="ascii")
            raise SystemExit(1) from None
    else:
        try:
            main()
        except Exception as e:
            code = str(e)
            print("OWNER_SCP_DISPLAY HOLD_" +
                  (code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "OTHER"),
                  flush=True)
            raise SystemExit(1) from None
