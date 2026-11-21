"""Bounded direct headless startup of the existing owner profile, no Send.

Differentiates profile incompatibility from persistent systemd-unit hardening.
No cookies, URLs, chat text, raw stderr, profile files or credentials exported.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
from pathlib import Path
import pwd
import signal
import subprocess
import shutil
import tempfile
import time


HERE = Path(__file__).resolve().parent


def load_local(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cdp_ready() -> bool:
    try:
        conn = http.client.HTTPConnection("127.0.0.1", 9222, timeout=2)
        try:
            conn.request("GET", "/json/version")
            reply = conn.getresponse()
            raw = reply.read(8193)
            return reply.status == 200 and len(raw) <= 8192
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return False


def main() -> None:
    persistent = load_local("web18_persistent_chromium")
    smoke = load_local("web18_headless_smoke")
    persistent.preflight()  # Exact release, private-profile owner, units, port.
    lock_recovered = persistent.recover_expired_singleton()
    persistent.preflight()
    user = pwd.getpwnam("ae-runtime")

    def unprivileged() -> None:
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)

    args = ["/usr/bin/chromium", "--headless=new", "--no-first-run",
            "--no-default-browser-check", "--disable-gpu",
            "--user-data-dir=" + str(persistent.PROFILE),
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=9222", "about:blank"]
    xdg = Path(tempfile.mkdtemp(prefix="ae-web18-direct-xdg-", dir="/tmp"))
    try:
        os.chown(xdg, user.pw_uid, user.pw_gid)
        env = {"PATH": "/usr/bin:/bin", "HOME": user.pw_dir,
               "USER": "ae-runtime", "LOGNAME": "ae-runtime",
               "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": str(xdg)}
        process = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, cwd=user.pw_dir, env=env,
            preexec_fn=unprivileged, start_new_session=True)
        cdp = False
        exited_early = False
        try:
            for _ in range(100):
                if cdp_ready():
                    cdp = True
                    break
                if process.poll() is not None:
                    exited_early = True
                    break
                time.sleep(.2)
        finally:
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
    finally:
        shutil.rmtree(xdg)
    persistent.baseline()
    print("WEB18_EXISTING_PROFILE_PROBE " + json.dumps({
        "status": "EXISTING_PROFILE_DIRECT_START_DIAGNOSED",
        "direct_existing_profile_cdp_ready": cdp,
        "exited_before_cdp": exited_early,
        "process_exit_code": process.returncode,
        "stale_lock_recovered": lock_recovered,
        "stderr_indicators": smoke.stderr_indicators(stderr),
        "loopback_port": 9222,
        "browser_send": False,
        "chatgpt_requested": False,
        "existing_profile_data_exported": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
