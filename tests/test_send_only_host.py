"""Integrated offline send-only loop with a real disposable Chromium fixture."""
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
import unittest
from dataclasses import replace
from types import ModuleType
from unittest.mock import patch
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry
from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost, SendHostHold
from ai_agent_engine.chatgpt_web_send_fixture import FIXTURE_PREFIX, FixtureChromiumSendPort
import test_send_only_mcp_ack as ack_fixture
from test_send_only_mcp_ack import Server, ToolError
import test_chatgpt_web_send_fixture as browser_fixture
from test_chatgpt_web_send_fixture import HTML, ObservedPage


@unittest.skipUnless(os.environ.get('AE_SEND_ONLY_CHROMIUM') == '1', 'opt-in Chromium')
class HostTests(unittest.TestCase):
    setUpClass = classmethod(browser_fixture.ChromiumSendFixtureTests.setUpClass.__func__)

    def setUp(self):
        ack_fixture.AckTests.setUp(self)
        self.context = self.browser.new_context(service_workers='block')
        self.addCleanup(self.context.close)
        self.network = []
        def deny(route):
            self.network.append(route.request.url)
            route.abort()
        self.context.route('**/*', deny)
        self.pages = {}
        self.observed = []
        for i, agent in enumerate(('alpha','beta','gamma'),1):
            page = self.context.new_page()
            page.goto(FIXTURE_PREFIX + str(UUID(int=i)))
            page.set_content(HTML)
            self.pages[agent] = page
        self.host = SendOnlyHost(self.bus,self.routes,self.roles,self.factory)

    def connect(self):
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.addCleanup(self.db.close)
        lock = RLock()
        self.bus = AgentMessageBus(self.db,lock,owner_id='owner',project_id='project')
        self.routes = ChatGPTProjectRouteRegistry(self.db,lock,owner_id='owner',project_id='project',
            chatgpt_project_id='g-p-fixture',allowed_agents=frozenset({'alpha','beta','gamma'}))

    def tearDown(self):
        self.assertEqual(self.network, [])
        for observed in self.observed:
            self.assertTrue(set(observed.selectors) <= {'textarea#prompt-textarea','button[data-testid="send-button"]'})

    def factory(self, delivery):
        page = ObservedPage(self.pages[delivery.request.pin.recipient_id])
        self.observed.append(page)
        return FixtureChromiumSendPort(page,delivery.request.pin)

    def server(self, agent):
        class ThreadedServer(Server):
            def call(self, name, **kwargs):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(super().call,name,**kwargs).result()
        s = ThreadedServer()
        fake = ModuleType('mcp.server.mcpserver.exceptions')
        fake.ToolError = ToolError
        with patch.dict('sys.modules', {'mcp.server.mcpserver.exceptions':fake}):
            self.host.bind_tools(s,self.roles[agent])
        return s

    def submit(self, body='synthetic task', sender='alpha', recipient='beta', key='task_0001'):
        return self.server(sender).call('message_send',agent_id=sender,recipient_id=recipient,
            kind='task',body=body,request_id=key)['message_id']

    def sent(self, agent):
        # Read ONLY synthetic input-event log, never assistant content.
        return [json.loads(s) for s in self.pages[agent].evaluate('window.sends')]

    def receive_ack(self, agent, envelope):
        return self.server(agent).call('message_ack',agent_id=agent,
            message_id=envelope['message_id'],correlation_id=envelope['correlation_id'])

    def cycle(self, sender, recipient, kind='result'):
        mid = self.submit(sender=sender,recipient=recipient)
        self.assertEqual(self.host.deliver_task(mid,attempt_sha256='a'*64).state,'SUBMITTED')
        task, = self.sent(recipient)
        self.assertEqual((task['message_id'],task['correlation_id'],task['sender_id'],task['recipient_id'],task['body']),
                         (mid,mid,sender,recipient,'synthetic task'))
        self.assertEqual(self.receive_ack(recipient,task)['status'],'ACKED')
        out = self.server(recipient).call('message_send',agent_id=recipient,recipient_id=sender,
            kind=kind,body='synthetic result',request_id='result_0001',in_reply_to=task['message_id'],correlation_id=task['correlation_id'])
        self.assertEqual(self.host.deliver_result(mid,attempt_sha256='b'*64).state,'AWAITING_ACK')
        result, = self.sent(sender)
        self.assertEqual((result['message_id'],result['in_reply_to'],result['correlation_id'],result['kind'],result['body']),
                         (out['message_id'],mid,mid,kind,'synthetic result'))
        self.assertEqual(self.receive_ack(sender,result)['status'],'ACKED')
        self.assertEqual(self.host.deliver_result(mid,attempt_sha256='c'*64).state,'COMPLETE')
        self.host.deliver_task(mid,attempt_sha256='d'*64)
        self.assertEqual(len(self.sent(sender)),1)
        self.assertEqual(len(self.sent(recipient)),1)
        self.assertEqual(self.sent('gamma'),[])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],2)

    def test_forward_and_return(self):
        self.cycle('alpha','beta')

    def test_reverse_and_error(self):
        self.cycle('beta','alpha','error')

    def test_large_body_reference_and_exact_fetch(self):
        for i in range(51):
            self.submit('older',key=f'older_{i:04}')
        body = 'я'*8192
        mid = self.submit(body)
        self.host.deliver_task(mid,attempt_sha256='a'*64)
        envelope, = self.sent('beta')
        self.assertTrue(envelope['body_in_mcp'])
        self.assertIsNone(envelope['body'])
        inbox = self.server('beta').call('message_receive',agent_id='beta',message_id=mid)['messages']
        self.assertEqual(len(inbox),1)
        self.assertEqual(inbox[0]['body'],body)
        self.assertEqual(self.server('gamma').call('message_receive',agent_id='gamma',message_id=mid)['messages'],[])
        self.receive_ack('beta',envelope)

    def test_wrong_role_binding_and_draft(self):
        with self.assertRaises(SendHostHold):
            self.host.bind_tools(Server(),replace(self.roles['beta'],project_id='other'))
        with self.assertRaisesRegex(ToolError,'MESSAGE_ROLE_DENIED'):
            self.server('alpha').call('message_receive',agent_id='beta')
        self.pages['beta'].locator('textarea').fill('existing draft')
        mid = self.submit()
        self.assertEqual(self.host.deliver_task(mid,attempt_sha256='a'*64).state,'NOT_SENT')
        self.assertEqual(self.pages['beta'].locator('textarea').input_value(),'existing draft')
        self.assertEqual(self.sent('beta'),[])

    def test_unapproved_peer_pair(self):
        roles = dict(self.roles)
        roles['beta'] = replace(roles['beta'],allowed_peers=frozenset({'gamma'}))
        self.host = SendOnlyHost(self.bus,self.routes,roles,self.factory)
        mid = self.submit()
        with self.assertRaisesRegex(SendHostHold,'AGENT_PAIR_DENIED'):
            self.host.deliver_task(mid,attempt_sha256='a'*64)
        self.assertIsNone(self.host.journal.entry(mid))
        self.assertEqual(self.sent('beta'),[])


if __name__ == '__main__':
    unittest.main()
