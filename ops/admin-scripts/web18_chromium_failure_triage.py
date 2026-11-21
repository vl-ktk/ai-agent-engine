"""Read-only classification of a failed private Chromium start on Netcup.

Raw journal lines, browser profile data, URLs and credentials never leave
the server. Only hardcoded booleans are emitted for one owner-run interval.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
UNIT = "ae-web18-chromium.service"


def classify(log: str) -> dict[str, bool]:
    indicators = {
        "profile_lock": r"Singleton(Lock|Socket|Cookie)|ProcessSingleton|profile.*in use",
        "sandbox_failure": r"No usable sandbox|zygote.*sandbox|setuid.*sandbox|namespace.*fail",
        "browser_permission_error": r"permission denied|operation not permitted|EACCES",
        "headless_display_error": r"Missing X server|ozone.*fail|cannot open display",
        "browser_crash": r"segmentation fault|signal 11|core dump|Trace/breakpoint trap",
        "chromium_devtools_started": r"DevTools listening on ws://127[.]0[.]0[.]1:9222",
        "chromium_process_exited": r"Main process exited|Deactivated successfully|Failed with result",
        "dbus_warning": r"dbus|d-bus",
    }
    return {key: re.search(pattern, log, re.IGNORECASE) is not None
            for key, pattern in indicators.items()}


def singleton_status(profile: Path) -> dict[str, bool]:
    lock = profile / "SingletonLock"
    sock = profile / "SingletonSocket"
    valid_target = False
    pid_running = False
    pid_owns_profile = False
    if lock.is_symlink():
        target = os.readlink(lock)
        found = re.fullmatch(r"([A-Za-z0-9._-]{1,100})-([1-9][0-9]{0,8})", target)
        if found and found[1] == socket.gethostname():
            valid_target = True
            pid = int(found[2])
            try:
                proc = Path("/proc") / str(pid)
                pid_running = proc.is_dir()
                if pid_running:
                    # Read process identity only; never emit command lines.
                    cmdline = (proc / "cmdline").read_bytes()[:8192]
                    pid_owns_profile = (str(profile).encode() in cmdline
                                        and b"chromium" in cmdline.lower())
            except (OSError, PermissionError):
                pass
    socket_target_live = False
    if sock.is_symlink():
        try:
            socket_target_live = stat.S_ISSOCK(sock.stat().st_mode)
        except (OSError, ValueError):
            pass
    return {"lock_target_same_host_valid": valid_target,
            "lock_pid_running": pid_running,
            "lock_pid_uses_profile": pid_owns_profile,
            "singleton_socket_target_live": socket_target_live}


def main() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("owner read-only incident inspection required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("production release changed; HOLD")
    cmd = ["/usr/bin/journalctl", "--unit=" + UNIT,
           "--since=2026-11-21 17:28:40 UTC",
           "--until=2026-11-21 17:39:10 UTC", "--no-pager", "--output=cat",
           "--lines=200"]
    result = subprocess.run(cmd, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL, timeout=15, check=False)
    if result.returncode or len(result.stdout) > 131072:
        raise RuntimeError("bounded Chromium failure journal unavailable")
    flags = classify(result.stdout)
    profile = ROOT / "owner-web18-chromium-2"
    running = subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", UNIT],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=10, check=False)
    report = {
        "status": "CHROMIUM_START_FAILURE_TRIAGED",
        "journal_entries_present": bool(result.stdout.strip()),
        "failure_signals": flags,
        "profile_directory_present": profile.is_dir() and not profile.is_symlink(),
        "singleton_lock_present": (profile / "SingletonLock").is_symlink(),
        "singleton_socket_present": (profile / "SingletonSocket").is_symlink(),
        "singleton_identity": singleton_status(profile),
        "failed_unit_still_active": running.returncode == 0,
        "persistent_unit_file_present": (Path("/etc/systemd/system") / UNIT).exists(),
        "raw_logs_exported": False,
        "profile_read": False,
        "browser_send": False,
        "production_changed": False,
    }
    print("WEB18_CHROMIUM_FAILURE " + json.dumps(
        report, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
