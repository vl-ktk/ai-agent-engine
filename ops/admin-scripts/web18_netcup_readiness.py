"""WEB-18: read-only Netcup prerequisite audit, never a ChatGPT live test.

The owner-admin workflow authenticates this reviewed script. It checks the
actual installed diagnostic backup, restores its latest existing snapshot to
disposable scratch, and reads only SQLite identity/integrity. It never
changes the production release, session secrets, SQLite or service state.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess


CURRENT = Path("/opt/ai-agent-engine/current")
TASKS = Path("/var/lib/ai-agent-engine-diagnostics/tasks.sqlite3")
BACKUP_HOOK = Path("/usr/local/libexec/ae-diagnostic-backup.py")
BACKUP_HOOK_SHA256 = "62ef63e2c9fca437ce2ab0944a6f677258001011ea1045422a460d0c59d9ddc0"
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
SCHEMA_APPLICATION_ID = 0x4145494E

_CHECK_EXISTING_SNAPSHOT = '''
import importlib.util, json
spec = importlib.util.spec_from_file_location('reviewed_backup',
    '/usr/local/libexec/ae-diagnostic-backup.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
backup = module.DiagnosticBackup()
snapshots = backup._snapshots()
if not snapshots:
    raise RuntimeError('no existing backups')
backup.verify(snapshots[-1])
result = backup.restore_smoke(snapshots[-1])
if result.get('status') != 'RESTORE_SMOKE_PASS':
    raise RuntimeError('scratch restore failed')
print(json.dumps({'snapshot_count': len(snapshots),
                  'verified': True, 'scratch_restore': True}))
'''


def _require_private_file(path: Path, uid: int, mode: int) -> None:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid
            or stat.S_IMODE(info.st_mode) != mode or info.st_nlink != 1):
        raise RuntimeError("installed Netcup prerequisite has unsafe metadata")


def _live_release(expected: str) -> None:
    if (not re.fullmatch(r"[0-9a-f]{40}", expected)
            or os.readlink(CURRENT) != "releases/" + expected):
        raise RuntimeError("Netcup release changed; HOLD")


def _task_schema(uid: int) -> int:
    _require_private_file(TASKS, uid, 0o600)
    if any(Path(str(TASKS) + suffix).exists()
           for suffix in ("-wal", "-shm", "-journal")):
        raise RuntimeError("live SQLite has sidecar; HOLD")
    with sqlite3.connect("file:" + str(TASKS) + "?mode=ro&immutable=1", uri=True) as db:
        application = db.execute("PRAGMA application_id").fetchone()[0]
        schema = db.execute("PRAGMA user_version").fetchone()[0]
        integrity = db.execute("PRAGMA quick_check").fetchone() == ("ok",)
    if application != SCHEMA_APPLICATION_ID or schema not in (14, 17) or not integrity:
        raise RuntimeError("unexpected live task SQLite identity/integrity; HOLD")
    return schema


def _backup_restore(uid: int, gid: int) -> int:
    def drop() -> None:
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)

    checked = subprocess.run(
        ("/usr/bin/python3", "-I", "-c", _CHECK_EXISTING_SNAPSHOT),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, timeout=150, check=False, preexec_fn=drop,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
    )
    if checked.returncode:
        raise RuntimeError("existing backup verification or scratch restore failed")
    try:
        record = json.loads(checked.stdout)
    except (TypeError, ValueError, UnicodeError):
        raise RuntimeError("untrusted backup verification receipt") from None
    if (set(record) != {"snapshot_count", "verified", "scratch_restore"}
            or type(record["snapshot_count"]) is not int
            or not 1 <= record["snapshot_count"] <= 100
            or record["verified"] is not True
            or record["scratch_restore"] is not True):
        raise RuntimeError("incomplete backup verification receipt")
    return record["snapshot_count"]


def main() -> None:
    if (os.geteuid() != 0 or not all(os.environ.get(key) for key in
            ("AE_REQUEST_ID", "AE_REQUEST_SHA", "AE_SOURCE_SHA", "AE_EVIDENCE"))):
        raise RuntimeError("authenticated owner-admin request required")
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    _live_release(expected)
    for unit in UNITS:
        if subprocess.run(("/usr/bin/systemctl", "is-active", "--quiet", unit),
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=10, check=False).returncode:
            raise RuntimeError("Netcup baseline service unhealthy; HOLD")

    _require_private_file(BACKUP_HOOK, 0, 0o755)
    with os.fdopen(os.open(BACKUP_HOOK, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC), "rb") as file:
        data = file.read(128 * 1024 + 1)
    if len(data) > 128 * 1024 or hashlib.sha256(data).hexdigest() != BACKUP_HOOK_SHA256:
        raise RuntimeError("installed backup hook differs from reviewed v17 version; HOLD")

    runtime = pwd.getpwnam("ae-runtime")
    before = _task_schema(runtime.pw_uid)
    count = _backup_restore(runtime.pw_uid, runtime.pw_gid)
    _live_release(expected)
    after = _task_schema(runtime.pw_uid)
    if before != after:
        raise RuntimeError("SQLite schema changed during read-only assessment; HOLD")

    evidence = Path(os.environ["AE_EVIDENCE"])
    meta = evidence.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or stat.S_IMODE(meta.st_mode) != 0o700:
        raise RuntimeError("unsafe owner evidence directory")
    report = {
        "checkpoint": "WEB18_NETCUP_READINESS_PASS",
        "live_release": expected,
        "services_active": True,
        "task_sqlite_schema": before,
        "task_sqlite_integrity": "PASS",
        "installed_backup_supports_v17": True,
        "verified_existing_backups": count,
        "scratch_restore": "PASS",
        "chatgpt_browser_live": False,
        "production_changed": False,
    }
    (evidence / "web18-netcup-readiness.json").write_text(
        json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    print("WEB18_NETCUP_READINESS " + json.dumps(report, sort_keys=True,
                                                    separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
