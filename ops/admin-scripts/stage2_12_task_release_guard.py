"""Read-only task drain checks and offline-testable addon transition.

Call the drain check only after all writers and ingress have stopped for a
pointer change. It does not revoke, delete, migrate or export task data.
"""
from contextlib import closing
import math
from pathlib import Path
import sqlite3
import time


def check_drain(path, direction, *, now=None):
    if direction not in ("upgrade", "rollback", "rollback_before_ingress"):
        raise ValueError("INVALID_TRANSITION")
    now = time.time() if now is None else now
    if type(now) not in (int, float) or not math.isfinite(now):
        raise RuntimeError("CLOCK_HOLD")
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("TASK_DB_HOLD")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise RuntimeError("TASK_DB_INTEGRITY_HOLD")
        tables = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "ae_task_capabilities" not in tables:
            raise RuntimeError("CAPABILITY_SCHEMA_HOLD")
        assignments = "ae_task_assignments" in tables
        if direction == "upgrade":
            query = """SELECT count(*) FROM ae_task_capabilities c
                WHERE c.completed_at IS NULL AND c.revoked=0 AND c.expires_at>?"""
            if assignments:
                query += """ AND NOT EXISTS (SELECT 1 FROM ae_task_assignments a
                    WHERE a.owner_id=c.owner_id AND a.project_id=c.project_id
                    AND a.task_id=c.task_id)"""
            if db.execute(query, (now,)).fetchone()[0]:
                raise RuntimeError("LEGACY_GRANTS_ACTIVE")
        else:
            if not assignments:
                if direction == "rollback_before_ingress":
                    return  # startup did not create the new table; ingress stayed closed
                raise RuntimeError("ASSIGNMENT_SCHEMA_HOLD")
            # Include unissued and revoked assignments: the new store can still
            # issue them. Only completed or expired tasks may be left behind.
            if db.execute("""SELECT count(*) FROM ae_task_assignments a
                LEFT JOIN ae_task_capabilities c ON c.owner_id=a.owner_id
                AND c.project_id=a.project_id AND c.task_id=a.task_id
                WHERE a.expires_at>? AND c.completed_at IS NULL""",
                (now,)).fetchone()[0]:
                raise RuntimeError("NEW_ASSIGNMENTS_PENDING")


def switch(*, old, new, stop, start_local, start_ingress, current, swap,
           stopped_check, drain, verify_local, verify_ingress):
    """Only the pinned pointer changes. Never restore an old database snapshot."""
    if old == new or current() != old:
        raise RuntimeError("ADDON_BASELINE_HOLD")
    ingress_attempted = False
    try:
        stop()
        stopped_check()
        drain("upgrade")
        if current() != old:
            raise RuntimeError("ADDON_DRIFT")
        swap(new)
        start_local()
        verify_local(new)
        ingress_attempted = True
        start_ingress()
        verify_ingress(new)
    except Exception:
        target = current()
        if target not in (old, new):
            raise RuntimeError("UNEXPECTED_ADDON_HOLD") from None
        stop()
        stopped_check()
        if target == new:
            try:
                drain("rollback" if ingress_attempted else "rollback_before_ingress")
            except Exception:
                # Keep the new source when downgrade safety is uncertain.
                try:
                    start_local()
                    verify_local(new)
                    start_ingress()
                    verify_ingress(new)
                except Exception:
                    stop()
                raise RuntimeError("ROLLBACK_BLOCKED_NEW_SOURCE_RETAINED") from None
            if current() != new:
                raise RuntimeError("ADDON_DRIFT")
            swap(old)
        elif current() != old:
            raise RuntimeError("ADDON_DRIFT")
        start_local()
        verify_local(old)
        start_ingress()
        verify_ingress(old)
        raise
