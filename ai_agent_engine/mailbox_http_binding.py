"""Optional host composition: bearer credential selects one logical mailbox.

No credential generation, file writes, public listener or CLI enablement.
This authenticates the configured mailbox authority, not a ChatGPT conversation.
"""
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
import hmac
import re


_AGENT_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z')
LEGACY_MAILBOX_AGENTS = frozenset(('gpt1', 'gpt2'))


def validated_mailbox_agents(agents):
    """A nonempty immutable roster supplied by the trusted host, not the client."""
    if (type(agents) is not frozenset or not agents
            or any(type(a) is not str or not _AGENT_ID.fullmatch(a) for a in agents)):
        raise ValueError('TRUSTED_MAILBOX_AGENT_ROSTER_REQUIRED')
    return agents


def _validated_tokens(tokens):
    if (type(tokens) is not dict or not tokens
            or any(type(a) is not str or not _AGENT_ID.fullmatch(a) for a in tokens)
            or any(type(t) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{43,256}', t)
                   for t in tokens.values())
            or len(set(tokens.values())) != len(tokens)):
        raise ValueError('TRUSTED_DISTINCT_MAILBOX_CREDENTIALS_REQUIRED')
    return dict(tokens)


class CredentialMailboxASGI:
    """Dispatch only by credential, never path, query, headers with role, or meta."""
    def __init__(self, apps, tokens, lifespan_app, *, owner_app=None, owner_token=None):
        tokens = _validated_tokens(tokens)
        if type(apps) is not dict or set(apps) != set(tokens) or not all(
                callable(app) for app in apps.values()) or not callable(lifespan_app):
            raise ValueError('TRUSTED_MAILBOX_APPS_REQUIRED')
        # Store digests, not raw bearer material. Compare fixed-length digests.
        self._routes = tuple((hashlib.sha256(('Bearer ' + tokens[a]).encode()).digest(), apps[a])
                             for a in sorted(tokens))
        if owner_app is not None or owner_token is not None:
            if (not callable(owner_app) or type(owner_token) is not str
                    or not re.fullmatch(r'[A-Za-z0-9_-]{43,256}', owner_token)
                    or owner_token in tokens.values()):
                raise ValueError('DISTINCT_OWNER_CREDENTIAL_REQUIRED')
            self._routes += ((hashlib.sha256(('Bearer ' + owner_token).encode()).digest(), owner_app),)
        self._lifespan = lifespan_app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self._lifespan(scope, receive, send)
        if scope['type'] != 'http':
            if scope['type'] == 'websocket':
                return await send({'type': 'websocket.close', 'code': 1008})
            raise ValueError('UNSUPPORTED_MAILBOX_TRANSPORT')
        headers = [v for k, v in scope.get('headers', []) if k.lower() == b'authorization']
        selected = None
        if len(headers) == 1 and type(headers[0]) is bytes and len(headers[0]) <= 263:
            digest = hashlib.sha256(headers[0]).digest()
            for expected, app in self._routes:
                if hmac.compare_digest(digest, expected):
                    selected = app
        if selected is None:
            await send({'type': 'http.response.start', 'status': 401, 'headers': [
                (b'www-authenticate', b'Bearer'), (b'cache-control', b'no-store')]})
            return await send({'type': 'http.response.body', 'body': b''})
        return await selected(scope, receive, send)


def create_authenticated_mailbox_http(runtime, *, mailbox_tokens, agent_peers=None, owner_token=None,
                                      task_capability_store=None, chain_launch=None):
    """Trusted host supplies existing approved credentials; default CLI unchanged.

    All MCP apps share runtime.inbox, its SQLite writer, locks and browser gate.
    Lifespans are entered/exited together; failed startup unwinds earlier apps.
    """
    tokens = _validated_tokens(mailbox_tokens)  # before any MCP/SQLite side effect
    from .agent_message_binding import host_agent_peers
    peers = host_agent_peers(agent_peers)
    if not tokens.keys() <= peers.keys():
        raise ValueError('CREDENTIAL_AGENT_NOT_CONFIGURED')
    if owner_token is not None and (type(owner_token) is not str or
            not re.fullmatch(r'[A-Za-z0-9_-]{43,256}', owner_token) or owner_token in tokens.values()):
        raise ValueError('DISTINCT_OWNER_CREDENTIAL_REQUIRED')
    if task_capability_store is not None and owner_token is None:
        raise ValueError("OWNER_TASK_CONNECTOR_REQUIRED")
    from starlette.applications import Starlette
    from .browser_runtime import create_owner_runtime_mcp
    apps = {a: create_owner_runtime_mcp(runtime, bound_agent_id=a, agent_peers=peers).streamable_http_app(
                stateless_http=True, json_response=True) for a in sorted(tokens)}
    owner_options = {} if task_capability_store is None else {"task_capability_store": task_capability_store}
    if chain_launch is not None:
        if task_capability_store is None:
            raise ValueError("OWNER_TASK_CONNECTOR_REQUIRED")
        owner_options["chain_launch"] = chain_launch
    owner_app = None if owner_token is None else create_owner_runtime_mcp(runtime, **owner_options).streamable_http_app(
        stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with AsyncExitStack() as stack:
            for app in apps.values():
                await stack.enter_async_context(app.router.lifespan_context(app))
            if owner_app is not None:
                await stack.enter_async_context(owner_app.router.lifespan_context(owner_app))
            yield

    return CredentialMailboxASGI(apps, tokens, Starlette(lifespan=lifespan),
                                 owner_app=owner_app, owner_token=owner_token)
