"""WEB-18 source-only durable pre-click gate; does not perform browser Send.

The UNKNOWN_SEND transition commits before any future external click.
After a crash/restart, neither UNKNOWN_SEND nor any other prior state can
be armed again automatically. Only hashes/metadata enter the private DB;
there is deliberately no live browser or provider ACK integration here.
"""

from __future__ import annotations

from contextlib import contextmanager, closing
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import Lock
import time

from .chatgpt_web_temporal import (
    TemporalDecision, TemporalFrame, TemporalSendCorrelation, _digest,
)
from .task_api import _TASK_ID


_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_APP_ID = 0x4157544A  # AWTJ - separate WEB-18 private metadata database.


class TemporalJournalHold(RuntimeError):
    """Redacted, irreversible refusal; no raw SQLite or browser details."""


@dataclass(frozen=True, slots=True)
class TemporalJournalScope:
    owner_id: str
    project_id: str
    agent_id: str
    task_id: str

    def __post_init__(self) -> None:
        if (any(type(value) is not str or not _IDENTIFIER.fullmatch(value)
                for value in (self.owner_id, self.project_id, self.agent_id))
                or type(self.task_id) is not str
                or not _TASK_ID.fullmatch(self.task_id)):
            raise ValueError("invalid trusted task identity")


@dataclass(frozen=True, slots=True)
class TemporalJournalReceipt:
    task_id: str
    state: str  # ARMED, UNKNOWN_SEND, CANDIDATE or HOLD
    baseline_sha256: str
    conversation_sha256: str
    response_sha256: str | None


