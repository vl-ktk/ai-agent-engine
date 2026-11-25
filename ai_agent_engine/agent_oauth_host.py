"""Opt-in same-writer HTTP composition. No live activation or new DB.

The legacy app retains its private /mcp endpoint and credentials. Only the
reserved internal OAuth paths may be routed from a future public edge.
"""
from .agent_connection_binding import AgentConnectionBindings
from .agent_message_bus import AgentMessageBus
from .agent_oauth_resource import create_agent_oauth_resource

OAUTH_MCP_PATH = "/agent-oauth/mcp"
OAUTH_METADATA_PATH = "/agent-oauth/.well-known/oauth-protected-resource/mcp"


def create_agent_oauth_host_http(runtime, *, routes, agent_peers, verifier, legacy_app):
    """Return ASGI app and private bindings for the trusted host."""
    from .browser_runtime import OwnerBrowserRuntime
    from .chatgpt_web_routes import ChatGPTProjectRouteRegistry
    from starlette.responses import Response

    if (type(runtime) is not OwnerBrowserRuntime
            or type(routes) is not ChatGPTProjectRouteRegistry
            or routes._db is not runtime.inbox._store._db()
            or routes._lock is not runtime.inbox._lock
            or routes.owner_id != runtime.scope.owner_id
            or routes.project_id != runtime.project_id
            or not callable(legacy_app)):
        raise ValueError("OAUTH_SHARED_RUNTIME_REQUIRED")

    bindings = AgentConnectionBindings(routes, agent_peers=agent_peers)
    bus = AgentMessageBus(routes._db, routes._lock, owner_id=routes.owner_id,
                          project_id=routes.project_id)
    oauth_app = create_agent_oauth_resource(bindings, bus, verifier=verifier
        ).streamable_http_app(stateless_http=True, json_response=True)

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            async with oauth_app.router.lifespan_context(oauth_app):
                return await legacy_app(scope, receive, send)
        path = scope.get("path", "")
        if path == OAUTH_MCP_PATH or path == OAUTH_METADATA_PATH:
            if scope["type"] != "http":
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                raise ValueError("UNSUPPORTED_OAUTH_TRANSPORT")
            headers = [v for k, v in scope.get("headers", []) if k.lower() == b"authorization"]
            if len(headers) > 1:
                return await Response(status_code=401, headers={"Cache-Control": "no-store"})(scope, receive, send)
            target = path.removeprefix("/agent-oauth")
            return await oauth_app({**scope, "path": target, "raw_path": target.encode("ascii")}, receive, send)
        if path == "/agent-oauth" or path.startswith("/agent-oauth/"):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await Response(status_code=404)(scope, receive, send)
        return await legacy_app(scope, receive, send)

    return app, bindings
