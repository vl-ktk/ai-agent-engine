"""Isolated, disposable Chromium headless diagnostic; no ChatGPT requests.

Creates a new temporary profile, opens about:blank only, checks whether
Chromium writes DevToolsActivePort, then terminates its own process group.
Never accesses the existing authenticated WEB-18 profile or production units.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess
import tempfile
import time


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"


def stderr_indicators(stderr: bytes) -> dict[str, bool]:
    # All raw stderr stays on Netcup. Only boolean hardcoded patterns leave it.
    sample = stderr[:65536].decode("utf-8", "replace")
    patterns = {
        "sandbox_error": r"No usable sandbox|zygote.*sandbox|namespace.*fail",
        "permission_error": r"permission denied|operation not permitted|EACCES",
        "profile_error": r"ProcessSingleton|SingletonLock|profile.*in use",
        "display_error": r"Missing X server|cannot open display|ozone.*fail",
        "fatal_error": r"\bFATAL\b|Trace/breakpoint trap|segmentation fault",
        "dbus_warning": r"dbus|d-bus",
        "devtools_log": r"DevTools listening on ws://",
    }
    return {name: bool(re.search(pattern, sample, re.I))
            for name, pattern in patterns.items()}


def main() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("owner diagnostic request required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("production changed; HOLD")
    owner = pwd.getpwnam("ae-runtime")
    with tempfile.TemporaryDirectory(prefix="ae-web18-smoke-", dir="/tmp") as tmp:
        base = Path(tmp)
        os.chown(base, owner.pw_uid, owner.pw_gid)
        runtime = base / "xdg"
        runtime.mkdir(mode=0o700)
        os.chown(runtime, owner.pw_uid, owner.pw_gid)
        profile = base / "fresh-profile"

        def unprivileged() -> None:
            os.setgroups([])
            os.setgid(owner.pw_gid)
            os.setuid(owner.pw_uid)

        args = ["/usr/bin/chromium", "--headless=new", "--no-first-run",
                "--no-default-browser-check", "--disable-background-networking",
                "--disable-component-update", "--disable-default-apps",
                "--no-pings", "--disable-gpu", "--no-proxy-server",
                "--user-data-dir=" + str(profile),
                "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=0", "about:blank"]
        env = {"PATH": "/usr/bin:/bin", "HOME": owner.pw_dir,
               "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": str(runtime)}
        process = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, cwd=owner.pw_dir, env=env,
            preexec_fn=unprivileged, start_new_session=True)
        started = False
        exited_before_devtools = False
        try:
            for _ in range(50):
                if (profile / "DevToolsActivePort").is_file():
                    started = True
                    break
                if process.poll() is not None:
                    exited_before_devtools = True
                    break
                time.sleep(.2)
        finally:
            # The PGID is this freshly created child PID; terminate only it.
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            try:
                _, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, stderr = process.communicate(timeout=5)
        print("WEB18_HEADLESS_SMOKE " + json.dumps({
            "status": "ISOLATED_HEADLESS_DIAGNOSTIC",
            "fresh_headless_cdp_started": started,
            "browser_exited_before_cdp": exited_before_devtools,
            "browser_exit_code": process.returncode,
            "stderr_indicators": stderr_indicators(stderr),
            "existing_profile_touched": False,
            "chatgpt_opened": False,
            "external_url_opened": False,
            "production_changed": False,
            "raw_stderr_exported": False,
        }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
