"""Host-only isolated task handoff. No browser driver or public MCP method.

The caller must already possess an authorized private delivery port with a
verified route lease. An ordinary chat's wake/private delivery support is NOT
established by this contract. Never log a grant or put it in a legacy message.
"""
from dataclasses import dataclass, field
import sqlite3
from .task_capabilities import TaskCapability
from .chatgpt_web_send_routing import TaskRouteResolver, ResolvedTaskRoute
from .chatgpt_web_send_only import SendPin, SendReceipt, SendStatus


class TaskHandoffHold(RuntimeError):
    """Sanitized diagnostic."""


@dataclass(frozen=True, slots=True)
class PrivateTaskHandoff:
    pin: SendPin
    route: ResolvedTaskRoute = field(repr=False)
    grant: TaskCapability = field(repr=False)


@dataclass(frozen=True, slots=True)
class HandoffState:
    task_id: str
    recipient_id: str
    generation: int
    attempt_sha256: str
    status: str


class TaskHandoffHost:
    """One durable handoff attempt per task, with the existing single writer.

    A port receives only the scoped grant and pinned destination, not the
    task body. It must independently hold the authorized route lease and
    verify the destination immediately before delivery. No port is installed
    here. A receipt never proves a model ran or identifies a conversation.
    """
    def __init__(self, resolver):
        if type(resolver) is not TaskRouteResolver:
            raise TaskHandoffHold("TRUSTED_RESOLVER_REQUIRED")
        self._resolver = resolver
        self._store = resolver._store
        self._db, self._lock = resolver._db, resolver._lock
        self._scope = self._store._scope
        with self._store._transaction():
            self._db.execute("""CREATE TABLE IF NOT EXISTS ae_task_handoffs (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                task_id TEXT NOT NULL, recipient_id TEXT NOT NULL,
                generation INTEGER NOT NULL, route_revision INTEGER NOT NULL,
                attempt_sha256 TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
                ('UNKNOWN_SEND','SUBMITTED','NOT_SENT')),
                PRIMARY KEY(owner_id,project_id,task_id),
                UNIQUE(owner_id,project_id,attempt_sha256))""")

    def entry(self, task_id):
        self._store._task_id(task_id)
        with self._lock:
            row=self._db.execute("""SELECT task_id,recipient_id,generation,attempt_sha256,status
                FROM ae_task_handoffs WHERE owner_id=? AND project_id=? AND task_id=?""",
                (*self._scope,task_id)).fetchone()
            return None if row is None else HandoffState(*row)

    def handoff_once(self, route, grant, *, attempt_sha256, port):
        if (type(route) is not ResolvedTaskRoute or type(grant) is not TaskCapability
                or not callable(port)):
            raise TaskHandoffHold("TRUSTED_HANDOFF_REQUIRED")
        pin=SendPin(*self._scope,route.recipient_id,route.conversation_id,
                    route.route_revision,route.task_id,route.task_id,attempt_sha256)
        request=PrivateTaskHandoff(pin,route,grant)
        # Revalidate the grant and exact destination in the same transaction
        # as the durable fence, before any external side effect.
        with self._store._transaction():
            self._resolver.revalidate_live_grant(route)
            row, _, _ = self._store._authorize(route.task_id,grant.token)
            if (grant.task_id != route.task_id or grant.agent_id != route.recipient_id
                    or grant.generation != row[2] or grant.expires_at != row[4]
                    or row[6] is not None):
                raise TaskHandoffHold("GRANT_BINDING_MISMATCH")
            try:
                self._db.execute("""INSERT INTO ae_task_handoffs VALUES
                    (?,?,?,?,?,?,?,'UNKNOWN_SEND')""",
                    (*self._scope,route.task_id,route.recipient_id,grant.generation,
                     route.route_revision,attempt_sha256))
            except sqlite3.IntegrityError:
                raise TaskHandoffHold("ATTEMPT_ALREADY_FENCED") from None
        # Never hold the database writer across external I/O. The caller's
        # authorized port must reverify and hold its own route lease.
        try:
            self._resolver.revalidate_live_grant(route)
            receipt=port(request)
            if type(receipt) is not SendReceipt or receipt.pin != pin:
                raise TaskHandoffHold("UNVERIFIED_RECEIPT")
            status=receipt.status.value
        except Exception:
            status=SendStatus.UNKNOWN_SEND.value
        with self._store._transaction():
            changed=self._db.execute("""UPDATE ae_task_handoffs SET status=?
                WHERE owner_id=? AND project_id=? AND task_id=? AND generation=?
                AND route_revision=? AND attempt_sha256=? AND status='UNKNOWN_SEND'""",
                (status,*self._scope,route.task_id,grant.generation,
                 route.route_revision,attempt_sha256)).rowcount
            if changed!=1:
                raise TaskHandoffHold("OUTCOME_CHANGED")
        return self.entry(route.task_id)
