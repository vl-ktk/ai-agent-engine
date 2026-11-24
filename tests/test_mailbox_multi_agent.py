"""Portable multi-agent roster and real ASGI router tests (no provider access)."""
import hashlib
import importlib.util
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from ai_agent_engine.mailbox_http_binding import (
    CredentialMailboxASGI, _validated_tokens, validated_mailbox_agents,
    create_authenticated_mailbox_http,
)
from ai_agent_engine.agent_message_binding import host_agent_peers


def token(agent):
    return hashlib.sha256(('synthetic:' + agent).encode()).hexdigest()


class MultiAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_arbitrary_roster_and_peer_scope(self):
        agents = frozenset({'orchestrator', 'project.lead', 'qa:17', 'worker-200'})
        self.assertEqual(set(_validated_tokens({a: token(a) for a in agents})), agents)
        peers = host_agent_peers({a: agents - {a} for a in agents})
        for a in agents:
            self.assertEqual(peers[a], agents - {a})
            self.assertNotIn('unregistered', peers[a])
        self.assertEqual(host_agent_peers({'solo': frozenset()}), {'solo': frozenset()})

    async def test_128_credentials_route_to_own_app(self):
        agents = [f'agent-{i}' for i in range(128)]
        selected = []
        def app(a):
            async def handle(scope, receive, send):
                selected.append(a)
                await send({'type':'http.response.start','status':204,'headers':[]})
            return handle
        router = CredentialMailboxASGI({a: app(a) for a in agents},
            {a: token(a) for a in agents}, app('lifespan'))
        async def request(value):
            events = []
            async def send(e): events.append(e)
            await router({'type':'http','headers':[(b'authorization',b'Bearer '+value.encode()),
                (b'x-agent-id',b'agent-0')],'path':'/agent-0','query_string':b'agent=agent-0'},None,send)
            return events[0]['status']
        for a in agents:
            self.assertEqual(await request(token(a)),204)
            self.assertEqual(selected[-1],a)
        self.assertEqual(await request(token('unregistered')),401)
        self.assertEqual(selected,agents)
        self.assertNotIn(token(agents[0]),repr(router.__dict__))

    async def test_roster_validation(self):
        for roster in (frozenset(), ['agent'], frozenset({'bad agent'}), frozenset({'/x'}), frozenset({1})):
            with self.assertRaises(ValueError): validated_mailbox_agents(roster)
        for tokens in ({}, {'bad agent':token('a')}, {'a':token('a'),'b':token('a')}, {'a':'short'}):
            with self.assertRaises(ValueError): _validated_tokens(tokens)

    @unittest.skipUnless(importlib.util.find_spec("starlette") is not None, "optional Starlette runtime")
    async def test_factory_passes_same_trusted_roster_and_runtime(self):
        from starlette.applications import Starlette
        from contextlib import asynccontextmanager
        runtime = object()
        agents = frozenset({'lead','qa-1','worker-3'})
        peers = {'lead': frozenset({'qa-1','worker-3'}),
                 'qa-1': frozenset({'lead'}), 'worker-3': frozenset({'lead'})}
        calls, lifetime = [], []
        stub = ModuleType('ai_agent_engine.browser_runtime')
        def create(r, *, bound_agent_id=None, agent_peers=None):
            calls.append((r,bound_agent_id,agent_peers))
            @asynccontextmanager
            async def lifespan(app):
                lifetime.append(('start',bound_agent_id))
                yield
                lifetime.append(('end',bound_agent_id))
            return SimpleNamespace(streamable_http_app=lambda **kw: Starlette(lifespan=lifespan))
        stub.create_owner_runtime_mcp = create
        with patch.dict('sys.modules', {'ai_agent_engine.browser_runtime':stub}):
            router = create_authenticated_mailbox_http(runtime,mailbox_tokens={a:token(a) for a in agents},
                agent_peers=peers, owner_token=token('owner'))
        self.assertEqual({a for _,a,_ in calls},agents | {None})
        self.assertTrue(all(r is runtime and graph == (None if a is None else peers) for r,a,graph in calls))
        async with router._lifespan.router.lifespan_context(router._lifespan):
            self.assertEqual({a for state,a in lifetime if state=='start'},agents | {None})
        self.assertEqual({a for state,a in lifetime if state=='end'},agents | {None})

    async def test_apps_must_match_roster(self):
        async def app(*args): pass
        with self.assertRaises(ValueError):
            CredentialMailboxASGI({'a':app}, {'a':token('a'),'b':token('b')}, app)
