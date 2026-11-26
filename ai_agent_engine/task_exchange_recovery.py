"""Persist an explicitly host-approved exchange and resume from real receipts.

Internal trusted-host component. No public authorization endpoint, worker
permission, subscription, browser operation or background thread is created
here. The caller must authenticate the owner before admission and supply an
independently authorized dispatch port at resume time.
"""
from dataclasses import asdict
from hashlib import sha256
import hmac
import json

from .task_capabilities import CapabilityDenied, TaskCapabilityStore
from .task_capability_dispatch import CapabilityDispatcher
from .task_exchange_coordinator import ExchangeAuthorization, ExchangeCoordinator


def _encode(authorization):
    if type(authorization) is not ExchangeAuthorization:
        raise CapabilityDenied("EXCHANGE_AUTHORIZATION_DENIED")
    try:
        data = json.dumps(asdict(authorization), sort_keys=True,
                          ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return data, sha256(data.encode("utf-8")).hexdigest()
    except (TypeError, ValueError, UnicodeError):
        raise CapabilityDenied("EXCHANGE_AUTHORIZATION_DENIED") from None


class ExchangeRecovery:
    """Same durable writer as the existing task/dispatch records."""

    def __init__(self, dispatcher, principals):
        if type(dispatcher) not in (CapabilityDispatcher, TaskCapabilityStore) or type(principals) is not dict:
            raise CapabilityDenied("TRUSTED_COORDINATOR_REQUIRED")
        self.dispatcher = dispatcher
        self.store = dispatcher._store if type(dispatcher) is CapabilityDispatcher else dispatcher
        self.principals = dict(principals)
        with self.store._transaction():
            self.store._db.execute("""CREATE TABLE IF NOT EXISTS ae_exchange_authorizations (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                planning_task_id TEXT NOT NULL, authorization_json TEXT NOT NULL,
                authorization_sha256 TEXT NOT NULL,
                PRIMARY KEY(owner_id,project_id,planning_task_id))""")
            self.store._db.execute("""CREATE TABLE IF NOT EXISTS ae_exchange_result_consumed (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                planning_task_id TEXT NOT NULL, result_task_id TEXT NOT NULL,
                PRIMARY KEY(owner_id,project_id,planning_task_id,result_task_id))""")

    def _record(self, task_id):
        return self.store._db.execute("""SELECT authorization_json,authorization_sha256
            FROM ae_exchange_authorizations WHERE owner_id=? AND project_id=?
            AND planning_task_id=?""", (*self.store._scope,task_id)).fetchone()

    def admit(self, authorization):
        """Trusted owner adapter only; one immutable admission, no renewal."""
        coordinator = ExchangeCoordinator(self.dispatcher,self.principals,authorization)
        data,digest = _encode(authorization)
        task_id = authorization.planning_task_id
        with self.store._lock:
            with self.store._transaction():
                prior = self._record(task_id)
            if prior is not None:
                if prior != (data,digest):
                    raise CapabilityDenied("EXCHANGE_AUTHORIZATION_CONFLICT")
                return {"planning_task_id":task_id,"status":"ALREADY_RECORDED"}
            if coordinator.inspect().phase != "DISPATCH_PLANNING":
                raise CapabilityDenied("EXCHANGE_ADMISSION_STATE_DENIED")
            with self.store._transaction():
                # Existing single writer and lock serialize admissions.
                self.store._db.execute("INSERT INTO ae_exchange_authorizations VALUES(?,?,?,?,?)",
                    (*self.store._scope,task_id,data,digest))
            return {"planning_task_id":task_id,"status":"RECORDED"}

    def _coordinator(self, planning_task_id):
        self.store._task_id(planning_task_id)
        with self.store._transaction():
            row = self._record(planning_task_id)
        if row is None:
            raise CapabilityDenied("EXCHANGE_AUTHORIZATION_MISSING")
        try:
            authorization = ExchangeAuthorization(**json.loads(row[0]))
            data,digest = _encode(authorization)
            if (data != row[0] or not hmac.compare_digest(digest,row[1])
                    or authorization.planning_task_id != planning_task_id):
                raise ValueError
        except (ValueError, TypeError, KeyError, CapabilityDenied):
            raise CapabilityDenied("EXCHANGE_AUTHORIZATION_CORRUPT") from None
        return ExchangeCoordinator(self.dispatcher,self.principals,authorization)

    def resume(self, planning_task_id):
        """Recover ready work, including after an event was lost or process restarted."""
        return self._coordinator(planning_task_id).run_ready()

    def on_result(self, planning_task_id, result_task_id):
        """Trusted host callback after a committed result, never from worker text.

        Event data is only a lookup key. Verify the receipt and link from
        durable state before resuming. Duplicate callbacks cannot create a
        second assignment or repeat a dispatch.
        """
        self.store._task_id(result_task_id)
        coordinator = self._coordinator(planning_task_id)
        with self.store._lock:
            state = coordinator.inspect()
            if result_task_id not in (state.planning_task_id,state.execution_task_id,
                                      state.return_task_id):
                raise CapabilityDenied("EXCHANGE_EVENT_UNRELATED")
            result = self.store.collect_result(result_task_id)
            if result is None:
                raise CapabilityDenied("EXCHANGE_EVENT_NOT_COMMITTED")
        return coordinator.run_ready()


    def pending_results(self, planning_task_id):
        """Ordered, durable committed receipts for this admitted exchange only."""
        coordinator = self._coordinator(planning_task_id)
        with self.store._lock:
            state = coordinator.inspect()
            linked = (state.planning_task_id,state.execution_task_id,state.return_task_id)
            with self.store._transaction():
                pending = []
                for task_id in linked:
                    if task_id is None:
                        continue
                    row = self.store._row(task_id)
                    if row is None or row[6] is None or row[8] is None:
                        continue
                    if self.store._db.execute("""SELECT 1 FROM ae_exchange_result_consumed
                        WHERE owner_id=? AND project_id=? AND planning_task_id=?
                        AND result_task_id=?""",
                        (*self.store._scope,planning_task_id,task_id)).fetchone() is None:
                        pending.append(task_id)
                return tuple(pending)

    def consume_next_result(self, planning_task_id):
        """One host-driven event delivery; no acknowledgment before continuation.

        The immutable receipt itself is the outbox. A process crash before the
        consumed marker leaves it pending; replay relies on the dispatcher
        and reservation fences. A live transport must independently authorize
        each dispatch. This is not a worker tool or background browser loop.
        """
        pending = self.pending_results(planning_task_id)
        if not pending:
            return None
        task_id = pending[0]
        state = self.on_result(planning_task_id,task_id)
        with self.store._transaction():
            self.store._db.execute("""INSERT OR IGNORE INTO ae_exchange_result_consumed
                VALUES(?,?,?,?)""",(*self.store._scope,planning_task_id,task_id))
        return state


    def reconcile_internal(self):
        """Owner host only: advance admitted internal steps, never dispatch.

        Uses the same durable writer and immutable admission. Every root is
        isolated from a malformed or expired neighbor. No worker authority.
        """
        if type(self.dispatcher) is not TaskCapabilityStore:
            raise CapabilityDenied("INTERNAL_EXCHANGE_HOST_REQUIRED")
        with self.store._transaction():
            roots = self.store._db.execute("""SELECT planning_task_id
                FROM ae_exchange_authorizations WHERE owner_id=? AND project_id=?
                ORDER BY planning_task_id""",self.store._scope).fetchall()
        outcomes = {}
        for (root,) in roots:
            try:
                state = self.resume(root)
                for _ in range(3):
                    progressed = self.consume_next_result(root)
                    if progressed is None:
                        break
                    state = progressed
                outcomes[root] = state.phase
            except CapabilityDenied:
                outcomes[root] = "HOLD"
        return outcomes
