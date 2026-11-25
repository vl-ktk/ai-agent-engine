"""Opt-in MCP OAuth resource-server candidate, not an authorization server.

External issuer must be approved and issue RFC 9068 JWT access tokens for
this exact MCP resource. No token issuing, login UI, credentials provision,
network discovery, CLI wiring, live activation or claim of chat attestation.
"""
from hashlib import sha256
import time
from urllib.parse import urlsplit

from .agent_connection_binding import AgentConnectionDenied, VerifiedConnection
from .agent_message_bus import MailboxError

SCOPE = "agent.mailbox"


def _https(value, *, resource=False):
    if type(value) is not str or len(value) > 2048:
        raise ValueError("OAUTH_URL_REQUIRED")
    try:
        u = urlsplit(value)
        if (u.scheme != "https" or not u.hostname or u.username is not None
                or u.password is not None or u.query or u.fragment
                or (resource and u.path != "/mcp")
                or any(ord(c) <= 32 for c in value)):
            raise ValueError
    except ValueError:
        raise ValueError("OAUTH_URL_REQUIRED") from None
    return value


class JWTAccessVerifier:
    """Pinned RSA public key, issuer, audience, client allowlist and scope.

    Short-lived signed JWT access tokens only; no token-as-identity, no ID
    tokens, no arbitrary key/issuer URLs from JWT headers. Public key rotation
    requires a reviewed configuration update. No real issuer is configured.
    """

    def __init__(self, *, issuer, resource, public_key_pem, client_ids):
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        self.issuer = _https(issuer)
        self.resource = _https(resource, resource=True)
        if (type(client_ids) is not frozenset or not client_ids
                or any(type(c) is not str or not 1 <= len(c) <= 512
                       for c in client_ids)):
            raise ValueError("OAUTH_CLIENT_ALLOWLIST_REQUIRED")
        self.client_ids = client_ids
        if type(public_key_pem) is not bytes:
            raise ValueError("OAUTH_PUBLIC_KEY_REQUIRED")
        try:
            key = load_pem_public_key(public_key_pem)
        except (ValueError, TypeError):
            raise ValueError("OAUTH_PUBLIC_KEY_REQUIRED") from None
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("OAUTH_PUBLIC_KEY_REQUIRED")
        self._key = key

    def claims(self, token):
        import jwt
        if type(token) is not str or not 1 <= len(token) <= 16384:
            return None
        try:
            header = jwt.get_unverified_header(token)
            if (header.get("alg") != "RS256" or header.get("typ") not in
                    ("at+jwt", "application/at+jwt") or
                    any(k in header for k in ("jku", "x5u", "jwk", "crit"))):
                return None
            data = jwt.decode(token, self._key, algorithms=["RS256"],
                              issuer=self.issuer, audience=self.resource,
                              options={"require": ["iss", "sub", "aud", "exp",
                                                    "iat", "client_id", "scope", "jti"]})
            if (data["aud"] != self.resource
                    or type(data["client_id"]) is not str
                    or data["client_id"] not in self.client_ids
                    or type(data["sub"]) is not str or not 1 <= len(data["sub"]) <= 512
                    or type(data["jti"]) is not str or not 1 <= len(data["jti"]) <= 512
                    or type(data["scope"]) is not str or SCOPE not in data["scope"].split()
                    or type(data["exp"]) is not int or type(data["iat"]) is not int
                    or not 0 < data["exp"] - data["iat"] <= 600
                    or data["exp"] <= time.time()):
                return None
            # Enforce same subject validation as the private grant registry.
            VerifiedConnection("validation", "oauth", data["sub"])
            return {"sub": data["sub"], "client_id": data["client_id"],
                    "exp": data["exp"], "scope": data["scope"].split()}
        except (jwt.PyJWTError, AgentConnectionDenied, TypeError, ValueError, OverflowError):
            return None

    async def verify_token(self, token):
        from mcp.server.auth.provider import AccessToken
        data = self.claims(token)
        if data is None:
            return None
        return AccessToken(token=token, client_id=data["client_id"],
                           scopes=data["scope"], expires_at=data["exp"],
                           resource=self.resource, subject=data["sub"],
                           claims={"iss": self.issuer})


def connection_subject(issuer, subject):
    """Namespace the verified subject by issuer, never by display name."""
    return "oauth-" + sha256(issuer.encode("utf-8")).hexdigest(), subject


