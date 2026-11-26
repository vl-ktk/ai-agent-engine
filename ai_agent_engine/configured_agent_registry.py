"""Durable logical registration from the trusted host's configured roster.

The configured peer graph remains the only authority. Registry history is
not a permission source, connection identity or credential. No model-facing
enrollment, chat creation, token issuance or transport activation.
"""
from .agent_message_binding import host_agent_peers
from .agent_message_bus import MessagePrincipal
from .task_capabilities import TaskCapabilityStore, CapabilityDenied


class ConfiguredAgentRegistry:
    def __init__(self, store, peers):
        if type(store) is not TaskCapabilityStore:
            raise CapabilityDenied("TRUSTED_AGENT_REGISTRY_REQUIRED")
        self._store = store
        self._peers = host_agent_peers(peers)
        with store._transaction():
            store._db.execute("""CREATE TABLE IF NOT EXISTS ae_logical_agent_registry (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                agent_id TEXT NOT NULL, first_registered_at REAL NOT NULL,
                PRIMARY KEY(owner_id,project_id,agent_id))""")
            for agent in sorted(self._peers):
                store._db.execute("""INSERT OR IGNORE INTO ae_logical_agent_registry
                    VALUES(?,?,?,?)""", (*store._scope,agent,store._now()))

    def principal(self, agent_id):
        """Only a currently configured logical ID can acquire a principal.

        An old registration row alone never enables an agent. In particular
        the registry does not authenticate the source of a chat/tool call.
        """
        if type(agent_id) is not str or agent_id not in self._peers:
            raise CapabilityDenied("LOGICAL_AGENT_NOT_CONFIGURED")
        store = self._store
        with store._transaction():
            row = store._db.execute("""SELECT agent_id FROM ae_logical_agent_registry
                WHERE owner_id=? AND project_id=? AND agent_id=?""",
                (*store._scope,agent_id)).fetchone()
            if row is None:
                raise CapabilityDenied("LOGICAL_AGENT_REGISTRATION_MISSING")
        return MessagePrincipal(*store._scope, agent_id, self._peers[agent_id])

    def principals(self):
        return {agent:self.principal(agent) for agent in sorted(self._peers)}
