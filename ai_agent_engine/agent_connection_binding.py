"""Host-only logical agent connection grants on the existing route registry.

An upstream trusted authentication adapter must verify a distinct connection
subject before invoking this module. A string from MCP arguments, client meta,
chat title, session ID or a shared owner credential is NOT that verification.
No provider adapter, MCP enrollment tool, token issuance or startup integration.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
import sqlite3

from .agent_message_binding import host_agent_peers
from .agent_message_bus import MessagePrincipal
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


class AgentConnectionDenied(RuntimeError):
    """Fixed denial codes only."""


@dataclass(frozen=True, slots=True, repr=False)
class VerifiedConnection:
    """Internal input from a trusted verifier, NOT proof by construction.

    subject is an authenticated connection/profile identifier, not a secret.
    The adapter must NOT construct this from a self-asserted session or ID.
    The class is not accepted by any MCP tool or deserialized from requests.
    """
    owner_id: str
    provider: str
    subject: str

    def __post_init__(self):
        if (type(self.owner_id) is not str or not _ID.fullmatch(self.owner_id)
                or type(self.provider) is not str or not _ID.fullmatch(self.provider)
                or type(self.subject) is not str or not 1 <= len(self.subject) <= 512
                or any(ord(c) < 33 or ord(c) == 127 for c in self.subject)):
            raise AgentConnectionDenied("CONNECTION_IDENTITY_INVALID")
        try:
            self.subject.encode("utf-8")
        except UnicodeError:
            raise AgentConnectionDenied("CONNECTION_IDENTITY_INVALID") from None


@dataclass(frozen=True, slots=True)
class AgentConnectionGrant:
    agent_id: str
    route_revision: int
    generation: int
    enabled: bool


class AgentConnectionBindings:
    """Private grants, not a duplicate agent registry or a provider verifier.

    Reuse the route registry's exact writer/lock and trusted explicit peer graph.
    One verified connection subject can select only one agent per owner across
    projects. Rotation and revocation invalidate old grants. Host calls are
    synchronous and authorize anew under the writer lock for each operation.
    This component is not wired into live HTTP/MCP; existing owner and agent
    connectors retain their current behavior until a supported adapter exists.
    """

    def __init__(self, routes, *, agent_peers):
        if type(routes) is not ChatGPTProjectRouteRegistry:
            raise AgentConnectionDenied("TRUSTED_ROUTE_REGISTRY_REQUIRED")
        peers = host_agent_peers(agent_peers)
        if not peers.keys() <= routes._allowed:
            raise AgentConnectionDenied("CONNECTION_ROSTER_MISMATCH")
        self._routes = routes
        self._db = routes._db
        self._lock = routes._lock
        self._peers = peers
        with self._lock, self._db:
            self._db.execute("""CREATE TABLE IF NOT EXISTS ae_agent_connection_grants (
                owner_id TEXT NOT NULL,
                project_id TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                subject_digest TEXT NOT NULL,
                route_revision INTEGER NOT NULL CHECK(route_revision >= 1),
                generation INTEGER NOT NULL CHECK(generation >= 1),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                PRIMARY KEY(owner_id, project_id, agent_id),
                UNIQUE(owner_id, provider, subject_digest)
            )""")

    def _subject(self, identity):
        if (type(identity) is not VerifiedConnection
                or identity.owner_id != self._routes.owner_id):
            raise AgentConnectionDenied("VERIFIED_CONNECTION_REQUIRED")
        return identity.provider, sha256(identity.subject.encode("utf-8")).hexdigest()

    def _scope(self):
        return self._routes.owner_id, self._routes.project_id

    def _agent(self, agent_id):
        if type(agent_id) is not str or agent_id not in self._peers:
            raise AgentConnectionDenied("CONNECTION_AGENT_DENIED")
        return agent_id

    def _route_revision(self, agent_id):
        try:
            return self._routes.active(agent_id=agent_id).revision
        except ChatRouteHold:
            raise AgentConnectionDenied("CONNECTION_ROUTE_REQUIRED") from None

    def _current(self, agent_id):
        return self._db.execute("""SELECT provider, subject_digest, route_revision,
            generation, enabled FROM ae_agent_connection_grants
            WHERE owner_id=? AND project_id=? AND agent_id=?""",
            (*self._scope(), agent_id)).fetchone()

    @staticmethod
    def _check_generation(value):
        if type(value) is not int or value < 0:
            raise AgentConnectionDenied("CONNECTION_GENERATION_INVALID")

    def approve(self, *, agent_id, identity, expected_generation, expected_route_revision):
        """Trusted host approval only; not exposed to agent/model calls.

        Initial grant requires generation 0. Rebinding requires current CAS and
        verified current route revision. Revoked subject remains reserved until
        an explicit replacement for that agent, preventing automatic transfer.
        """
        agent_id = self._agent(agent_id)
        provider, digest = self._subject(identity)
        self._check_generation(expected_generation)
        if type(expected_route_revision) is not int or expected_route_revision < 1:
            raise AgentConnectionDenied("CONNECTION_ROUTE_CHANGED")
        with self._lock, self._db:
            revision = self._route_revision(agent_id)
            if revision != expected_route_revision:
                raise AgentConnectionDenied("CONNECTION_ROUTE_CHANGED")
            current = self._current(agent_id)
            generation = 0 if current is None else current[3]
            if generation != expected_generation:
                raise AgentConnectionDenied("CONNECTION_GENERATION_CHANGED")
            try:
                self._db.execute("""INSERT INTO ae_agent_connection_grants
                    (owner_id,project_id,agent_id,provider,subject_digest,
                     route_revision,generation,enabled) VALUES(?,?,?,?,?,?,?,1)
                    ON CONFLICT(owner_id,project_id,agent_id) DO UPDATE SET
                      provider=excluded.provider, subject_digest=excluded.subject_digest,
                      route_revision=excluded.route_revision,
                      generation=excluded.generation, enabled=1""",
                    (*self._scope(), agent_id, provider, digest, revision, generation + 1))
            except sqlite3.IntegrityError:
                raise AgentConnectionDenied("CONNECTION_SUBJECT_ALREADY_BOUND") from None
            return AgentConnectionGrant(agent_id, revision, generation + 1, True)

    def revoke(self, *, agent_id, expected_generation):
        """Trusted host CAS revocation. Keep the reserved subject."""
        agent_id = self._agent(agent_id)
        self._check_generation(expected_generation)
        with self._lock, self._db:
            row = self._current(agent_id)
            if row is None or row[3] != expected_generation:
                raise AgentConnectionDenied("CONNECTION_GENERATION_CHANGED")
            self._db.execute("""UPDATE ae_agent_connection_grants
                SET enabled=0,generation=generation+1
                WHERE owner_id=? AND project_id=? AND agent_id=?""",
                (*self._scope(), agent_id))
            return AgentConnectionGrant(agent_id, row[2], row[3] + 1, False)

    def invoke(self, identity, operation, /, *, claimed_agent_id=None):
        """Select a fresh MessagePrincipal and execute a synchronous operation.

        No public registration/authority selector. The claimed role (if supplied
        for legacy schemas) may only narrow the verified role, never select it.
        Do not cache or return the principal to an untrusted caller. Caller
        supplies a trusted synchronous operation, not client executable code.
        """
        provider, digest = self._subject(identity)
        if not callable(operation):
            raise AgentConnectionDenied("CONNECTION_OPERATION_REQUIRED")
        with self._lock:
            row = self._db.execute("""SELECT agent_id,route_revision,enabled
                FROM ae_agent_connection_grants WHERE owner_id=? AND project_id=?
                  AND provider=? AND subject_digest=?""",
                (*self._scope(), provider, digest)).fetchone()
            if row is None or row[2] != 1:
                raise AgentConnectionDenied("CONNECTION_GRANT_DENIED")
            agent_id = self._agent(row[0])
            if claimed_agent_id is not None and (
                    type(claimed_agent_id) is not str or claimed_agent_id != agent_id):
                raise AgentConnectionDenied("CONNECTION_AGENT_DENIED")
            if self._route_revision(agent_id) != row[1]:
                raise AgentConnectionDenied("CONNECTION_ROUTE_CHANGED")
            principal = MessagePrincipal(*self._scope(), agent_id, self._peers[agent_id])
            return operation(principal)
