"""Trusted, provider-neutral agent peer configuration, separate from credentials."""
from .agent_message_bus import MessagePrincipal, MailboxError


def host_agent_peers(value=None):
    # Compatibility only, not a maximum number or a required naming scheme.
    if value is None:
        value = {'gpt1': frozenset({'gpt2'}), 'gpt2': frozenset({'gpt1'})}
    if type(value) is not dict or not value:
        raise ValueError('TRUSTED_AGENT_PEERS_REQUIRED')
    result = {}
    try:
        for agent, peers in value.items():
            checked = MessagePrincipal('host', 'project', agent, peers)
            result[agent] = checked.allowed_peers
        if any(not peers <= result.keys() for peers in result.values()):
            raise ValueError('unknown peer')
    except (MailboxError, TypeError, ValueError):
        raise ValueError('TRUSTED_AGENT_PEERS_REQUIRED') from None
    return result


def parse_host_agent_peers(value):
    """Convert an explicit private JSON peer graph; never infer all-to-all grants."""
    if (type(value) is not dict or not value or any(type(p) is not list or
            any(type(a) is not str for a in p) or len(set(p)) != len(p)
            for p in value.values())):
        raise ValueError('TRUSTED_AGENT_PEERS_REQUIRED')
    return host_agent_peers({a: frozenset(peers) for a, peers in value.items()})
