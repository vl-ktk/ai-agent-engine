"""One-time owner-requested client secret handoff to authenticated local root VT.

Never return a secret via CI, chat, network, file copy, shell arguments or
journal. Display only to an existing local root login on the provider console.
If no such login exists, refuse disclosure; never create an automatic login
or change authentication. No service or application release is changed.
"""
import importlib.util
import os
from pathlib import Path
import re
import stat
import subprocess
import time

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "ca406a95ee48cd24a7ec9daeda591fe242d8043e"
SECRET = Path("/etc/ae-keycloak/chatgpt-client.secret")
TTY = Path("/dev/tty1")
UNIT = "ae-web18-browser.service"


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run(*argv):
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=12, check=False)
    need(p.returncode == 0, "CONSOLE_QUERY_FAILED")
    return p.stdout.decode("utf-8")


def root_session():
    """Require the unique, existing, local root login on the actual seat/VT."""
    sessions = run("/usr/bin/loginctl", "list-sessions", "--no-legend",
                   "--no-pager").splitlines()
    found = []
    for line in sessions:
        parts = line.split()
        if not parts:
            continue
        session = parts[0]
        need(re.fullmatch("[A-Za-z0-9_-]{1,64}", session) is not None,
             "SESSION_ID_HOLD")
        raw = run("/usr/bin/loginctl", "show-session", session, "--no-pager",
                  "-p", "User", "-p", "Remote", "-p", "Seat", "-p", "TTY",
                  "-p", "Type", "-p", "Class", "-p", "Active", "-p", "State",
                  "-p", "LockedHint", "-p", "Leader")
        f = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
        if f.get("TTY") == "tty1":
            need(f.get("User") == "0" and f.get("Remote") == "no"
                 and f.get("Seat") == "seat0" and f.get("Type") == "tty"
                 and f.get("Class") == "user" and f.get("LockedHint") == "no"
                 and f.get("State") in ("active", "online")
                 and re.fullmatch("[1-9][0-9]{0,9}", f.get("Leader", "")),
                 "EXISTING_CONSOLE_NOT_UNLOCKED_ROOT")
            found.append((session, f["Leader"]))
        elif f.get("Seat") == "seat0" and f.get("Active") == "yes":
            raise RuntimeError("OTHER_ACTIVE_LOCAL_SESSION")
    need(len(found) == 1, "EXISTING_ROOT_CONSOLE_REQUIRED")
    # Independently corroborate local login in utmp; never accept a getty.
    who = run("/usr/bin/who").splitlines()
    rows = [line.split() for line in who if len(line.split()) >= 2 and line.split()[1] == "tty1"]
    need(len(rows) == 1 and rows[0][0] == "root", "ROOT_LOGIN_UTMP_HOLD")
    return found[0]


def main():
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and os.readlink("/opt/ai-agent-engine/current") == "releases/"+CORE
         and os.readlink("/opt/ai-agent-engine/web18-mcp/current") == "releases/"+ADDON,
         "RELEASE_HOLD")
    path = Path(__file__).with_name("web18_authorized_project_bind.py")
    spec = importlib.util.spec_from_file_location("owner_base", path)
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    base.compare_main()
    need(all(base.system_active(unit) for unit in (UNIT,"ae-keycloak.service","ae-oauth-edge.service")),
         "SERVICE_HOLD")
    session = root_session()
    fd = os.open(TTY, os.O_RDWR | os.O_NOCTTY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        need(os.isatty(fd) and stat.S_ISCHR(info.st_mode) and info.st_uid == 0
             and os.major(info.st_rdev) == 4 and os.minor(info.st_rdev) == 1,
             "ROOT_CONSOLE_DEVICE_HOLD")
        base.compare_main()
        need(root_session() == session, "SESSION_CHANGED")
        if run("/usr/bin/fgconsole").strip() != "1":
            run("/usr/bin/chvt", "1")
        time.sleep(.3)
        need(run("/usr/bin/fgconsole").strip() == "1" and root_session() == session,
             "CONSOLE_NOT_ACTIVE")
        # Wake only the existing terminal; no input injection, login or reboot.
        subprocess.run(["/usr/bin/setterm", "--blank", "poke"], stdin=fd, stdout=fd,
                       stderr=subprocess.DEVNULL, env={"TERM":"linux","PATH":"/usr/bin:/bin"},
                       timeout=5, check=True)
        base.compare_main()
        need(root_session() == session and run("/usr/bin/fgconsole").strip() == "1",
             "SESSION_CHANGED_BEFORE_DISPLAY")
        keyfd = os.open(SECRET, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            st = os.fstat(keyfd)
            need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
                 and stat.S_IMODE(st.st_mode) == 0o600 and 32 <= st.st_size <= 257,
                 "SECRET_METADATA_HOLD")
            secret = os.read(keyfd, 258).strip()
            need(re.fullmatch(rb"[A-Za-z0-9_-]{32,256}", secret) is not None,
                 "SECRET_FORMAT_HOLD")
        finally:
            os.close(keyfd)
        need(root_session() == session and run("/usr/bin/fgconsole").strip() == "1",
             "SESSION_CHANGED_BEFORE_WRITE")
        # No stdout capture: exact authenticated root virtual terminal only.
        payload = (b"\r\nAI Agent Engine - Client Secret for aie-chatgpt\r\n"
                   + secret + b"\r\nCopy directly to ChatGPT OAuth form. Do not screenshot.\r\n"
                   b"Run clear when finished.\r\n")
        need(os.write(fd, payload) == len(payload), "CONSOLE_SHORT_WRITE")
        del payload, secret
        print("OWNER_CONSOLE_SECRET DISPLAYED_TO_EXISTING_LOCAL_ROOT_ONLY", flush=True)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        print("OWNER_CONSOLE_SECRET HOLD_" +
              (code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "OTHER"), flush=True)
        raise SystemExit(1) from None
    except Exception as exc:
        print("OWNER_CONSOLE_SECRET HOLD_" + type(exc).__name__, flush=True)
        raise SystemExit(1) from None
