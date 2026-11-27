"""Reusable owner-admitted chain delivery over the already authorized transport.

The owner MCP admission is the authorization for exactly one admitted chain.
This module never creates or extends a browser grant, never activates a chat,
never issues a credential, never adds a listener and never edits a host file.
Every exact dispatch is still checked against the durable chain state, the live
route revision and the running owner browser task, exactly like the reviewed
file-bound path.

The next order repeats the same steps: the owner admits a chain over the
authenticated owner MCP, this host binds it to the currently running owner
browser task and the live registered routes, and the existing delivery loop
advances it. No approval file, administrative job or manual host edit is
involved between orders.
"""
from __future__ import annotations

import re
import time

from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold
from .task_capability_dispatch import CapabilityDispatcher
from .task_chain_delivery import (
    ChainDeliveryAuthorization, bind_scoped_browser_chain,
)

CHAIN_ID = re.compile(r"chain_[0-9a-f]{32}\Z")


class NoPort:
    """The real activation port lives inside the leased browser tools.

    The coordinator only authorizes and drives a dispatch; the granted task is
    actually delivered by the existing leased browser port under the running
    owner task. This object never activates anything on its own.
    """

    def activate(self, request):
        raise RuntimeError("USE_EXISTING_SCOPED_RUNTIME")


class ReusableChainDeliveryHost:
    """Trusted host for repeated owner-admitted chains on one runtime.

    One chain is offered at a time. The next order is admitted by the owner
    after the previous chain reached a terminal phase. The host never starts
    or renews a browser task: without a running owner task no chain is
    offered, because the transport grants are the owner's own decision.
    """

    def __init__(self, runtime, store, *, open_chat=None):
        from .browser_runtime import OwnerBrowserRuntime
        from .task_capabilities import TaskCapabilityStore
        if (type(runtime) is not OwnerBrowserRuntime
                or type(store) is not TaskCapabilityStore
                or store._db is not runtime.inbox._store._db()
                or store._lock is not runtime.inbox._lock
                or store._scope != (runtime.scope.owner_id, runtime.project_id)):
            raise ValueError("REUSABLE_CHAIN_DELIVERY_HOST_REQUIRED")
        if open_chat is not None and not callable(open_chat):
            raise ValueError("REUSABLE_CHAIN_DELIVERY_HOST_REQUIRED")
        self._runtime = runtime
        self._store = store
        self._router = None
        # The registered chat selection is the only preparation this host
        # performs. An offline host may supply its own equivalent.
        self._open_chat = open_chat or runtime.open_registered_chat

    def attach_router(self, router):
        """Bind the worker router that owns the existing delivery loop."""
        from .task_connector_http import TaskConnectorRouter
        if type(router) is not TaskConnectorRouter:
            raise ValueError("REUSABLE_CHAIN_DELIVERY_HOST_REQUIRED")
        if self._router is not None and self._router is not router:
            raise ValueError("REUSABLE_CHAIN_DELIVERY_HOST_REQUIRED")
        self._router = router

    def _live_routes(self, agents):
        """Current route revision per agent inside one ChatGPT project."""
        placeholders = ",".join("?" for _ in agents)
        owner, project = self._store._scope
        with self._store._lock:
            rows = self._store._db.execute(
                "SELECT agent_id,chatgpt_project_id,revision FROM ae_chatgpt_routes "
                f"WHERE owner_id=? AND project_id=? AND agent_id IN ({placeholders}) "
                "ORDER BY agent_id,revision DESC",
                (owner, project, *agents)).fetchall()
        latest = {}
        for agent_id, chatgpt_project_id, revision in rows:
            if agent_id not in latest:
                latest[agent_id] = (chatgpt_project_id, revision)
        if set(latest) != set(agents):
            return None
        projects = {value[0] for value in latest.values()}
        if len(projects) != 1:
            return None
        revisions = {agent: value[1] for agent, value in latest.items()}
        if any(type(value) is not int or value < 1 for value in revisions.values()):
            return None
        return projects.pop(), revisions

    async def _ensure_chats(self, agents, task_id):
        """Select the already registered project chats for both agents.

        The runtime keeps every registered chat tab; opening an already open
        chat only selects it. No new chat, grant or permission is created.
        """
        allowed = frozenset(agents)
        for agent in sorted(agents):
            operation_id = "chain_open_%s_%s" % (str(task_id)[-12:], agent)
            await self._open_chat(agent, operation_id, allowed_agents=allowed)

    async def launch(self, chain_id):
        """Offer one owner-admitted chain to the existing delivery loop.

        A definite refusal returns False and leaves the chain untouched. The
        owner may admit the same chain again later; an uncertain internal
        error is never turned into a second offer of the same chain.
        """
        if type(chain_id) is not str or not CHAIN_ID.fullmatch(chain_id):
            return False
        router = self._router
        chain = getattr(self._store, "_task_chain", None)
        if router is None or chain is None or chain.store is not self._store:
            return False
        try:
            state = chain.status(chain_id)
        except Exception:
            return False
        if state["phase"] in ("COMPLETE", "HOLD"):
            return False
        try:
            record = chain._record(chain_id)
            if record is None:
                return False
            spec = chain._decode(record)
        except Exception:
            return False
        spec_sha256 = record[1]
        planner, executor = spec["planner_id"], spec["executor_id"]
        if planner == executor or not {planner, executor} <= set(chain.principals):
            return False
        status = self._runtime.status()
        if status["status"] != "RUNNING" or not status.get("task_id"):
            return False
        if status.get("unknown_operations"):
            return False
        task_id = status["task_id"]
        expires_at = min(float(spec["expires_at"]), float(status["expires_at"]))
        if expires_at <= time.time():
            return False
        routes = self._live_routes((planner, executor))
        if routes is None:
            return False
        chatgpt_project_id, revisions = routes
        try:
            await self._ensure_chats((planner, executor), task_id)
        except Exception:
            return False
        owner, project = self._store._scope
        authorization = ChainDeliveryAuthorization(
            owner, project, chain_id, spec_sha256, planner, executor,
            revisions[planner], revisions[executor], expires_at)
        try:
            registry = ChatGPTProjectRouteRegistry(
                self._store._db, self._store._lock, owner_id=owner,
                project_id=project, chatgpt_project_id=chatgpt_project_id,
                allowed_agents=frozenset((planner, executor)))
        except ChatRouteHold:
            return False
        dispatcher = CapabilityDispatcher(self._store, registry, NoPort())

        def permitted(auth, approval):
            """Host policy for one exact dispatch; never a model decision."""
            if auth != authorization:
                return False
            try:
                current = chain.status(auth.chain_id)
            except Exception:
                return False
            if not current["phase"].startswith("DISPATCH_"):
                return False
            if current["next_task_id"] != approval.task_id:
                return False
            if current["recipient_id"] != approval.recipient_id:
                return False
            try:
                route = registry.active(agent_id=approval.recipient_id)
            except ChatRouteHold:
                return False
            if route.revision != approval.route_revision:
                return False
            with self._store._lock:
                observed = chain._record(auth.chain_id)
            if observed is None or observed[1] != auth.spec_sha256:
                return False
            return True

        try:
            coordinator = bind_scoped_browser_chain(
                chain, dispatcher, authorization, runtime=self._runtime,
                browser_task_id=task_id, authorize=permitted)
        except Exception:
            return False
        try:
            return router.offer_delivery(coordinator)
        except Exception:
            return False