def _fingerprint(frame: TemporalFrame) -> str:
    """Canonical hash of the complete immutable baseline, never raw text."""
    payload = json.dumps(asdict(frame), sort_keys=True,
                         ensure_ascii=True, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


class SQLiteTemporalSendJournal:
    """Private one-shot temporal attempt journal, separate from task SQLite.

    The owner grants the exact scope/lease externally. A persisted ARMED row
    cannot be re-armed either: absence of a recorded click is not proof that
    an old process did not click before crashing.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).absolute()
        self._lock = Lock()
        self._fd: int | None = None
        self._pid = os.getpid()
        self._initialized = False
        try:
            parent = os.lstat(self.path.parent)
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid()
                    or stat.S_IMODE(parent.st_mode) != 0o700):
                raise TemporalJournalHold("private journal directory required")
            self._fd = os.open(self.path, os.O_CREAT | os.O_RDWR |
                               getattr(os, "O_NOFOLLOW", 0) |
                               getattr(os, "O_CLOEXEC", 0), 0o600)
            info = os.fstat(self._fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise TemporalJournalHold("private journal file required")
            import fcntl  # Linux-only, same as WEB-13 and the task engine.
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self._connect() as db:
                app = db.execute("PRAGMA application_id").fetchone()[0]
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if (app, version) == (0, 0):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        raise TemporalJournalHold("unrecognized journal file")
                    db.execute("""CREATE TABLE temporal_send (
                        task TEXT PRIMARY KEY, owner TEXT NOT NULL,
                        project TEXT NOT NULL, agent TEXT NOT NULL,
                        conversation_sha TEXT NOT NULL UNIQUE,
                        baseline_sha TEXT NOT NULL, prompt_sha TEXT NOT NULL,
                        attempt_sha TEXT NOT NULL UNIQUE,
                        state TEXT NOT NULL CHECK(state IN
                          ('ARMED','UNKNOWN_SEND','CANDIDATE','HOLD')),
                        response_sha TEXT, created_at INTEGER NOT NULL,
                        updated_at INTEGER NOT NULL)""")
                    db.execute(f"PRAGMA application_id={_APP_ID}")
                    db.execute("PRAGMA user_version=1")
                elif (app, version) != (_APP_ID, 1):
                    raise TemporalJournalHold("unrecognized journal schema")
                if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                        or db.execute("PRAGMA foreign_key_check").fetchone() is not None):
                    raise TemporalJournalHold("journal integrity failed")
            self._initialized = True
        except Exception:
            self.close()
            raise TemporalJournalHold("private temporal journal unavailable") from None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)

    @contextmanager
    def _connect(self):
        if self._fd is None or self._pid != os.getpid():
            raise TemporalJournalHold("journal closed")
        try:
            pinned = os.fstat(self._fd)
            current = os.stat(self.path, follow_symlinks=False)
            parent = os.lstat(self.path.parent)
            if ((pinned.st_dev, pinned.st_ino) != (current.st_dev, current.st_ino)
                    or not stat.S_ISREG(pinned.st_mode)
                    or pinned.st_uid != os.geteuid()
                    or stat.S_IMODE(pinned.st_mode) != 0o600
                    or current.st_nlink != 1
                    or not stat.S_ISDIR(parent.st_mode)
                    or parent.st_uid != os.geteuid()
                    or stat.S_IMODE(parent.st_mode) != 0o700):
                raise TemporalJournalHold("journal security scope changed")
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA busy_timeout=5000")
                with db:
                    if self._initialized and (
                            db.execute("PRAGMA application_id").fetchone() != (_APP_ID,)
                            or db.execute("PRAGMA user_version").fetchone() != (1,)):
                        raise TemporalJournalHold("journal schema changed")
                    yield db
        except TemporalJournalHold:
            raise
        except Exception:
            raise TemporalJournalHold("private journal operation failed") from None

    @staticmethod
    def _verify_scope(scope: TemporalJournalScope) -> None:
        if type(scope) is not TemporalJournalScope:
            raise TemporalJournalHold("untrusted task scope")

    @staticmethod
    def _receipt(row: tuple) -> TemporalJournalReceipt:
        return TemporalJournalReceipt(row[0], row[1], row[2], row[3], row[4])

    def snapshot(self, scope: TemporalJournalScope) -> TemporalJournalReceipt | None:
        self._verify_scope(scope)
        with self._lock, self._connect() as db:
            row = db.execute("""SELECT task,state,baseline_sha,conversation_sha,
                response_sha FROM temporal_send WHERE task=? AND owner=?
                AND project=? AND agent=?""",
                (scope.task_id, scope.owner_id, scope.project_id,
                 scope.agent_id)).fetchone()
        return self._receipt(row) if row else None

    def arm_once(self, scope: TemporalJournalScope, *, baseline: TemporalFrame,
                 prompt_sha256: str, attempt_sha256: str) -> TemporalJournalReceipt:
        """Record exclusive baseline. Repeating is denied even after crash."""
        self._verify_scope(scope)
        if (type(baseline) is not TemporalFrame
                or baseline.task_sha256 != sha256(scope.task_id.encode()).hexdigest()
                or not _digest(prompt_sha256) or not _digest(attempt_sha256)):
            raise TemporalJournalHold("untrusted baseline identity")
        try:
            TemporalSendCorrelation(baseline, prompt_sha256=prompt_sha256)
        except ValueError:
            raise TemporalJournalHold("unverified pre-send snapshot") from None
        digest = _fingerprint(baseline)
        now = int(time.time())
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("""INSERT INTO temporal_send VALUES
                    (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (scope.task_id, scope.owner_id, scope.project_id,
                     scope.agent_id, baseline.conversation_sha256, digest,
                     prompt_sha256, attempt_sha256, "ARMED", None, now, now))
            except sqlite3.IntegrityError:
                raise TemporalJournalHold("send scope already reserved") from None
        return TemporalJournalReceipt(scope.task_id, "ARMED", digest,
                                      baseline.conversation_sha256, None)

    def begin_send_attempt(self, scope: TemporalJournalScope, *,
                           attempt_sha256: str) -> TemporalJournalReceipt:
        """Commit UNKNOWN_SEND *before* any future click. Never re-enter."""
        self._verify_scope(scope)
        if not _digest(attempt_sha256):
            raise TemporalJournalHold("invalid attempt proof")
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""UPDATE temporal_send SET state='UNKNOWN_SEND',
                updated_at=? WHERE task=? AND owner=? AND project=? AND
                agent=? AND attempt_sha=? AND state='ARMED'""",
                (int(time.time()), scope.task_id, scope.owner_id,
                 scope.project_id, scope.agent_id, attempt_sha256)).rowcount
            if changed != 1:
                raise TemporalJournalHold("send already attempted or unverified")
        result = self.snapshot(scope)
        if result is None or result.state != "UNKNOWN_SEND":
            raise TemporalJournalHold("send status unverified")
        return result

    def record_candidate(self, scope: TemporalJournalScope, *,
                         attempt_sha256: str,
                         decision: TemporalDecision) -> TemporalJournalReceipt:
        """Persist correlation *candidate*, never a provider ACK or GO."""
        self._verify_scope(scope)
        if (not _digest(attempt_sha256) or type(decision) is not TemporalDecision
                or decision.status != "CANDIDATE"
                or decision.reason != "TEMPORAL_PAIR_ONLY"
                or not _digest(decision.response_sha256)
                or type(decision.response_length) is not int
                or not 1 <= decision.response_length <= 20_000):
            raise TemporalJournalHold("unverified temporal candidate")
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""UPDATE temporal_send SET state='CANDIDATE',
                response_sha=?,updated_at=? WHERE task=? AND owner=? AND
                project=? AND agent=? AND attempt_sha=? AND state='UNKNOWN_SEND'
                AND prompt_sha<>?""",
                (decision.response_sha256, int(time.time()), scope.task_id,
                 scope.owner_id, scope.project_id, scope.agent_id,
                 attempt_sha256, decision.response_sha256)).rowcount
            if changed != 1:
                raise TemporalJournalHold("candidate cannot be attributed")
        result = self.snapshot(scope)
        if result is None or result.state != "CANDIDATE":
            raise TemporalJournalHold("candidate status unverified")
        return result

    def hold(self, scope: TemporalJournalScope, *,
             attempt_sha256: str) -> TemporalJournalReceipt:
        """Sticky HOLD; never clears or returns a retry token."""
        self._verify_scope(scope)
        if not _digest(attempt_sha256):
            raise TemporalJournalHold("invalid attempt proof")
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""UPDATE temporal_send SET state='HOLD',
                updated_at=? WHERE task=? AND owner=? AND project=? AND
                agent=? AND attempt_sha=? AND state IN ('ARMED','UNKNOWN_SEND')""",
                (int(time.time()), scope.task_id, scope.owner_id,
                 scope.project_id, scope.agent_id, attempt_sha256)).rowcount
            if changed != 1:
                raise TemporalJournalHold("hold transition unverified")
        result = self.snapshot(scope)
        if result is None or result.state != "HOLD":
            raise TemporalJournalHold("hold status unverified")
        return result
