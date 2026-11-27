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


class AsyncChainDeliveryCoordinator(ChainDeliveryCoordinator):
    """Adapter for an already-authorized asynchronous host transport.

    The callback receives an exact DispatchApproval and deterministic operation
    ID. It must use the existing dispatcher journal and its own authorization.
    No provider-specific transport is instantiated or enabled here. Persist
    a separate intent before calling the port: even a crash before its journal
    is visible is not a reason to retry the callback.
    """
    def __init__(self, chain, dispatcher, authorization, authorize, dispatch_async):
        super().__init__(chain, dispatcher, authorization, authorize)
        if not callable(dispatch_async):
            raise CapabilityDenied("CHAIN_DELIVERY_HOST_REQUIRED")
        self.dispatch_async = dispatch_async
        with chain.store._transaction():
            chain.store._db.execute("""CREATE TABLE IF NOT EXISTS ae_chain_delivery_intents (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                chain_id TEXT NOT NULL, task_id TEXT NOT NULL,
                recipient_id TEXT NOT NULL, route_revision INTEGER NOT NULL,
                PRIMARY KEY(owner_id,project_id,chain_id,task_id))""")

    def _pending_intent(self, state):
        if not state["phase"].startswith("DISPATCH_"):
            return False
        store = self.chain.store
        with store._transaction():
            row = store._db.execute("""SELECT 1 FROM ae_chain_delivery_intents
                WHERE owner_id=? AND project_id=? AND chain_id=? AND task_id=?""",
                (*store._scope,self.authorization.chain_id,state["next_task_id"])).fetchone()
        return row is not None

    async def tick_async(self):
        from hashlib import sha256
        state = self._inspect()
        phase = state["phase"]
        if phase.startswith("READY_"):
            self.chain._walk(self.authorization.chain_id, advance=True)
            return self._inspect()
        if not phase.startswith("DISPATCH_"):
            return state
        if self._pending_intent(state):
            return self._hold(state, "CHAIN_DELIVERY_OUTCOME_UNCERTAIN")
        recipient = state["recipient_id"]
        if recipient not in self._revisions():
            return self._hold(state, "CHAIN_DELIVERY_RECIPIENT_DENIED")
        approval = DispatchApproval(state["next_task_id"], recipient,
                                    self._revisions()[recipient])
        try:
            allowed = self.authorize(self.authorization, approval)
        except Exception:
            allowed = False
        if allowed is not True:
            return self._hold(state, "CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
        store = self.chain.store
        with store._lock:
            if self._inspect() != state:
                return self._hold(state, "CHAIN_DELIVERY_STATE_CHANGED")
            with store._transaction():
                inserted = store._db.execute("""INSERT OR IGNORE INTO ae_chain_delivery_intents
                    VALUES(?,?,?,?,?,?)""", (*store._scope,self.authorization.chain_id,
                    approval.task_id,recipient,approval.route_revision)).rowcount
            if inserted != 1:
                return self._hold(state, "CHAIN_DELIVERY_OUTCOME_UNCERTAIN")
        operation_id = "chain_" + sha256(
            (self.authorization.chain_id + ":" + approval.task_id).encode()).hexdigest()
        try:
            await self.dispatch_async(approval, operation_id)
        except Exception:
            # A callback can fail after sending. Only its durable journal or
            # an actual correlated receipt can resolve that uncertain intent.
            pass
        next_state = self._inspect()
        if next_state == state or self._pending_intent(next_state):
            return self._hold(next_state, "CHAIN_DELIVERY_OUTCOME_UNCERTAIN")
        return next_state

    async def run_ready_async(self):
        state = self._inspect()
        while state["phase"].startswith(("DISPATCH_", "READY_")):
            nxt = await self.tick_async()
            if nxt == state:
                return self._hold(state, "CHAIN_DELIVERY_NO_PROGRESS")
            state = nxt
        return state

    async def run_until_wait_deadline(self, *, wait_seconds, poll_seconds=0.25):
        """One bounded host invocation; waits only on durable internal state.

        Return WAIT on caller deadline; no cancellation of assignments, automatic
        transport retry, provider polling, or permission extension.
        """
        import asyncio
        if (type(wait_seconds) not in (int,float) or not math.isfinite(wait_seconds)
                or wait_seconds < 0 or type(poll_seconds) not in (int,float)
                or not math.isfinite(poll_seconds) or poll_seconds <= 0):
            raise CapabilityDenied("CHAIN_DELIVERY_WAIT_INVALID")
        loop = asyncio.get_running_loop()
        deadline = loop.time()+wait_seconds
        state = await self.run_ready_async()
        while state["phase"].startswith("WAIT_") and loop.time()<deadline:
            await asyncio.sleep(min(poll_seconds,max(0,deadline-loop.time())))
            state = await self.run_ready_async()
        return state


def bind_scoped_browser_chain(chain, dispatcher, authorization, *,
                              runtime, browser_task_id, authorize):
    """Bind the existing async coordinator to an already-authorized host task.

    The caller is the trusted server host, not a worker or model. It must
    independently authorize each exact dispatch through the supplied policy.
    This binding never starts, renews or broadens a browser task, grants
    permissions, handles a provider confirmation or retries a send.
    """
    from .browser_runtime import OwnerBrowserRuntime
    from .browser_operator import BrowserHold

    if (type(runtime) is not OwnerBrowserRuntime
            or type(chain) is not TaskChain
            or type(dispatcher) is not CapabilityDispatcher
            or type(authorization) is not ChainDeliveryAuthorization
            or not callable(authorize)
            or type(browser_task_id) is not str
            or not browser_task_id
            or chain.store._db is not runtime.inbox._store._db()
            or chain.store._lock is not runtime.inbox._lock
            or chain.store._scope != (runtime.scope.owner_id, runtime.project_id)):
        raise CapabilityDenied("CHAIN_BROWSER_HOST_REQUIRED")

    def active_task():
        status = runtime.status()
        return (status["status"] == "RUNNING"
                and status["task_id"] == browser_task_id
                and not runtime._busy
                and authorization.expires_at <= status["expires_at"])

    if not active_task():
        raise CapabilityDenied("CHAIN_BROWSER_TASK_HOLD")

    allowed_agents = frozenset((authorization.planner_id,
                                authorization.executor_id))

    def permitted(auth, approval):
        return (auth == authorization and active_task()
                and approval.recipient_id in allowed_agents
                and authorize(auth, approval) is True
                and active_task())

    async def send(approval, operation_id):
        # No await between this final task check and entry into the existing
        # runtime command fence. The runtime also checks its task and grants.
        if not active_task():
            raise BrowserHold("BROWSER_TASK_HOLD")
        return await runtime.dispatch_capability_task(
            approval.task_id, approval.recipient_id, approval.route_revision,
            operation_id, allowed_agents=allowed_agents)

    return AsyncChainDeliveryCoordinator(chain, dispatcher, authorization,
                                         permitted, send)
