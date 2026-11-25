"""Opt-in private HTTP composition for a separate restricted worker connector.

The worker connector's host credential is shared by task workers, not an
agent identity. Each operation additionally requires a task capability.
Owner/legacy credentials must differ. Both MCP surfaces share one writer.
No public listener, tunnel, new credential or provider action is created.
"""
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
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
    def __init__(self, legacy_app, worker_app, *, worker_token, other_tokens):
        validate_worker_token(worker_token, other_tokens=other_tokens)
        self._legacy = legacy_app
        self._worker = worker_app
        self._digest = hashlib.sha256(("Bearer "+worker_token).encode("ascii")).digest()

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
            await self._legacy(scope,receive,send)


def attach_task_connector(runtime, legacy_app, *, worker_token, other_tokens):
    validate_worker_token(worker_token,other_tokens=other_tokens)
    bus=AgentMessageBus(runtime.inbox._store._db(),runtime.inbox._lock,
        owner_id=runtime.scope.owner_id,project_id=runtime.project_id)
    store=TaskCapabilityStore(bus)
    worker=create_task_capability_mcp(store).streamable_http_app(
        stateless_http=True,json_response=True)
    return TaskConnectorRouter(legacy_app,worker,worker_token=worker_token,
                               other_tokens=other_tokens),store
