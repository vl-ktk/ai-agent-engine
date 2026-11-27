"""Opt-in private HTTP composition for a separate restricted worker connector.

The worker connector's host credential is shared by task workers, not an
agent identity. Each operation additionally requires a task capability.
Owner/legacy credentials must differ. Both MCP surfaces share one writer.
No public listener, tunnel, new credential or provider action is created.
"""
import hashlib
import asyncio
import logging
from contextlib import suppress
import hmac
import re

from .agent_message_bus import AgentMessageBus
from .task_capabilities import TaskCapabilityStore
from .task_capability_mcp import create_task_capability_mcp


_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,256}\Z")
WORKER_PATH = "/task-mcp"


def validate_worker_token(token, *, other_tokens):
    if (type(token) is not str or not _TOKEN.fullmatch(token)
            or token in other_tokens):
        raise ValueError("DISTINCT_TASK_CONNECTOR_CREDENTIAL_REQUIRED")


class TaskConnectorRouter:
    """Exact worker path; a worker credential can never reach legacy tools."""
    def __init__(self, legacy_app, worker_app, *, worker_token, other_tokens, recovery=None,
                 delivery=None, delivery_binding=None):
        validate_worker_token(worker_token, other_tokens=other_tokens)
        self._legacy = legacy_app
        self._worker = worker_app
        self._recovery = recovery
        # Only trusted host composition may supply an already-authorized
        # coordinator. A worker result is a wake signal, never authority.
        if delivery is not None:
            from .task_chain_delivery import AsyncChainDeliveryCoordinator
            if (type(delivery) is not AsyncChainDeliveryCoordinator
                    or recovery is None or delivery.chain.store is not recovery.store):
                raise ValueError("CHAIN_DELIVERY_HOST_REQUIRED")
        self._delivery = delivery
        if delivery_binding is not None:
            from .host_delivery_binding import HostDeliveryBinding
            if (type(delivery_binding) is not HostDeliveryBinding or delivery is not None
                    or recovery is None or delivery_binding.store is not recovery.store):
                raise ValueError("CHAIN_DELIVERY_HOST_REQUIRED")
        self._delivery_binding = delivery_binding
        self._digest = hashlib.sha256(("Bearer "+worker_token).encode("ascii")).digest()

    def offer_delivery(self, delivery):
        """Accept one independently authorized coordinator from trusted host code.

        This in-process API is not an MCP/HTTP operation. It cannot create or
        extend any transport permission. The existing file-bound browser path
        is exclusive and unchanged. Only the same SQLite writer and registered
        chain runtime can supply a coordinator; its policy is still checked by
        the coordinator for every dispatch.
        """
        from .task_chain_delivery import AsyncChainDeliveryCoordinator
        if (type(delivery) is not AsyncChainDeliveryCoordinator
                or self._recovery is None
                or delivery.chain.store is not self._recovery.store
                or delivery.chain is not getattr(self._recovery.store, "_task_chain", None)
                or self._delivery_binding is not None):
            raise ValueError("CHAIN_DELIVERY_HOST_REQUIRED")
        if self._delivery is not None:
            return False
        state = delivery._inspect()
        if state["phase"] in ("COMPLETE", "HOLD") or delivery._pending_intent(state):
            return False
        self._delivery = delivery
        self._recovery.store.result_ready.set()
        return True

    def _worker_auth(self, scope):
        auth = [v for k,v in scope.get("headers",[]) if k.lower()==b"authorization"]
        return (len(auth)==1 and type(auth[0]) is bytes and len(auth[0])<=263
                and hmac.compare_digest(hashlib.sha256(auth[0]).digest(),self._digest))

    async def __call__(self, scope, receive, send):
        if scope["type"]=="lifespan":
            return await self._lifespan(scope,receive,send)
        if scope["type"]!="http":
            if scope["type"]=="websocket":
                return await send({"type":"websocket.close","code":1008})
            raise ValueError("UNSUPPORTED_TASK_TRANSPORT")
        from starlette.responses import Response
        path=scope.get("path")
        raw_path=scope.get("raw_path")
        worker_auth=self._worker_auth(scope)
        if path==WORKER_PATH:
            if raw_path not in (None,b"/task-mcp") or not worker_auth:
                return await Response(status_code=401,headers={"Cache-Control":"no-store",
                    "WWW-Authenticate":"Bearer"})(scope,receive,send)
            return await self._worker({**scope,"path":"/mcp","raw_path":b"/mcp"},receive,send)
        if worker_auth or (isinstance(path,str) and path.startswith(WORKER_PATH)):
            return await Response(status_code=401,headers={"Cache-Control":"no-store",
                "WWW-Authenticate":"Bearer"})(scope,receive,send)
        return await self._legacy(scope,receive,send)

    async def _lifespan(self,scope,receive,send):
        # Drive the existing legacy ASGI lifecycle, including owner auth wrappers.
        # Worker MCP is a Starlette application with its own lifespan context.
        async with self._worker.router.lifespan_context(self._worker):
            consumer = (asyncio.create_task(self._consume_internal())
                        if self._recovery is not None else None)
            try:
                await self._legacy(scope,receive,send)
            finally:
                if consumer is not None:
                    consumer.cancel()
                    with suppress(asyncio.CancelledError):
                        await consumer

    async def _consume_internal(self):
        # Same event-loop thread and SQLite writer. Periodic durable reads
        # recover lost hints. External delivery is opt-in from the host;
        # absent an independently authorized coordinator this is internal only.
        recovery = self._recovery
        signal = recovery.store.result_ready
        ticks = 0
        while True:
            if ticks == 0 or signal.is_set():
                signal.clear()
                try:
                    recovery.reconcile_internal()
                    chain=getattr(recovery.store,"_task_chain",None)
                    if chain is not None:
                        chain.reconcile_internal()
                except Exception:
                    logging.getLogger(__name__).warning("EXCHANGE_INTERNAL_RECONCILE_HOLD")
                if self._delivery is None and self._delivery_binding is not None:
                    self._delivery = self._delivery_binding.take()
                if self._delivery is not None:
                    try:
                        state = await self._delivery.run_ready_async()
                        if state["phase"] in ("HOLD", "COMPLETE"):
                            self._delivery = None
                    except Exception:
                        # An uncertain call must never be automatically retried.
                        self._delivery = None
                        logging.getLogger(__name__).warning("CHAIN_DELIVERY_HOST_HOLD")
                ticks = 20
            ticks -= 1
            await asyncio.sleep(0.25)


def build_task_store(runtime):
    bus=AgentMessageBus(runtime.inbox._store._db(),runtime.inbox._lock,
        owner_id=runtime.scope.owner_id,project_id=runtime.project_id)
    return TaskCapabilityStore(bus)


def attach_task_connector(store, legacy_app, *, worker_token, other_tokens,
                          delivery=None, delivery_binding=None):
    validate_worker_token(worker_token,other_tokens=other_tokens)
    worker=create_task_capability_mcp(store).streamable_http_app(
        stateless_http=True,json_response=True)
    return TaskConnectorRouter(legacy_app,worker,worker_token=worker_token,
                               other_tokens=other_tokens,
                               recovery=getattr(store,"_exchange_recovery",None), delivery=delivery,
                               delivery_binding=delivery_binding)
