"""Trusted in-process continuation of one preapproved agent exchange.

The host must authenticate the owner and supply the exact authorization.
This module is not an MCP tool, permission issuer, background service or
provider activation mechanism. The injected dispatcher/port independently
enforces its existing transport authorization. Worker output is data.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import hmac
import math
import re

from .task_agent_proposal import _object
from .task_capabilities import CapabilityDenied, TaskCapabilityStore
from .task_capability_dispatch import CapabilityDispatcher, DispatchApproval, DispatchHold
from .task_exchange_state import inspect_owner_exchange, advance_owner_exchange


@dataclass(frozen=True)
class ExchangeAuthorization:
    owner_id: str
    project_id: str
    planning_task_id: str
    planning_body_sha256: str
    planner_id: str
    executor_id: str
    planner_route_revision: int
    executor_route_revision: int
    approved_task: str
    expires_at: float


class ExchangeCoordinator:
    """Continue only the exact preapproved plan and task, not arbitrary text."""

    def __init__(self, dispatcher, principals, authorization):
        if (type(dispatcher) not in (CapabilityDispatcher, TaskCapabilityStore)
                or type(authorization) is not ExchangeAuthorization
                or type(principals) is not dict):
            raise CapabilityDenied("TRUSTED_COORDINATOR_REQUIRED")
        self.dispatcher = dispatcher if type(dispatcher) is CapabilityDispatcher else None
        self.store = dispatcher._store if self.dispatcher is not None else dispatcher
        self.principals = dict(principals)
        allowed = (dispatcher._routes._allowed if self.dispatcher is not None
                   else frozenset(self.principals))
        self.authorization = authorization
        a = authorization
        self.store._task_id(a.planning_task_id)
        if ((a.owner_id, a.project_id) != self.store._scope
                or type(a.planner_id) is not str or type(a.executor_id) is not str
                or a.planner_id == a.executor_id
                or not {a.planner_id, a.executor_id} <= allowed
                or any(type(n) is not int or n < 1 for n in
                       (a.planner_route_revision, a.executor_route_revision))
                or type(a.planning_body_sha256) is not str
                or not re.fullmatch("[0-9a-f]{64}", a.planning_body_sha256)
                or type(a.approved_task) is not str or not a.approved_task.strip()
                or len(a.approved_task) > 8192 or "\x00" in a.approved_task
                or type(a.expires_at) not in (int, float)
                or not math.isfinite(a.expires_at)):
            raise CapabilityDenied("EXCHANGE_AUTHORIZATION_DENIED")

    def inspect(self):
        a = self.authorization
        with self.store._lock:
            with self.store._transaction():
                root = self.store._assignment(a.planning_task_id)
                if root is None or root[0] != a.planner_id:
                    raise CapabilityDenied("EXCHANGE_AUTHORIZATION_CHANGED")
                plan = _object(root[3], {"type","recipient_id","objective"},
                               "EXCHANGE_AUTHORIZATION_CHANGED")
                if (plan["type"] != "agent_task_planning"
                        or plan["recipient_id"] != a.executor_id
                        or not hmac.compare_digest(
                            sha256(root[3].encode("utf-8")).hexdigest(),
                            a.planning_body_sha256)):
                    raise CapabilityDenied("EXCHANGE_AUTHORIZATION_CHANGED")
            state = inspect_owner_exchange(self.store, self.principals, a.planning_task_id)
            # Verify the original proposal at every subsequent step, even
            # when a different owner entry point has already reserved a child.
            if state.phase not in ("DISPATCH_PLANNING", "WAIT_PLANNING", "HOLD"):
                receipt = self.store.collect_result(a.planning_task_id)
                proposal = _object(receipt["body"], {"type","recipient_id","task"},
                                   "EXCHANGE_PROPOSAL_INVALID")
                if proposal["task"] != a.approved_task:
                    return replace(state, phase="HOLD", reason="PROPOSAL_OUTSIDE_APPROVED_TASK")
            if state.phase not in ("COMPLETE","COMPLETE_ERROR","HOLD"):
                if self.store._now() >= a.expires_at:
                    return replace(state, phase="HOLD", reason="EXCHANGE_AUTHORIZATION_EXPIRED")
            return state

    def tick(self):
        """At most one reservation or dispatch; never resend an uncertain send."""
        a = self.authorization
        state = self.inspect()
        if state.phase.startswith("DISPATCH_"):
            if self.dispatcher is None:
                # Existing owner transport must explicitly dispatch this task.
                return state
            revisions = {a.planner_id:a.planner_route_revision,
                         a.executor_id:a.executor_route_revision}
            if state.recipient_id not in revisions:
                raise CapabilityDenied("EXCHANGE_AUTHORIZATION_CHANGED")
            try:
                self.dispatcher.dispatch(DispatchApproval(
                    state.next_task_id, state.recipient_id, revisions[state.recipient_id]))
            except DispatchHold as exc:
                if str(exc) == "ROUTE_REVISION_CHANGED":
                    return replace(state, phase="HOLD", reason="ROUTE_REVISION_CHANGED")
                raise
            return self.inspect()
        if state.phase in ("APPROVE_PROPOSAL","APPROVE_RETURN"):
            # The proposal text is already within the exact approved scope;
            # the return is only correlated result data to the original sender.
            # No model-selected tool, recipient, or fresh authority is granted.
            remaining = int(a.expires_at - self.store._now())
            if remaining < 60:
                return replace(state, phase="HOLD", reason="EXCHANGE_AUTHORIZATION_EXPIRED")
            return advance_owner_exchange(self.store,self.principals,a.planning_task_id,
                expected_phase=state.phase, approved_result_digest=state.result_digest,
                ttl_seconds=min(remaining,900))
        return state

    def run_ready(self):
        """Drain immediate transitions, then yield at WAIT/HOLD/terminal.

        No polling/sleeping or automatic retries. A trusted host can call
        again on an actual result event with the same authorization. Durable
        assignment and dispatch receipts, not this instance, are the state.
        """
        state = self.inspect()
        for _ in range(5):
            if state.phase.startswith("WAIT_") or state.phase in (
                    "HOLD","COMPLETE","COMPLETE_ERROR"):
                return state
            if self.dispatcher is None and state.phase.startswith("DISPATCH_"):
                return state
            state = self.tick()
        return state
