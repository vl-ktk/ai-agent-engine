"""Owner-scoped durable agent mailbox using the existing TaskInbox SQLite writer.

This is a delivery/data-plane primitive, NOT a ChatGPT-model launcher.
A trusted host binds MessagePrincipal to a verified agent session. Never build
a principal from arbitrary MCP tool arguments. Messages are untrusted input.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
import sqlite3
import threading
import time
from typing import Callable
from uuid import uuid4


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}\Z")
_MSG_ID = re.compile(r"msg_[0-9a-f]{32}\Z")
_KINDS = frozenset({"task", "question", "result", "defect",
                    "help", "approval", "notice", "error"})
_MAX_BODY = 8192
_MAX_PENDING = 256
_MAX_PAGE = 50


class MailboxError(RuntimeError):
    """Sanitized denial; must not leak private messages or DB paths."""


def _identifier(value: object, *, key: bool = False) -> str:
    pattern = _KEY if key else _ID
    if type(value) is not str or not pattern.fullmatch(value):
        raise MailboxError("INVALID_IDENTITY")
    return value


@dataclass(frozen=True, slots=True)
class MessagePrincipal:
    """Created ONLY by trusted owner/project/session authentication."""
    owner_id: str
    project_id: str
    agent_id: str
    allowed_peers: frozenset[str]

    def __post_init__(self) -> None:
        for value in (self.owner_id, self.project_id, self.agent_id):
            _identifier(value)
        if (type(self.allowed_peers) is not frozenset
                or any(type(v) is not str or not _ID.fullmatch(v)
                       for v in self.allowed_peers)
                or self.agent_id in self.allowed_peers):
            raise MailboxError("INVALID_PEER_SCOPE")


class AgentMessageBus:
    """One TaskInbox connection, one writer, persistent bounded at-least-once inbox.

    The provided SQLite connection must already be the exclusive owner writer.
    No other sqlite3.connect, worker process or independent DB owner is created.
    The caller must supply the SAME TaskInbox._lock and _store._db() connection.
    """

    def __init__(self, connection: sqlite3.Connection, lock: threading.RLock,
                 *, owner_id: str, project_id: str,
                 clock: Callable[[], float] = time.time) -> None:
        _identifier(owner_id)
        _identifier(project_id)
        if not isinstance(connection, sqlite3.Connection):
            raise MailboxError("DURABLE_WRITER_REQUIRED")
        self._db = connection
        self._lock = lock
        self.owner_id = owner_id
        self.project_id = project_id
        self._clock = clock
        with self._lock:
            with self._db:
                self._db.execute("""CREATE TABLE IF NOT EXISTS ae_agent_messages (
                    serial INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id TEXT NOT NULL UNIQUE,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    sender_id TEXT NOT NULL,
                    recipient_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    body TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    in_reply_to TEXT,
                    request_id TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    acked_at REAL,
                    UNIQUE(owner_id, project_id, sender_id, request_id)
                )""")
                self._db.execute("""CREATE INDEX IF NOT EXISTS
                    ae_agent_messages_pending
                    ON ae_agent_messages(owner_id, project_id, recipient_id,
                                         acked_at, serial)""")

    def _check_principal(self, principal: MessagePrincipal) -> None:
        if (type(principal) is not MessagePrincipal
                or principal.owner_id != self.owner_id
                or principal.project_id != self.project_id):
            raise MailboxError("SCOPE_DENIED")

    @staticmethod
    def _payload_sha(sender: str, recipient: str, kind: str,
                     body: str, reply_to: str | None,
                     ttl_seconds: int) -> str:
        payload = [sender, recipient, kind, body, reply_to, ttl_seconds]
        raw = json.dumps(payload, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
        return sha256(raw).hexdigest()

    def post(self, principal: MessagePrincipal, *, recipient_id: str,
             kind: str, body: str, request_id: str,
             in_reply_to: str | None = None,
             ttl_seconds: int = 3600,
             correlation_id: str | None = None) -> dict[str, object]:
        self._check_principal(principal)
        recipient_id = _identifier(recipient_id)
        request_id = _identifier(request_id, key=True)
        if recipient_id not in principal.allowed_peers:
            raise MailboxError("RECIPIENT_DENIED")
        if type(kind) is not str or kind not in _KINDS:
            raise MailboxError("INVALID_MESSAGE_KIND")
        if (type(body) is not str or not body.strip()
                or len(body) > _MAX_BODY or "\x00" in body):
            raise MailboxError("INVALID_MESSAGE_BODY")
        try:
            body.encode("utf-8", "strict")
        except UnicodeError as exc:
            raise MailboxError("INVALID_MESSAGE_BODY") from exc
        if (type(ttl_seconds) is not int
                or not 60 <= ttl_seconds <= 86400):
            raise MailboxError("INVALID_TTL")
        if in_reply_to is not None and (
                type(in_reply_to) is not str
                or not _MSG_ID.fullmatch(in_reply_to)):
            raise MailboxError("INVALID_REPLY_REFERENCE")
        if correlation_id is not None and (type(correlation_id) is not str
                or not _MSG_ID.fullmatch(correlation_id)
                or in_reply_to is None or kind not in ("result", "error")):
            raise MailboxError("INVALID_RESULT_CORRELATION")
        if kind == "error" and correlation_id is None:
            raise MailboxError("CORRELATED_RESULT_REQUIRED")
        signature = self._payload_sha(
            principal.agent_id, recipient_id, kind, body,
            in_reply_to, ttl_seconds)
        if correlation_id is not None:
            # Distinguish a trusted callback from a pre-existing legacy reply.
            signature = sha256((signature + ":" + correlation_id).encode("ascii")).hexdigest()
        now = self._clock()
        with self._lock:
            db = self._db
            if db.in_transaction:
                raise MailboxError("WRITER_TRANSACTION_ACTIVE")
            with db:
                if in_reply_to is not None and kind in ("result", "error"):
                    replay = self._validate_terminal_result(
                        principal, recipient_id, in_reply_to, correlation_id,
                        request_id, signature, now)
                    if replay is not None:
                        return replay
                previous = db.execute(
                    """SELECT message_id,payload_sha256 FROM ae_agent_messages
                       WHERE owner_id=? AND project_id=?
                         AND sender_id=? AND request_id=?""",
                    (self.owner_id, self.project_id,
                     principal.agent_id, request_id)).fetchone()
                if previous:
                    if previous[1] != signature:
                        raise MailboxError("IDEMPOTENCY_CONFLICT")
                    return {"message_id": previous[0],
                            "status": "ALREADY_RECORDED",
                            "automatic_retry": False}
                parent = None
                correlation = None
                if in_reply_to is not None:
                    parent = db.execute(
                        """SELECT sender_id,recipient_id,correlation_id
                           FROM ae_agent_messages WHERE message_id=?
                             AND owner_id=? AND project_id=?""",
                        (in_reply_to,self.owner_id,self.project_id)).fetchone()
                    if (parent is None or parent[0] != recipient_id
                            or parent[1] != principal.agent_id):
                        raise MailboxError("REPLY_SCOPE_DENIED")
                    correlation = parent[2]
                pending = db.execute(
                    """SELECT COUNT(*) FROM ae_agent_messages WHERE
                       owner_id=? AND project_id=? AND recipient_id=?
                       AND acked_at IS NULL AND expires_at>?""",
                    (self.owner_id, self.project_id,
                     recipient_id, now)).fetchone()[0]
                if pending >= _MAX_PENDING:
                    raise MailboxError("RECIPIENT_QUEUE_FULL")
                msg_id = "msg_" + uuid4().hex
                db.execute(
                    """INSERT INTO ae_agent_messages
                       (message_id,owner_id,project_id,sender_id,recipient_id,
                        kind,body,correlation_id,in_reply_to,request_id,
                        payload_sha256,created_at,expires_at,acked_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                    (msg_id,self.owner_id,self.project_id,principal.agent_id,
                     recipient_id,kind,body,correlation or msg_id,in_reply_to,
                     request_id,signature,now,now+ttl_seconds))
                return {"message_id": msg_id,
                        "status": "QUEUED",
                        "automatic_retry": False}

    def _validate_terminal_result(self, principal, recipient_id, parent_id,
                                  correlation_id, request_id, signature, now):
        """Under the existing writer lock; never sends or acknowledges a reply."""
        db = self._db
        scope = (self.owner_id, self.project_id)
        journal = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                      "AND name='ae_send_only_journal'").fetchone():
            journal = db.execute(
                """SELECT recipient_id,status FROM ae_send_only_journal
                   WHERE owner_id=? AND project_id=? AND message_id=?""",
                (*scope, parent_id)).fetchone()
        if journal is None:
            if correlation_id is not None:
                raise MailboxError("SEND_INTENT_NOT_FOUND")
            return None  # Preserve legacy result behavior.
        if correlation_id is None:
            raise MailboxError("CORRELATED_RESULT_REQUIRED")
        parent = db.execute(
            """SELECT sender_id,recipient_id,correlation_id,kind,acked_at,expires_at
               FROM ae_agent_messages WHERE owner_id=? AND project_id=? AND message_id=?""",
            (*scope, parent_id)).fetchone()
        if (parent is None or parent[:3] != (recipient_id, principal.agent_id, correlation_id)
                or journal[0] != principal.agent_id or parent[3] not in ("task", "question")):
            raise MailboxError("RESULT_SCOPE_MISMATCH")
        if journal[1] not in ("SUBMITTED", "UNKNOWN_SEND") or parent[4] is None:
            raise MailboxError("RESULT_REQUIRES_ACK")
        path = next((r[2] for r in db.execute('PRAGMA database_list') if r[1] == 'main'), '')
        if (not path or db.execute('PRAGMA synchronous').fetchone()[0] < 2
                or db.execute('PRAGMA journal_mode').fetchone()[0] not in ('delete','truncate','persist','wal')):
            raise MailboxError("DURABLE_WRITER_REQUIRED")
        replies = db.execute(
            """SELECT message_id,request_id,payload_sha256 FROM ae_agent_messages
               WHERE owner_id=? AND project_id=? AND in_reply_to=?
               AND kind IN ('result','error')""", (*scope, parent_id)).fetchall()
        if replies:
            if len(replies) == 1 and replies[0][1:] == (request_id, signature):
                return {"message_id": replies[0][0], "status": "ALREADY_RECORDED",
                        "automatic_retry": False}
            raise MailboxError("TERMINAL_RESULT_ALREADY_EXISTS")
        if now >= parent[5]:
            raise MailboxError("MESSAGE_EXPIRED")
        return None

    def inbox(self, principal: MessagePrincipal,
              *, limit: int = 20, message_id: str | None = None) -> list[dict[str, object]]:
        self._check_principal(principal)
        if type(limit) is not int or not 1 <= limit <= _MAX_PAGE:
            raise MailboxError("INVALID_LIMIT")
        if message_id is not None and (type(message_id) is not str
                or not _MSG_ID.fullmatch(message_id)):
            raise MailboxError("INVALID_MESSAGE_ID")
        now = self._clock()
        with self._lock:
            records = self._db.execute(
                """SELECT message_id,sender_id,kind,body,correlation_id,
                          in_reply_to,created_at,expires_at
                   FROM ae_agent_messages
                   WHERE owner_id=? AND project_id=? AND recipient_id=?
                     AND acked_at IS NULL AND expires_at>?
                     AND (? IS NULL OR message_id=?)
                   ORDER BY serial LIMIT ?""",
                (self.owner_id,self.project_id,principal.agent_id,
                 now,message_id,message_id,limit)).fetchall()
        return [
            {"message_id":r[0],"from_agent":r[1],"to_agent":principal.agent_id,
             "kind":r[2],"body":r[3],"correlation_id":r[4],
             "in_reply_to":r[5],"created_at":r[6],"expires_at":r[7],
             "delivery": "AT_LEAST_ONCE_UNACKED"}
            for r in records
        ]

    def ack(self, principal: MessagePrincipal, *, message_id: str,
            correlation_id: str | None = None) -> dict[str, str]:
        """Acknowledge receipt, not processing or provider delivery.

        Send-only journal entries require a correlated, trusted recipient ACK.
        Legacy messages retain the original interface. The MCP host must bind
        the recipient identity independently of tool arguments.
        """
        self._check_principal(principal)
        if type(message_id) is not str or not _MSG_ID.fullmatch(message_id):
            raise MailboxError("INVALID_MESSAGE_ID")
        if correlation_id is not None and (type(correlation_id) is not str
                or not _MSG_ID.fullmatch(correlation_id)):
            raise MailboxError("INVALID_CORRELATION_ID")
        with self._lock:
            if self._db.in_transaction:
                raise MailboxError("WRITER_TRANSACTION_ACTIVE")
            with self._db:
                row = self._db.execute(
                    """SELECT acked_at,expires_at,correlation_id,sender_id,kind,in_reply_to
                       FROM ae_agent_messages
                       WHERE message_id=? AND owner_id=? AND project_id=?
                         AND recipient_id=?""",
                    (message_id,self.owner_id,self.project_id,
                     principal.agent_id)).fetchone()
                if row is None:
                    raise MailboxError("MESSAGE_NOT_FOUND")
                journal = None
                if self._db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                    "AND name='ae_send_only_journal'").fetchone():
                    journal = self._db.execute(
                        """SELECT recipient_id,status FROM ae_send_only_journal
                           WHERE owner_id=? AND project_id=? AND message_id=?""",
                        (self.owner_id,self.project_id,message_id)).fetchone()
                # A terminal callback must not be removed from the queue via
                # the legacy ACK path before the reverse send is fenced.
                if (journal is None and row[4] in ("result", "error") and row[5]
                        and self._db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                             "AND name='ae_send_only_journal'").fetchone()
                        and self._db.execute(
                            """SELECT 1 FROM ae_send_only_journal
                               WHERE owner_id=? AND project_id=? AND message_id=?""",
                            (self.owner_id,self.project_id,row[5])).fetchone()):
                    raise MailboxError("SEND_INTENT_NOT_FOUND")
                if journal is not None:
                    if correlation_id is None:
                        raise MailboxError("CORRELATED_ACK_REQUIRED")
                    if (correlation_id != row[2] or row[3] not in principal.allowed_peers
                            or journal[0] != principal.agent_id):
                        raise MailboxError("ACK_SCOPE_MISMATCH")
                    if journal[1] not in ("UNKNOWN_SEND", "SUBMITTED"):
                        raise MailboxError("SEND_NOT_ACKNOWLEDGEABLE")
                elif correlation_id is not None:
                    raise MailboxError("SEND_INTENT_NOT_FOUND")
                if row[0] is not None:
                    result = {"message_id":message_id,"status":"ALREADY_ACKED"}
                else:
                    now = self._clock()
                    if now >= row[1]:
                        raise MailboxError("MESSAGE_EXPIRED")
                    self._db.execute(
                        """UPDATE ae_agent_messages SET acked_at=?
                           WHERE message_id=? AND owner_id=? AND project_id=?
                           AND recipient_id=? AND acked_at IS NULL""",
                        (now,message_id,self.owner_id,self.project_id,principal.agent_id))
                    result = {"message_id":message_id,"status":"ACKED"}
                if journal is not None:
                    result["correlation_id"] = correlation_id
                return result

    def receipt(self, principal: MessagePrincipal,
                *, message_id: str) -> dict[str, object]:
        """Sender-visible hash/ACK receipt only; never leak a recipient inbox."""
        self._check_principal(principal)
        if type(message_id) is not str or not _MSG_ID.fullmatch(message_id):
            raise MailboxError("INVALID_MESSAGE_ID")
        with self._lock:
            row=self._db.execute(
                """SELECT acked_at,expires_at,recipient_id
                   FROM ae_agent_messages
                   WHERE message_id=? AND owner_id=? AND project_id=?
                     AND sender_id=?""",
                (message_id,self.owner_id,self.project_id,
                 principal.agent_id)).fetchone()
        if row is None:
            raise MailboxError("MESSAGE_NOT_FOUND")
        status = ("ACKED" if row[0] is not None else
                  "EXPIRED" if row[1] <= self._clock() else "PENDING")
        return {"message_id":message_id,"recipient_id":row[2],
                "status":status,"provider_ack":False}
