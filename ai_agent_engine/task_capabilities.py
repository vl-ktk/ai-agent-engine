"""Task-scoped delegation over existing durable mailbox assignments.

A capability authorizes only reading one assigned task and recording its
result. It does not authenticate a chat, authorize browser/owner operations,
or grant access to an agent's inbox. Issuance/revocation/result collection
are trusted core operations, not worker tools. No transport activation here.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import json
import math
import re
import secrets
import sqlite3
import time
from threading import Event

from uuid import uuid4
from .agent_message_bus import AgentMessageBus, MessagePrincipal, MailboxError, _identifier


class CapabilityDenied(RuntimeError):
    """Fixed error categories; no task content or bearer material."""


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_TASK = re.compile(r"msg_[0-9a-f]{32}\Z")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_MAX_TTL = 3600


@dataclass(frozen=True)
class TaskCapability:
    task_id: str
    agent_id: str
    generation: int
    expires_at: float
    token: str = field(repr=False)


class TaskCapabilityStore:
    def __init__(self, bus: AgentMessageBus, *, clock=time.time):
        if type(bus) is not AgentMessageBus:
            raise CapabilityDenied("TRUSTED_MAILBOX_REQUIRED")
        self._db = bus._db
        self._lock = bus._lock
        self._scope = (bus.owner_id, bus.project_id)
        self._clock = clock
        # A process-local wake hint only. Durable result rows are authoritative.
        self.result_ready = Event()
        from .panel_lifecycle_journal import PanelLifecycleJournal
        self.panel_lifecycle_journal = PanelLifecycleJournal()
        with self._transaction():
            self._db.execute("""CREATE TABLE IF NOT EXISTS ae_task_capabilities (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                correlation_id TEXT NOT NULL, generation INTEGER NOT NULL,
                token_hash BLOB NOT NULL, expires_at REAL NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                result_kind TEXT, result_body TEXT, completed_at REAL,
                PRIMARY KEY(owner_id,project_id,task_id))""")
            self._db.execute("""CREATE TABLE IF NOT EXISTS ae_task_assignments (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                task_id TEXT NOT NULL UNIQUE, sender_id TEXT NOT NULL,
                recipient_id TEXT NOT NULL, body TEXT NOT NULL,
                request_id TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                expires_at REAL NOT NULL,
                UNIQUE(owner_id,project_id,sender_id,request_id))""")
            # The previous store grants access to legacy mailbox rows. Do not
            # start the replacement while any such unfinished grant is live.
            # This check shares the schema transaction; refusal preserves data.
            if self._db.execute("""SELECT 1 FROM ae_task_capabilities c
                WHERE c.owner_id=? AND c.project_id=? AND c.completed_at IS NULL
                AND c.revoked=0 AND c.expires_at>? AND NOT EXISTS (
                    SELECT 1 FROM ae_task_assignments a WHERE a.owner_id=c.owner_id
                    AND a.project_id=c.project_id AND a.task_id=c.task_id)
                LIMIT 1""", (*self._scope, self._now())).fetchone():
                raise CapabilityDenied("LEGACY_GRANTS_ACTIVE")

    def assign(self, principal, *, recipient_id, body, request_id, ttl_seconds=900):
        """Trusted core: reserve an independent task; never publish to legacy inbox."""
        if (type(principal) is not MessagePrincipal
                or (principal.owner_id, principal.project_id) != self._scope
                or type(recipient_id) is not str or recipient_id not in principal.allowed_peers):
            raise CapabilityDenied("ASSIGNMENT_DENIED")
        try:
            _identifier(recipient_id)
            _identifier(request_id, key=True)
        except MailboxError:
            raise CapabilityDenied("INVALID_ASSIGNMENT") from None
        if (type(body) is not str or not body.strip() or len(body)>8192 or "\x00" in body
                or type(ttl_seconds) is not int or not 60<=ttl_seconds<=86400):
            raise CapabilityDenied("INVALID_ASSIGNMENT")
        try:
            signature = AgentMessageBus._payload_sha(principal.agent_id,recipient_id,
                "task",body,None,ttl_seconds)
        except UnicodeError:
            raise CapabilityDenied("INVALID_ASSIGNMENT") from None
        with self._transaction():
            now=self._now()
            previous=self._db.execute("""SELECT task_id,payload_sha256 FROM ae_task_assignments
                WHERE owner_id=? AND project_id=? AND sender_id=? AND request_id=?""",
                (*self._scope,principal.agent_id,request_id)).fetchone()
            if previous:
                if previous[1]!=signature:
                    raise CapabilityDenied("IDEMPOTENCY_CONFLICT")
                return {"task_id":previous[0],"status":"ALREADY_RECORDED"}
            pending=self._db.execute("""SELECT COUNT(*) FROM ae_task_assignments a
                LEFT JOIN ae_task_capabilities c ON c.owner_id=a.owner_id AND c.project_id=a.project_id
                    AND c.task_id=a.task_id WHERE a.owner_id=? AND a.project_id=?
                    AND a.recipient_id=? AND a.expires_at>? AND c.completed_at IS NULL""",
                (*self._scope,recipient_id,now)).fetchone()[0]
            if pending>=256:
                raise CapabilityDenied("RECIPIENT_QUEUE_FULL")
            task_id="msg_"+uuid4().hex
            if self._db.execute("SELECT 1 FROM ae_agent_messages WHERE message_id=?",(task_id,)).fetchone():
                raise CapabilityDenied("TASK_ID_CONFLICT")
            self._db.execute("""INSERT INTO ae_task_assignments VALUES(?,?,?,?,?,?,?,?,?)""",
                (*self._scope,task_id,principal.agent_id,recipient_id,body,request_id,signature,now+ttl_seconds))
            return {"task_id":task_id,"status":"ASSIGNED"}


    @contextmanager
    def _transaction(self):
        with self._lock:
            db = self._db
            if db.in_transaction:
                raise CapabilityDenied("WRITER_TRANSACTION_ACTIVE")
            path = next((r[2] for r in db.execute("PRAGMA database_list") if r[1] == "main"), "")
            if (not path or db.execute("PRAGMA synchronous").fetchone()[0] < 2
                    or db.execute("PRAGMA journal_mode").fetchone()[0] not in
                    ("delete", "truncate", "persist", "wal")):
                raise CapabilityDenied("DURABLE_WRITER_REQUIRED")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def _now(self):
        now = self._clock()
        if type(now) not in (int, float) or not math.isfinite(now):
            raise CapabilityDenied("CLOCK_UNAVAILABLE")
        return now

    @staticmethod
    def _task_id(task_id):
        if type(task_id) is not str or not _TASK.fullmatch(task_id):
            raise CapabilityDenied("CAPABILITY_DENIED")

    def _assignment(self, task_id):
        return self._db.execute("""SELECT recipient_id,sender_id,'task',body,task_id,expires_at
            FROM ae_task_assignments WHERE owner_id=? AND project_id=? AND task_id=?""",
            (*self._scope, task_id)).fetchone()

    def _row(self, task_id):
        return self._db.execute("""SELECT agent_id,correlation_id,generation,token_hash,
            expires_at,revoked,result_kind,result_body,completed_at
            FROM ae_task_capabilities WHERE owner_id=? AND project_id=? AND task_id=?""",
            (*self._scope, task_id)).fetchone()

    def issue(self, task_id, *, agent_id, expected_generation, ttl_seconds=900):
        """Trusted core only. CAS renewal invalidates the previous bearer."""
        self._task_id(task_id)
        if (type(agent_id) is not str or not _ID.fullmatch(agent_id)
                or type(expected_generation) is not int or expected_generation < 0
                or type(ttl_seconds) is not int or not 1 <= ttl_seconds <= _MAX_TTL):
            raise CapabilityDenied("INVALID_ASSIGNMENT")
        with self._transaction():
            return self._issue_locked(task_id, agent_id=agent_id,
                expected_generation=expected_generation, ttl_seconds=ttl_seconds)

    def _issue_locked(self, task_id, *, agent_id, expected_generation, ttl_seconds):
        """Internal writer-only helper; callers validate arguments and own the transaction."""
        if not self._db.in_transaction:
            raise CapabilityDenied("WRITER_TRANSACTION_REQUIRED")
        now = self._now()
        assignment = self._assignment(task_id)
        if (assignment is None or assignment[0] != agent_id
                or assignment[2] != "task" or assignment[5] <= now):
            raise CapabilityDenied("ASSIGNMENT_DENIED")
        row = self._row(task_id)
        if (0 if row is None else row[2]) != expected_generation:
            raise CapabilityDenied("GENERATION_CONFLICT")
        if row is not None and row[6] is not None:
            raise CapabilityDenied("TASK_ALREADY_COMPLETED")
        if row is not None and row[:2] != (agent_id, assignment[4]):
            raise CapabilityDenied("ASSIGNMENT_CHANGED")
        token = secrets.token_urlsafe(32)
        generation = expected_generation + 1
        expires = min(now + ttl_seconds, assignment[5])
        self._db.execute("""INSERT INTO ae_task_capabilities
            (owner_id,project_id,task_id,agent_id,correlation_id,generation,token_hash,expires_at)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(owner_id,project_id,task_id) DO UPDATE SET
            generation=excluded.generation,token_hash=excluded.token_hash,
            expires_at=excluded.expires_at,revoked=0""",
            (*self._scope,task_id,agent_id,assignment[4],generation,
             sha256(token.encode("ascii")).digest(),expires))
        return TaskCapability(task_id,agent_id,generation,expires,token)

    def revoke(self, task_id, *, expected_generation):
        """Trusted core only. Stale revocation cannot revoke a newer grant."""
        self._task_id(task_id)
        if type(expected_generation) is not int or expected_generation < 1:
            raise CapabilityDenied("GENERATION_CONFLICT")
        with self._transaction():
            row = self._row(task_id)
            if row is None or row[2] != expected_generation:
                raise CapabilityDenied("GENERATION_CONFLICT")
            self._db.execute("""UPDATE ae_task_capabilities SET revoked=1
                WHERE owner_id=? AND project_id=? AND task_id=?""",(*self._scope,task_id))

    def _authorize(self, task_id, token):
        self._task_id(task_id)
        if type(token) is not str or not _TOKEN.fullmatch(token):
            raise CapabilityDenied("CAPABILITY_DENIED")
        now = self._now()
        row = self._row(task_id)
        digest = sha256(token.encode("ascii")).digest()
        if (row is None or not hmac.compare_digest(digest,row[3])
                or row[5] or now >= row[4]):
            raise CapabilityDenied("CAPABILITY_DENIED")
        assignment = self._assignment(task_id)
        if (assignment is None or assignment[0] != row[0]
                or assignment[2] != "task" or assignment[4] != row[1]
                or assignment[5] <= now):
            raise CapabilityDenied("CAPABILITY_DENIED")
        return row, assignment, now

    def _rotation_checkpoint_task(self, task_id, row, assignment, revision):
        """Resolve one task in the exact current successor checkpoint."""
        tables = {item[0] for item in self._db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"ae_chatgpt_routes","ae_send_only_rotations","ae_send_only_checkpoints"} <= tables:
            return None
        binding = self._db.execute("""SELECT j.checkpoint_id,c.bootstrap,
                    r.revision,r.predecessor_id
                FROM ae_chatgpt_routes r JOIN ae_send_only_rotations j
                  ON j.owner_id=r.owner_id AND j.project_id=r.project_id
                  AND j.agent_id=r.agent_id AND j.revision=r.revision-1
                  AND j.operation_id=r.rotation_key AND j.conversation_id=r.conversation_id
                  AND j.direct_url=r.direct_url
                JOIN ae_send_only_checkpoints c
                  ON c.owner_id=j.owner_id AND c.project_id=j.project_id
                  AND c.agent_id=j.agent_id AND c.route_revision=j.revision
                  AND c.checkpoint_id=j.checkpoint_id
                WHERE r.owner_id=? AND r.project_id=? AND r.agent_id=?
                  AND r.revision=? AND j.state='COMPLETE'
                  AND NOT EXISTS (SELECT 1 FROM ae_chatgpt_routes newer
                    WHERE newer.owner_id=r.owner_id AND newer.project_id=r.project_id
                    AND newer.agent_id=r.agent_id AND newer.revision>r.revision)""",
                (*self._scope,row[0],revision)).fetchone()
        if binding is None:
            return None
        checkpoint_id, bootstrap, revision, predecessor = binding
        try:
            if "cp_"+sha256(bootstrap.encode("utf-8")).hexdigest() != checkpoint_id:
                raise ValueError("checkpoint digest")
            data = json.loads(bootstrap)
            if (data["owner_id"],data["project_id"],data["agent_id"],
                    data["route_revision"],data["predecessor_id"]) != (
                    *self._scope,row[0],revision-1,predecessor):
                raise ValueError("checkpoint scope")
            tasks = [task for task in data["tasks"] if task["task_id"] == task_id]
            if not tasks:
                return None
            if len(tasks) != 1:
                raise ValueError("checkpoint task")
            task = tasks[0]
            if (task["recipient_id"],task["sender_id"],task["correlation_id"],
                    task["kind"]) != (row[0],assignment[1],row[1],"task"):
                raise ValueError("checkpoint assignment")
            context = task["approved_context"]
            if type(context) is not str or not context.strip() or len(context)>4096:
                raise ValueError("checkpoint context")
        except (ValueError,TypeError,KeyError,AttributeError):
            raise CapabilityDenied("CHECKPOINT_INTEGRITY_MISMATCH") from None
        return checkpoint_id, revision, task

    def _continuation(self, task_id, row, assignment):
        """Expose only task context for the exact dispatch generation."""
        if not self._db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                "AND name='ae_capability_dispatch'").fetchone():
            return None
        dispatch = self._db.execute("""SELECT route_revision FROM ae_capability_dispatch
            WHERE owner_id=? AND project_id=? AND task_id=? AND recipient_id=?
              AND generation=?""",(*self._scope,task_id,row[0],row[2])).fetchone()
        if dispatch is None:
            return None
        binding = self._rotation_checkpoint_task(task_id,row,assignment,dispatch[0])
        if binding is None:
            return None
        checkpoint_id, revision, task = binding
        return {"checkpoint_id":checkpoint_id,"route_revision":revision,
                "approved_context":task["approved_context"]}

    def _revoked_checkpoint_generation(self, task_id, row, assignment, revision):
        """Within the dispatch transaction, revalidate reviewed manual recovery."""
        from .chatgpt_web_send_checkpoint import _hash, _encode
        if not self._db.in_transaction or not row[5] or row[6] is not None:
            return None
        binding = self._rotation_checkpoint_task(task_id,row,assignment,revision)
        if binding is None:
            return None
        _, _, task = binding
        if (task.get("state") != "CAPABILITY_REVOKED"
                or task.get("dispatch_status") is not None
                or row[:2] != (assignment[0],assignment[4])):
            return None
        digest = self._db.execute("""SELECT payload_sha256 FROM ae_task_assignments
            WHERE owner_id=? AND project_id=? AND task_id=?""",
            (*self._scope,task_id)).fetchone()
        if (digest is None or task.get("evidence_sha256") != _hash(_encode([
                assignment[3],digest[0],assignment[5],row[2],row[4],row[5],None]))):
            return None
        return row[2]

    def read_task(self, task_id, token):
        with self._transaction():
            row, assignment, _ = self._authorize(task_id, token)
            if row[6] is not None:
                raise CapabilityDenied("TASK_ALREADY_COMPLETED")
            result = {"task_id":task_id,"agent_id":row[0],"project_id":self._scope[1],
                      "correlation_id":row[1],"body":assignment[3],"expires_at":row[4]}
            continuation = self._continuation(task_id,row,assignment)
            if continuation is not None:
                result["continuation"] = continuation
            return result

    def submit_result(self, task_id, token, *, kind, body):
        if (type(kind) is not str or kind not in ("result","error")
                or type(body) is not str or not body.strip() or len(body)>8192 or "\x00" in body):
            raise CapabilityDenied("INVALID_RESULT")
        try:
            body.encode("utf-8","strict")
        except UnicodeError:
            raise CapabilityDenied("INVALID_RESULT") from None
        with self._transaction():
            row, _, now = self._authorize(task_id, token)
            if row[6] is not None:
                if row[6:8] != (kind,body):
                    raise CapabilityDenied("RESULT_CONFLICT")
                return {"task_id":task_id,"status":"ALREADY_RECORDED"}
            self._db.execute("""UPDATE ae_task_capabilities
                SET result_kind=?,result_body=?,completed_at=?
                WHERE owner_id=? AND project_id=? AND task_id=?""",
                (kind,body,now,*self._scope,task_id))
        # Publish only after the durable transaction committed. A lost hint
        # (including a crash here) is recovered by the host's receipt drain.
        self.result_ready.set()
        return {"task_id":task_id,"status":"RECORDED"}

    def collect_result(self, task_id):
        """Trusted core only. A stored result is not a delivery or chat receipt."""
        self._task_id(task_id)
        with self._transaction():
            row = self._row(task_id)
            if row is None or row[6] is None:
                return None
            return {"task_id":task_id,"agent_id":row[0],"correlation_id":row[1],
                    "kind":row[6],"body":row[7],"completed_at":row[8]}
