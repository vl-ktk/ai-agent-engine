"""Offline SQLite routing; no browser or provider activity."""
from dataclasses import replace
import sqlite3
from threading import RLock
import unittest
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.chatgpt_web_routes import (
    BrowserChatObservation, ChatGPTProjectRouteRegistry,
)
from ai_agent_engine.chatgpt_web_send_routing import (
    SendRouteResolver, SendRoutingHold,
)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.lock = RLock()
        self.now = 1000.0
        self.bus = AgentMessageBus(self.db, self.lock, owner_id='owner',
                                   project_id='project', clock=lambda: self.now)
        self.agents = frozenset({'alpha', 'beta', 'reviewer', 'unbound'})
        self.routes = self.registry()
        for n, agent in enumerate(('alpha', 'beta', 'reviewer'), 1):
            self.bind(self.routes, agent, n)
        self.resolver = SendRouteResolver(self.bus, self.routes)
        self.serial = 0

    def registry(self, *, owner='owner', project='project', lock=None, db=None):
        return ChatGPTProjectRouteRegistry(
            db if db is not None else self.db,
            lock if lock is not None else self.lock,
            owner_id=owner, project_id=project, chatgpt_project_id='g-p-fixture',
            allowed_agents=self.agents, clock=lambda: self.now)

    @staticmethod
    def observation(routes, agent, n):
        cid = str(UUID(int=n))
        return BrowserChatObservation(routes.owner_id, routes.project_id, agent,
                                      routes.chatgpt_project_id, cid,
                                      f'https://chatgpt.com/c/{cid}', True)

    def bind(self, routes, agent, n):
        return routes.bind_initial(agent_id=agent,
                                   observation=self.observation(routes, agent, n))

    def post(self, source='alpha', dest='beta', *, bus=None, reply=None, ttl=60):
        bus = bus or self.bus
        self.serial += 1
        principal = MessagePrincipal(bus.owner_id, bus.project_id, source,
                                     frozenset({dest}))
        return bus.post(principal, recipient_id=dest, kind='result' if reply else 'task',
                        body='private synthetic body', request_id=f'request_{self.serial:08}',
                        in_reply_to=reply, ttl_seconds=ttl)['message_id']

    def resolve(self, mid):
        return self.resolver.resolve(mid, attempt_sha256='a' * 64)

    def test_all_directions_three_agents(self):
        for sender in ('alpha', 'beta', 'reviewer'):
            for recipient in ('alpha', 'beta', 'reviewer'):
                if sender == recipient:
                    continue
                with self.subTest(sender=sender, recipient=recipient):
                    mid = self.post(sender, recipient)
                    route = self.routes.active(agent_id=recipient)
                    delivery = self.resolve(mid)
                    self.assertEqual(delivery.sender_id, sender)
                    self.assertEqual(delivery.request.pin.recipient_id, recipient)
                    self.assertEqual(delivery.request.pin.conversation_id, route.conversation_id)
                    self.assertEqual(delivery.direct_url, route.direct_url)
                    self.assertEqual(delivery.request.pin.message_id, mid)
                    self.assertEqual(delivery.request.pin.correlation_id, mid)

    def test_reverse_result_keeps_correlation(self):
        original = self.post('alpha', 'reviewer')
        reply = self.post('reviewer', 'alpha', reply=original)
        delivery = self.resolve(reply)
        self.assertEqual(delivery.request.pin.correlation_id, original)
        self.assertEqual(delivery.request.pin.message_id, reply)
        self.assertEqual(delivery.request.pin.recipient_id, 'alpha')

    def test_foreign_project_and_owner_are_not_visible(self):
        for owner, project in [('owner', 'other'), ('other', 'project')]:
            bus = AgentMessageBus(self.db, self.lock, owner_id=owner,
                                  project_id=project, clock=lambda: self.now)
            mid = self.post(bus=bus)
            with self.assertRaisesRegex(SendRoutingHold, 'MESSAGE_NOT_DELIVERABLE'):
                self.resolve(mid)

    def test_unknown_or_unbound_either_agent(self):
        for sender, recipient in [('alpha', 'unknown'), ('unknown', 'beta'),
                                  ('alpha', 'unbound'), ('unbound', 'beta')]:
            with self.subTest(sender=sender, recipient=recipient):
                with self.assertRaisesRegex(SendRoutingHold, 'AGENT_ROUTE_UNAVAILABLE'):
                    self.resolve(self.post(sender, recipient))

    def test_mismatched_writer_and_scope_rejected(self):
        other_db = sqlite3.connect(':memory:')
        self.addCleanup(other_db.close)
        for registry in (self.registry(project='other'), self.registry(owner='other'),
                         self.registry(lock=RLock()), self.registry(db=other_db)):
            with self.assertRaisesRegex(SendRoutingHold, 'TRUSTED_SINGLE_WRITER_REQUIRED'):
                SendRouteResolver(self.bus, registry)

    def test_expired_and_acked_messages_not_routed(self):
        expired = self.post()
        self.now += 61
        with self.assertRaisesRegex(SendRoutingHold, 'MESSAGE_NOT_DELIVERABLE'):
            self.resolve(expired)
        acked = self.post()
        self.bus.ack(MessagePrincipal('owner', 'project', 'beta', frozenset({'alpha'})),
                     message_id=acked)
        with self.assertRaisesRegex(SendRoutingHold, 'MESSAGE_NOT_DELIVERABLE'):
            self.resolve(acked)

    def test_rotation_invalidates_previous_snapshot(self):
        mid = self.post()
        old = self.resolve(mid)
        route = self.routes.active(agent_id='beta')
        self.routes.rotate(agent_id='beta', observation=self.observation(self.routes, 'beta', 10),
                           expected_conversation_id=route.conversation_id,
                           expected_revision=route.revision, rotation_key='rotate_test_1')
        with self.assertRaisesRegex(SendRoutingHold, 'ROUTE_OR_MESSAGE_CHANGED'):
            self.resolver.revalidate(old)
        new = self.resolve(mid)
        self.assertEqual(new.request.pin.route_revision, 2)
        self.assertNotEqual(new.direct_url, old.direct_url)

    def test_revalidation_and_corrupted_route(self):
        mid = self.post()
        delivery = self.resolve(mid)
        self.assertEqual(self.resolver.revalidate(delivery), delivery)
        with self.assertRaisesRegex(SendRoutingHold, 'ROUTE_OR_MESSAGE_CHANGED'):
            self.resolver.revalidate(replace(delivery, direct_url='https://example.invalid'))
        self.db.execute("UPDATE ae_chatgpt_routes SET direct_url='https://example.invalid' WHERE agent_id='beta'")
        with self.assertRaisesRegex(SendRoutingHold, 'AGENT_ROUTE_UNAVAILABLE'):
            self.resolve(mid)

    def test_resolution_is_read_only_and_private(self):
        mid = self.post()
        writes = self.db.total_changes
        delivery = self.resolve(mid)
        self.assertEqual(self.db.total_changes, writes)
        self.assertNotIn(delivery.direct_url, repr(delivery))
        self.assertNotIn(delivery.request.body, repr(delivery))
        self.assertEqual(self.resolver.revalidate(delivery), delivery)
        self.assertEqual(self.db.total_changes, writes)

    def test_changed_body_invalidates_snapshot(self):
        mid = self.post()
        delivery = self.resolve(mid)
        self.db.execute("UPDATE ae_agent_messages SET body=? WHERE message_id=?",
                        ("changed synthetic body", mid))
        with self.assertRaisesRegex(SendRoutingHold, 'ROUTE_OR_MESSAGE_CHANGED'):
            self.resolver.revalidate(delivery)
        with self.assertRaisesRegex(SendRoutingHold, 'INVALID_RESOLVED_SEND'):
            self.resolver.revalidate(replace(delivery, request=None))

    def test_invalid_message_and_attempt(self):
        for message, attempt in [('bad', 'a' * 64), (self.post(), 'bad')]:
            with self.assertRaisesRegex(SendRoutingHold, 'INVALID_ROUTING_REQUEST'):
                self.resolver.resolve(message, attempt_sha256=attempt)
        with self.assertRaisesRegex(SendRoutingHold, 'MESSAGE_NOT_DELIVERABLE'):
            self.resolve('msg_' + 'f' * 32)


if __name__ == '__main__':
    unittest.main()
