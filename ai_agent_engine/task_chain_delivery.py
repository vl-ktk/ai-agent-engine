"""Transport-neutral host contract for a single admitted task chain.

A trusted host must independently supply an authorized activation port and
authorize every exact delivery. No ChatGPT browser binding, provider request,
background service, credentials, or MCP tool is added by this module.
"""
from dataclasses import dataclass
import math
import re

from .task_capabilities import CapabilityDenied
from .task_capability_dispatch import CapabilityDispatcher, DispatchApproval, DispatchHold
from .task_chain import TaskChain


@dataclass(frozen=True)
class ChainDeliveryAuthorization:
    owner_id: str
    project_id: str
    chain_id: str
    spec_sha256: str
    planner_id: str
    executor_id: str
    planner_route_revision: int
    executor_route_revision: int
    expires_at: float


class ChainDeliveryCoordinator:
    """One trusted host can advance the admitted chain over an authorized port.

    The authorize callback is a host policy decision, not a model result.
    Never retry an uncertain delivery. Durable assignment/dispatch receipts
    remain the source of truth. A missing or unavailable transport stays HOLD.
    """

    def __init__(self, chain, dispatcher, authorization, authorize):
        if (type(chain) is not TaskChain
                or type(dispatcher) is not CapabilityDispatcher
                or dispatcher._store is not chain.store
                or type(authorization) is not ChainDeliveryAuthorization
                or not callable(authorize)):
            raise CapabilityDenied("CHAIN_DELIVERY_HOST_REQUIRED")
        a = authorization
        if ((a.owner_id, a.project_id) != chain.store._scope
                or type(a.chain_id) is not str
                or not re.fullmatch("chain_[0-9a-f]{32}", a.chain_id)
                or type(a.spec_sha256) is not str
                or not re.fullmatch("[0-9a-f]{64}", a.spec_sha256)
                or type(a.planner_id) is not str or type(a.executor_id) is not str
                or a.planner_id == a.executor_id
                or not {a.planner_id, a.executor_id} <= dispatcher._routes._allowed
                or any(type(n) is not int or n < 1 for n in
                       (a.planner_route_revision, a.executor_route_revision))
                or type(a.expires_at) not in (int, float)
                or not math.isfinite(a.expires_at)):
            raise CapabilityDenied("CHAIN_DELIVERY_AUTHORIZATION_DENIED")
        self.chain, self.dispatcher = chain, dispatcher
        self.authorization, self.authorize = a, authorize

    def _hold(self, state, reason):
        return dict(state, phase="HOLD", reason=reason)

    def _inspect(self):
        a = self.authorization
        store = self.chain.store
        with store._transaction():
            record = self.chain._record(a.chain_id)
            spec = self.chain._decode(record)
            if (record[1] != a.spec_sha256
                    or spec["planner_id"] != a.planner_id
                    or spec["executor_id"] != a.executor_id
                    or a.expires_at > spec["expires_at"]):
                raise CapabilityDenied("CHAIN_DELIVERY_AUTHORIZATION_CHANGED")
        state = self.chain.status(a.chain_id)
        if state["phase"] not in ("COMPLETE", "HOLD"):
            if store._now() >= a.expires_at:
                return self._hold(state, "CHAIN_DELIVERY_AUTHORIZATION_EXPIRED")
            from .chatgpt_web_routes import ChatRouteHold
            try:
                for agent, revision in self._revisions().items():
                    if self.dispatcher._routes.active(agent_id=agent).revision != revision:
                        return self._hold(state, "CHAIN_DELIVERY_ROUTE_CHANGED")
            except ChatRouteHold:
                return self._hold(state, "CHAIN_DELIVERY_ROUTE_UNAVAILABLE")
        return state

    def _revisions(self):
        a = self.authorization
        return {a.planner_id: a.planner_route_revision,
                a.executor_id: a.executor_route_revision}

    def tick(self):
        """At most one internal reservation or authorized delivery attempt."""
        state = self._inspect()
        phase = state["phase"]
        if phase.startswith("READY_"):
            self.chain._walk(self.authorization.chain_id, advance=True)
            return self._inspect()
        if not phase.startswith("DISPATCH_"):
            return state
        recipient = state["recipient_id"]
        if recipient not in self._revisions():
            return self._hold(state, "CHAIN_DELIVERY_RECIPIENT_DENIED")
        approval = DispatchApproval(state["next_task_id"], recipient,
                                    self._revisions()[recipient])
        try:
            permitted = self.authorize(self.authorization, approval)
        except Exception:
            permitted = False
        if permitted is not True:
            return self._hold(state, "CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
        # Recheck immutable admission and route after the policy decision.
        if self._inspect() != state:
            return self._hold(state, "CHAIN_DELIVERY_STATE_CHANGED")
        try:
            self.dispatcher.dispatch(approval)
        except DispatchHold:
            return self._hold(state, "CHAIN_DELIVERY_DISPATCH_HOLD")
        return self._inspect()

    def run_ready(self):
        """Drain ready transitions; yield immediately on WAIT, HOLD or COMPLETE.

        The host can call again on a real receipt. No sleep, background wake,
        transport retry or provider-specific behavior.
        """
        state = self._inspect()
        while state["phase"].startswith(("DISPATCH_", "READY_")):
            next_state = self.tick()
            if next_state == state:
                return self._hold(state, "CHAIN_DELIVERY_NO_PROGRESS")
            state = next_state
        return state
