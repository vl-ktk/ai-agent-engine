"""Durable capability-task dispatch bridge, independent of any live transport.

Only a trusted host may supply a scoped activation port and approve an exact
task/route. No polling of ordinary chats, provider calls, automatic activation,
legacy mailbox sends, or new worker authority. Tokens never enter the journal.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json

from .task_capabilities import TaskCapabilityStore, TaskCapability, CapabilityDenied
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRoute
from .chatgpt_web_send_only import SendStatus


class DispatchHold(RuntimeError):
    """Sanitized failure; never include task content, URLs or bearer tokens."""


@dataclass(frozen=True)
class DispatchApproval:
    task_id: str
    recipient_id: str
    route_revision: int


@dataclass(frozen=True)
class ActivationRequest:
    approval: DispatchApproval
    route: ChatRoute = field(repr=False)
    grant: TaskCapability = field(repr=False)
    attempt_id: str


@dataclass(frozen=True)
class ActivationReceipt:
    attempt_id: str
    status: SendStatus


@dataclass(frozen=True)
class DispatchState:
    task_id: str
    status: str
    generation: int
    route_revision: int


class CapabilityDispatcher:
    def __init__(self, store, routes, port):
        if (type(store) is not TaskCapabilityStore
                or type(routes) is not ChatGPTProjectRouteRegistry
                or store._db is not routes._db or store._lock is not routes._lock
                or store._scope != (routes.owner_id, routes.project_id)
                or not callable(getattr(port, "activate", None))):
            raise DispatchHold("TRUSTED_DISPATCH_HOST_REQUIRED")
        self._store, self._routes, self._port = store, routes, port
        self._db, self._scope = store._db, store._scope
        with store._transaction():
            self._db.execute("""CREATE TABLE IF NOT EXISTS ae_capability_dispatch (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                task_id TEXT NOT NULL, recipient_id TEXT NOT NULL,
                route_revision INTEGER NOT NULL, generation INTEGER NOT NULL,
                attempt_id TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
                ('UNKNOWN_SEND','SUBMITTED','NOT_SENT')),
                PRIMARY KEY(owner_id,project_id,task_id))""")

    def _entry(self, task_id):
        return self._db.execute("""SELECT recipient_id,route_revision,generation,
            attempt_id,status FROM ae_capability_dispatch
            WHERE owner_id=? AND project_id=? AND task_id=?""",
            (*self._scope,task_id)).fetchone()

    def _validate(self, approval):
        if (type(approval) is not DispatchApproval
                or type(approval.recipient_id) is not str
                or approval.recipient_id not in self._routes._allowed
                or type(approval.route_revision) is not int
                or approval.route_revision < 1):
            raise DispatchHold("INVALID_DISPATCH_APPROVAL")
        self._store._task_id(approval.task_id)

    @staticmethod
    def _state(task_id, row):
        return DispatchState(task_id,row[4],row[2],row[1])

    def state(self, task_id):
        self._store._task_id(task_id)
        with self._store._transaction():
            row = self._entry(task_id)
            if row is None:
                return None
            grant = self._store._row(task_id)
            if grant is not None and grant[6] is not None:
                return DispatchState(task_id,"RESULT_RECORDED",row[2],row[1])
            return self._state(task_id,row)

    def dispatch(self, approval):
        """One authorized attempt. Commit fence and one fresh grant atomically.

        The port must independently establish its authorization and verify the
        actual recipient/route before any activation. It receives only the
        scoped grant, not an owner credential. UNKNOWN_SEND is never retried
        automatically, including after a process restart.
        """
        return self._dispatch(approval, expected_generation=0)

    def dispatch_checkpointed(self, approval):
        """Owner-selected route only: recover a reviewed, unchanged revoked grant."""
        return self._dispatch(approval, expected_generation=None)

    def _dispatch(self, approval, *, expected_generation):
        """Trusted internal recovery may renew an explicitly revoked manual grant.

        Existing dispatch attempts are never overwritten or retried. The caller
        must verify the approved checkpoint and successor before recovery.
        """
        self._validate(approval)
        if (expected_generation is not None and
                (type(expected_generation) is not int or expected_generation < 0)):
            raise DispatchHold("INVALID_DISPATCH_APPROVAL")
        store = self._store
        task_id = approval.task_id
        with store._transaction():
            old = self._entry(task_id)
            if old is not None:
                if (old[:2] != (approval.recipient_id,approval.route_revision)
                        or (expected_generation and old[2] != expected_generation + 1)):
                    raise DispatchHold("DISPATCH_APPROVAL_CHANGED")
                grant = store._row(task_id)
                if grant is not None and grant[6] is not None:
                    return DispatchState(task_id,"RESULT_RECORDED",old[2],old[1])
                return self._state(task_id,old)
            assignment = store._assignment(task_id)
            if (assignment is None or assignment[0] != approval.recipient_id
                    or assignment[5] <= store._now()):
                raise DispatchHold("ASSIGNMENT_DENIED")
            previous = store._row(task_id)
            if expected_generation is None:
                if previous is None:
                    expected_generation = 0
                else:
                    expected_generation = store._revoked_checkpoint_generation(
                        task_id,previous,assignment,approval.route_revision)
                    if expected_generation is None:
                        raise DispatchHold("GRANT_ALREADY_ISSUED")
            if expected_generation == 0:
                if previous is not None:
                    raise DispatchHold("GRANT_ALREADY_ISSUED")
            elif (previous is None or previous[:2] != (approval.recipient_id,task_id)
                    or previous[2] != expected_generation or not previous[5]
                    or previous[6] is not None):
                raise DispatchHold("RECOVERY_GRANT_CHANGED")
            route = self._routes.active(agent_id=approval.recipient_id)
            if route.revision != approval.route_revision:
                raise DispatchHold("ROUTE_REVISION_CHANGED")
            # Prevent overlap with a legacy delivery for this recipient using
            # the already-reviewed legacy journal fence (same shared writer).
            from .chatgpt_web_send_journal import SendJournal
            SendJournal._legacy_fence(self, task_id, approval.recipient_id)
            grant = store._issue_locked(task_id, agent_id=approval.recipient_id,
                                        expected_generation=expected_generation, ttl_seconds=900)
            attempt = sha256(json.dumps([*self._scope,task_id,approval.recipient_id,
                route.revision,grant.generation],separators=(",",":")).encode()).hexdigest()
            self._db.execute("""INSERT INTO ae_capability_dispatch VALUES
                (?,?,?,?,?,?,?,'UNKNOWN_SEND')""",
                (*self._scope,task_id,approval.recipient_id,route.revision,
                 grant.generation,attempt))
        request = ActivationRequest(approval,route,grant,attempt)
        status = SendStatus.UNKNOWN_SEND
        try:
            receipt = self._port.activate(request)
            if (type(receipt) is ActivationReceipt and receipt.attempt_id == attempt
                    and type(receipt.status) is SendStatus):
                status = receipt.status
        except Exception:
            pass
        # Even NOT_SENT is not retried here; explicit owner recovery can
        # inspect the grant and outcome. A result is an independent receipt.
        with store._transaction():
            changed = self._db.execute("""UPDATE ae_capability_dispatch SET status=?
                WHERE owner_id=? AND project_id=? AND task_id=? AND attempt_id=?
                AND status='UNKNOWN_SEND'""",
                (status.value,*self._scope,task_id,attempt)).rowcount
            if changed != 1:
                raise DispatchHold("DISPATCH_OUTCOME_CHANGED")
        return self.state(task_id)
