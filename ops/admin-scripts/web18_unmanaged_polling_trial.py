"""One-shot independent HTTPS-polling trial without managed cloudflared.

Starts a temporary copy of the existing owner's tunnel config, disabling
cloudflared.managed ONLY in that copy. It never changes or starts the installed
systemd tunnel unit, browser profiles, task database, private API key or source
release. Health is observed on an ephemeral loopback port, then the disposable
process and its own files are removed. No secret/log contents reach stdout.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-tunnel.service"
CONFIG = STATE / "tunnel" / "config.yaml"
CLIENT = ROOT / "web18-mcp" / "tools" / "v0.0.21" / "tunnel-client"
ATOM = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
COMPONENTS = ("control-plane", "mcp", "oauth", "cloudflared", "response-delivery")


def sanitized_health(value):
    if not isinstance(value, dict):
        return {}
    components = value.get("components")
    if not isinstance(components, dict):
        return {}
    answer = {}
    for name in COMPONENTS:
        component = components.get(name)
        if not isinstance(component, dict):
            continue
        item = {}
        for attr in ("status", "state", "reason_code"):
            cell = component.get(attr)
            if isinstance(cell, str) and ATOM.fullmatch(cell):
                item[attr] = cell
        if item:
            answer[name] = item
    return answer


def preflight(expected):
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(ROOT / "current") != "releases/" + expected):
        raise RuntimeError("WEB18_UNMANAGED_TRIAL_BASELINE_HOLD")
    if subprocess.run(
            ("/usr/bin/systemctl", "is-active", "--quiet", UNIT),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, timeout=10).returncode == 0:
        raise RuntimeError("WEB18_UNMANAGED_TRIAL_UNIT_ACTIVE_HOLD")
    if subprocess.run(
            ("/usr/bin/systemctl", "is-active", "--quiet", "ae-web18-browser.service"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, timeout=10).returncode != 0:
        raise RuntimeError("WEB18_UNMANAGED_TRIAL_MCP_HOLD")
    owner = pwd.getpwnam("ae-runtime")
    for path, uid in ((CONFIG, owner.pw_uid), (CLIENT, 0)):
        metadata = path.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != uid
                or metadata.st_nlink != 1
                or stat.S_IMODE(metadata.st_mode) & 0o022
                or (path == CONFIG and stat.S_IMODE(metadata.st_mode) & 0o077)):
            raise RuntimeError("WEB18_UNMANAGED_TRIAL_FILE_HOLD")
    return owner


def reserve_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def private_trial_config(original: str, folder: Path, port: int):
    # Pin the expected exact production snippets. No yaml parser required,
    # and no accidental option or extra channel can be introduced.
    substitutions = (
        ("cloudflared:\n  managed: true\n", "cloudflared:\n  managed: false\n"),
        ("  listen_addr: 127.0.0.1:9382\n",
         f"  listen_addr: 127.0.0.1:{port}\n"),
        (f"  file: {STATE}/tunnel/runtime.ndjson\n",
         f"  file: {folder}/runtime.ndjson\n"),
    )
    out = original
    for old, new in substitutions:
        if out.count(old) != 1:
            raise RuntimeError("WEB18_UNMANAGED_TRIAL_CONFIG_CHANGED_HOLD")
        out = out.replace(old, new, 1)
    return out


def _probe(opener, url):
    try:
        with opener.open(url, timeout=2) as response:
            return response.status, response.read(65_537)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (TimeoutError, urllib.error.URLError, OSError):
        return None, b""


def _log_classes(path: Path):
    if not path.is_file():
        return {}
    output = {"CLOUDFLARED": 0, "CONTROL_PLANE": 0, "CONFIG": 0, "OTHER": 0}
    raw = path.read_bytes()[-262144:]
    for line in raw.splitlines()[-120:]:
        text = line.decode("utf-8", "replace").lower()
        if "cloudflared" in text:
            output["CLOUDFLARED"] += 1
        elif "control-plane" in text or "control plane" in text:
            output["CONTROL_PLANE"] += 1
        elif "config" in text or "yaml" in text:
            output["CONFIG"] += 1
        else:
            output["OTHER"] += 1
    return output


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    owner = preflight(expected)
    original = CONFIG.read_text(encoding="utf-8")
    folder = Path(tempfile.mkdtemp(prefix="polling-trial-", dir=STATE / "tunnel"))
    folder.chmod(0o700)
    os.chown(folder, owner.pw_uid, owner.pw_gid)
    proc = None
    try:
        port = reserve_port()
        config = private_trial_config(original, folder, port)
        cfg = folder / "config.yaml"
        cfg.write_text(config, encoding="utf-8")
        cfg.chmod(0o600)
        os.chown(cfg, owner.pw_uid, owner.pw_gid)
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
               "HOME": str(folder)}
        doctor = subprocess.run(
            ("/usr/sbin/runuser", "-u", "ae-runtime", "--", str(CLIENT),
             "doctor", "--config", str(cfg), "--explain", "--json"),
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, timeout=40, check=False)
        if doctor.returncode != 0:
            raise RuntimeError("WEB18_UNMANAGED_TRIAL_DOCTOR_HOLD")

        # Child receives only a private config *path*, never a secret argument.
        def drop_privileges():
            os.setgroups([])
            os.setgid(owner.pw_gid)
            os.setuid(owner.pw_uid)

        proc = subprocess.Popen(
            (str(CLIENT), "run", "--config", str(cfg)),
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
            preexec_fn=drop_privileges)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        health_seen = False
        ready = False
        latest = {}
        started = time.monotonic()
        while time.monotonic() - started < 70:
            if proc.poll() is not None:
                break
            status, data = _probe(opener, f"http://127.0.0.1:{port}/health?details=true")
            if status == 200:
                health_seen = True
                try:
                    latest = sanitized_health(json.loads(data))
                except (ValueError, TypeError):
                    pass
            status, _ = _probe(opener, f"http://127.0.0.1:{port}/readyz")
            if status == 200:
                ready = True
                break
            time.sleep(1)
        result = {
            "unmanaged_cloudflared_trial": True,
            "doctor_pass": True, "health_reachable": health_seen,
            "ready": ready,
            "process_alive_before_stop": proc.poll() is None,
            "components": latest, "log_categories": _log_classes(folder / "runtime.ndjson"),
            "existing_unit_modified": False, "task_database_modified": False,
            "real_browser_action": False, "credential_exported": False,
        }
    finally:
        if proc is not None:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=8)
            else:
                proc.wait(timeout=5)
        shutil.rmtree(folder)
    # Validate the immutable baseline and service remained untouched.
    preflight(expected)
    print("WEB18_UNMANAGED_POLLING_TRIAL " + json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
