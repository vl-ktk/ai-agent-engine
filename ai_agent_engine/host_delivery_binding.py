"""Host-side composition for a separately authorized scoped delivery.

Only an independently provisioned private host approval can select a chain.
This module cannot create approval files, start browser sessions, grant browser
rights, accept model/worker authority, or bypass any existing transport check.
An absent/revoked/invalid approval or ambiguous delivery stops the coordinator.
"""
from dataclasses import fields
from hashlib import sha256
import json

from .task_chain_delivery import (
    ChainDeliveryAuthorization, bind_scoped_browser_chain,
)
from .task_capability_dispatch import CapabilityDispatcher, DispatchHold
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry


class NoDirectActivation:
    def activate(self, request):
        raise DispatchHold("USE_EXISTING_SCOPED_RUNTIME")


class HostDeliveryBinding:
    def __init__(self, runtime, store, approval_path):
        self.runtime = runtime
        self.store = store
        self.approval_path = approval_path
        self._seen = set()
        self._disabled = False

    def _read(self):
        from .browser_runtime import private_file
        raw = private_file(self.approval_path)
        doc = json.loads(raw)
        if type(doc) is not dict or set(doc) != {
            "authorization", "browser_task_id", "chatgpt_project_id"
        }:
            raise ValueError("INVALID_HOST_APPROVAL")
        auth = doc["authorization"]
        if type(auth) is not dict or set(auth) != {
            f.name for f in fields(ChainDeliveryAuthorization)
        }:
            raise ValueError("INVALID_HOST_APPROVAL")
        if type(doc["browser_task_id"]) is not str or type(doc["chatgpt_project_id"]) is not str:
            raise ValueError("INVALID_HOST_APPROVAL")
        return sha256(raw).digest(), doc, ChainDeliveryAuthorization(**auth)

    def take(self):
        """A single coordinator per independently approved chain per process.

        The approval is never created or renewed here. Browser sessions are
        held on service restart by the existing runtime; no automatic recovery.
        """
        if self._disabled:
            return None
        try:
            fingerprint, doc, auth = self._read()
            if type(auth.chain_id) is not str or auth.chain_id in self._seen:
                return None
            chain = self.store._task_chain
            status = self.runtime.status()
            if status["status"] != "RUNNING" or status["task_id"] != doc["browser_task_id"]:
                return None
            if len(self._seen) >= 256:
                # Bound retained identifiers; refuse all further admissions.
                self._disabled = True
                return None
            self._seen.add(auth.chain_id)
            if (auth.owner_id, auth.project_id) != self.store._scope:
                return None
            agents = frozenset((auth.planner_id, auth.executor_id))
            if len(agents) != 2 or not agents <= chain.principals.keys():
                return None
            routes = ChatGPTProjectRouteRegistry(
                self.store._db, self.store._lock, owner_id=auth.owner_id,
                project_id=auth.project_id, chatgpt_project_id=doc["chatgpt_project_id"],
                allowed_agents=agents)
            dispatcher = CapabilityDispatcher(self.store, routes, NoDirectActivation())
            def authorize(current, approval):
                # Only the separately provisioned exact scope is authoritative.
                # Re-read on every attempt so deletion/replacement stops delivery.
                try:
                    observed, _, saved = self._read()
                    state = chain.status(auth.chain_id)
                    return (observed == fingerprint and saved == current == auth
                            and self.store._now() < auth.expires_at
                            and state["phase"].startswith("DISPATCH_")
                            and state["next_task_id"] == approval.task_id
                            and state["recipient_id"] == approval.recipient_id
                            and routes.active(agent_id=approval.recipient_id).revision
                                == approval.route_revision)
                except Exception:
                    return False
            return bind_scoped_browser_chain(chain, dispatcher, auth,
                runtime=self.runtime, browser_task_id=doc["browser_task_id"],
                authorize=authorize)
        except Exception:
            # No sensitive approval details, credentials or URLs in logs.
            return None