def create_agent_oauth_resource(bindings, bus, *, verifier):
    """Separate testable server factory; existing owner MCP remains untouched.

    Uses the official SDK's HTTP auth gate and per-request access-token context.
    Trusted host still approves the subject-to-agent grant; no self-enrollment.
    Each tool resolves authority again. No browser/owner administration tools.
    """
    from mcp.server import MCPServer
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.auth.middleware.auth_context import get_access_token
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations
    from pydantic import BaseModel, ConfigDict, Field

    class AgentProfile(BaseModel):
        """Closed, typed OpenAI profile response; identity remains issuer-bound."""
        model_config = ConfigDict(extra="forbid")
        id: str = Field(min_length=1, pattern=r"\S")
        name: str = ""

    issuer = _https(verifier.issuer)
    resource = _https(verifier.resource, resource=True)
    owner = bindings._routes.owner_id
    if (bus._db is not bindings._db or bus._lock is not bindings._lock
            or bus.owner_id != owner or bus.project_id != bindings._routes.project_id):
        raise ValueError("OAUTH_SHARED_WRITER_REQUIRED")
    server = MCPServer("AI Agent Engine mailbox OAuth",
        token_verifier=verifier, auth=AuthSettings(issuer_url=issuer,
            resource_server_url=resource, required_scopes=[SCOPE],
            validate_token_resource=True))
    metadata = {"securitySchemes": [{"type": "oauth2", "scopes": [SCOPE]}]}
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    def invoke(operation, *, agent_id=None):
        token = get_access_token()
        if (token is None or token.subject is None or token.resource != resource
                or (token.claims or {}).get("iss") != issuer or SCOPE not in token.scopes
                or token.expires_at is None or token.expires_at <= time.time()):
            raise ToolError("OAUTH_AUTHENTICATION_REQUIRED")
        try:
            provider, subject = connection_subject(issuer, token.subject)
            identity = VerifiedConnection(owner, provider, subject)
            return bindings.invoke(identity, operation, claimed_agent_id=agent_id)
        except (AgentConnectionDenied, MailboxError) as exc:
            raise ToolError(str(exc)) from None
        except Exception:
            raise ToolError("AGENT_OAUTH_SERVICE_UNAVAILABLE") from None

    @server.tool(meta={**metadata, "openai/profile": True}, annotations=read)
    async def agent_profile() -> AgentProfile:
        """Return the verified connection's stable profile ID, not chat identity."""
        def profile(principal):
            token = get_access_token()
            # Hash a structured pair, separated by a NUL not allowed in subjects.
            opaque = sha256((issuer + "\0" + token.subject).encode()).hexdigest()
            return AgentProfile(id="prf_" + opaque, name=principal.agent_id)
        return invoke(profile)

    @server.tool(meta=metadata, annotations=read)
    async def message_receive(agent_id: str, limit: int = 20, message_id: str | None = None):
        """Read only the authenticated logical mailbox."""
        return {"messages": invoke(lambda p: bus.inbox(p, limit=limit, message_id=message_id),
                                   agent_id=agent_id)}

    @server.tool(meta=metadata, annotations=read)
    async def message_status(agent_id: str, message_id: str):
        """Read an authenticated sender's receipt."""
        return invoke(lambda p: bus.receipt(p, message_id=message_id), agent_id=agent_id)

    @server.tool(meta=metadata, annotations=write)
    async def message_send(agent_id: str, recipient_id: str, body: str,
                           request_id: str, kind: str = "notice", in_reply_to: str | None = None,
                           ttl_seconds: int = 86400, correlation_id: str | None = None):
        """Commit a scoped message; retry identical request_id on transport retry."""
        return invoke(lambda p: bus.post(p, recipient_id=recipient_id, body=body,
            request_id=request_id, kind=kind, in_reply_to=in_reply_to,
            ttl_seconds=ttl_seconds, correlation_id=correlation_id), agent_id=agent_id)

    @server.tool(meta=metadata, annotations=write)
    async def message_ack(agent_id: str, message_id: str, correlation_id: str):
        """Acknowledge only a correlated send for the verified mailbox."""
        return invoke(lambda p: bus.ack(p, message_id=message_id, correlation_id=correlation_id),
                      agent_id=agent_id)

    return server
