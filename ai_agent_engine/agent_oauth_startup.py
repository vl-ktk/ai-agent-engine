"""Private host opt-in; no credential generation, public grants or new writer.

Configuration carries only the already verified issuer public signing key and
exact resource/client/project identifiers. Never store a client secret here.
An unassigned OAuth subject can authenticate but cannot access any mailbox.
"""
import json
from dataclasses import dataclass, field

from .agent_oauth_resource import JWTAccessVerifier


@dataclass(frozen=True, slots=True)
class OAuthStartup:
    verifier: JWTAccessVerifier = field(repr=False)
    chatgpt_project_id: str


def read_oauth_config(raw):
    from .chatgpt_web_routes import _id
    data = json.loads(raw)
    if (type(data) is not dict or set(data) != {
            "issuer", "resource", "client_id", "public_key_pem", "chatgpt_project_id"}
            or any(type(v) is not str for v in data.values())):
        raise ValueError("OAUTH_HOST_CONFIG_INVALID")
    try:
        project = _id(data["chatgpt_project_id"], external=True)
        verifier = JWTAccessVerifier(issuer=data["issuer"], resource=data["resource"],
            client_ids=frozenset({data["client_id"]}),
            public_key_pem=data["public_key_pem"].encode("ascii"))
    except Exception:
        raise ValueError("OAUTH_HOST_CONFIG_INVALID") from None
    return OAuthStartup(verifier, project)


def attach_oauth(runtime, *, oauth, agent_peers, legacy_app):
    from .agent_message_binding import host_agent_peers
    from .chatgpt_web_routes import ChatGPTProjectRouteRegistry
    from .agent_oauth_host import create_agent_oauth_host_http

    if type(oauth) is not OAuthStartup:
        raise ValueError("OAUTH_HOST_CONFIG_REQUIRED")
    peers = host_agent_peers(agent_peers)
    routes = ChatGPTProjectRouteRegistry(runtime.inbox._store._db(), runtime.inbox._lock,
        owner_id=runtime.scope.owner_id, project_id=runtime.project_id,
        chatgpt_project_id=oauth.chatgpt_project_id, allowed_agents=frozenset(peers))
    return create_agent_oauth_host_http(runtime, routes=routes, agent_peers=peers,
        verifier=oauth.verifier, legacy_app=legacy_app)
