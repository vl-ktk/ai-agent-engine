"""Stage WEB-18 CDP-capable wheel on existing Netcup without activating it.

No production symlink change, service restart, SQLite migration, secret read,
browser startup or ChatGPT request. An immutable candidate release is created
only after the owner-admin request pins its full source, manifest and wheel.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import stat
import subprocess


ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
TASKS = Path("/var/lib/ai-agent-engine-diagnostics/tasks.sqlite3")
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")


def _unchanged() -> None:
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("active Netcup release changed; HOLD")
    for unit in UNITS:
        if subprocess.run(("/usr/bin/systemctl", "is-active", "--quiet", unit),
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=10, check=False).returncode:
            raise RuntimeError("baseline Netcup service unhealthy; HOLD")


def _schema(uid: int) -> int:
    info = TASKS.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
            or any(Path(str(TASKS) + suffix).exists()
                   for suffix in ("-wal", "-shm", "-journal"))):
        raise RuntimeError("working task database cannot be safely inspected; HOLD")
    with sqlite3.connect("file:" + str(TASKS) + "?mode=ro&immutable=1", uri=True) as db:
        app = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        healthy = db.execute("PRAGMA quick_check").fetchone() == ("ok",)
    if app != 0x4145494E or version != 14 or not healthy:
        raise RuntimeError("working task database changed or unhealthy; HOLD")
    return version


def main() -> None:
    source_sha = os.environ.get("AE_SOURCE_SHA", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", source_sha)
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not all(os.environ.get(name) for name in
                       ("AE_REQUEST_ID", "AE_REQUEST_SHA", "AE_EVIDENCE"))):
        raise RuntimeError("authenticated owner stage request required")
    _unchanged()
    uid = pwd.getpwnam("ae-runtime")
    before_schema = _schema(uid.pw_uid)
    if shutil.disk_usage(ROOT).free < 512 * 1024 * 1024:
        raise RuntimeError("insufficient Netcup free space for isolated stage; HOLD")

    source = Path("infra/deploy/promotion.py")
    spec = importlib.util.spec_from_file_location("owner_promotion", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("reviewed release operator missing")
    promotion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(promotion)
    bundle = Path.cwd() / "bundle"
    wheel, manifest = promotion.verified_bundle(bundle, source_sha)
    if (manifest["source_commit"] != source_sha or not wheel.is_file()
            or not re.fullmatch(r"[0-9a-f]{64}", manifest["wheel_sha256"])):
        raise RuntimeError("immutable source/wheel mismatch")

    # A new, non-active release directory is the only material server change.
    staged = promotion.stage_release(
        bundle, ROOT, source_sha, expected_wheel_sha256=manifest["wheel_sha256"],
        interpreter="/usr/bin/python3")
    check = (
        "import importlib.metadata;"
        "from ai_agent_engine.chatgpt_web_cdp import CDPBrowserConfig,CDPBrowserPort;"
        "assert importlib.metadata.version('ai-agent-engine') == '0.3.42a0';"
        "print('WEB18_STAGED_CDP_IMPORT_PASS')"
    )
    verified = subprocess.run(
        ("/usr/sbin/runuser", "-u", "ae-runtime", "--",
         str(staged / "venv/bin/python"), "-I", "-c", check),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, timeout=40, check=False)
    if verified.returncode or verified.stdout.strip() != "WEB18_STAGED_CDP_IMPORT_PASS":
        raise RuntimeError("unprivileged staged CDP import failed; active release unchanged")

    _unchanged()
    if _schema(uid.pw_uid) != before_schema:
        raise RuntimeError("working task SQLite changed during staging; HOLD")
    evidence = Path(os.environ["AE_EVIDENCE"])
    info = evidence.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise RuntimeError("unsafe owner evidence directory")
    report = {
        "checkpoint": "WEB18_CDP_WHEEL_STAGED_INACTIVE",
        "staged_release": source_sha,
        "old_active_release": EXPECTED,
        "version": "0.3.42a0",
        "wheel_sha256": manifest["wheel_sha256"],
        "unprivileged_cdp_import": True,
        "working_sqlite_schema": before_schema,
        "active_controller_changed": False,
        "browser_authenticated": False,
        "chatgpt_send": False,
    }
    with (evidence / "web18-staged-cdp-release.json").open("x", encoding="utf-8") as output:
        json.dump(report, output, sort_keys=True, separators=(",", ":"))
        output.write("\n")
    print("WEB18_STAGE_CDP " + json.dumps(report, sort_keys=True,
                                          separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
