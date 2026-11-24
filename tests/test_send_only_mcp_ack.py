"""Offline MCP handler registration and durable correlated ACK tests.

A fake decorator server and ToolError stand-in test the handlers without the
optional MCP SDK. They do not prove HTTP authentication or live chat identity.
"""
import asyncio
from contextlib import ExitStack
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import ModuleType
import unittest
from unittest.mock import patch
from uuid import UUID

from ai_agent_engine.agent_message_bus import MessagePrincipal, MailboxError
from ai_agent_engine.agent_message_mcp import register_message_tools
from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation
from ai_agent_engine.chatgpt_web_send_only import SendReceipt, SendStatus
from test_chatgpt_web_send_journal import open_host


class ToolError(Exception):
    pass


class Server:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def add(fn):
            self.tools[fn.__name__] = fn
            return fn
        return add

    def call(self, name, **kwargs):
        return asyncio.run(self.tools[name](**kwargs))


class AckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'task.sqlite'
        self.connect()
        for i, agent in enumerate(('alpha','beta','gamma'),1):
            cid = str(UUID(int=i))
            self.routes.bind_initial(agent_id=agent, observation=BrowserChatObservation(
                'owner','project',agent,'g-p-fixture',cid,f'https://chatgpt.com/c/{cid}',True))
        self.roles = {a: MessagePrincipal('owner','project',a,frozenset({'alpha','beta','gamma'}-{a}))
                      for a in ('alpha','beta','gamma')}
        self.serial = 0

    def connect(self):
        self.db,self.bus,self.routes,self.resolver,self.journal = open_host(self.path)
        self.addCleanup(self.db.close)

    def server(self, agent=None, principal=None):
        server = Server()
        fake = ModuleType('mcp.server.mcpserver.exceptions')
        fake.ToolError = ToolError
        roles = self.roles if agent is None else {agent: principal or self.roles[agent]}
        with patch.dict(sys.modules, {'mcp.server.mcpserver.exceptions':fake}):
            register_message_tools(server,self.bus,roles,bound_agent_id=agent)
        return server

    def post(self, *, claim=True, outcome=None, source='alpha', dest='beta', reply=None):
        self.serial += 1
        mid = self.server(source).call('message_send',agent_id=source,recipient_id=dest,
            body='synthetic',request_id=f'request_{self.serial:08}',kind='task',in_reply_to=reply)['message_id']
        if claim:
            delivery = self.resolver.resolve(mid,attempt_sha256=f'{self.serial:064x}')
            self.journal.claim(delivery)
            if outcome is not None:
                self.journal.record(delivery,SendReceipt(delivery.request.pin,outcome))
        return mid

    def ack(self, mid, corr=None, agent='beta', server=None):
        return (server or self.server(agent)).call('message_ack',agent_id=agent,
            message_id=mid,correlation_id=mid if corr is None else corr)

    def test_bound_ack_and_status(self):
        mid = self.post(outcome=SendStatus.SUBMITTED)
        incoming = self.server('beta').call('message_receive',agent_id='beta')['messages'][0]
        self.assertEqual(incoming['correlation_id'],mid)
        self.assertEqual(self.ack(mid),{'message_id':mid,'status':'ACKED','correlation_id':mid})
        status = self.server('alpha').call('message_status',agent_id='alpha',message_id=mid)
        self.assertEqual(status['status'],'ACKED')
        self.assertFalse(status['provider_ack'])
        self.assertEqual(self.server('beta').call('message_list',agent_id='beta'),{'messages':[]})
        self.assertEqual(self.journal.entry(mid).status,'SUBMITTED')

    def test_shared_connector_cannot_ack_journal(self):
        mid = self.post()
        with self.assertRaisesRegex(ToolError,'BOUND_AGENT_REQUIRED'):
            self.ack(mid,server=self.server())
        with self.assertRaisesRegex(ToolError,'CORRELATED_ACK_REQUIRED'):
            self.server().call('message_ack',agent_id='beta',message_id=mid)
        with self.assertRaisesRegex(MailboxError,'CORRELATED_ACK_REQUIRED'):
            self.bus.ack(self.roles['beta'],message_id=mid)

    def test_wrong_agent_and_wrong_role(self):
        mid = self.post()
        with self.assertRaisesRegex(ToolError,'MESSAGE_ROLE_DENIED'):
            self.ack(mid,server=self.server('alpha'))
        with self.assertRaisesRegex(ToolError,'MESSAGE_NOT_FOUND'):
            self.ack(mid,agent='gamma')

    def test_wrong_correlation_and_missing(self):
        mid = self.post()
        with self.assertRaisesRegex(ToolError,'ACK_SCOPE_MISMATCH'):
            self.ack(mid,'msg_'+'f'*32)
        with self.assertRaisesRegex(ToolError,'CORRELATED_ACK_REQUIRED'):
            self.server('beta').call('message_ack',agent_id='beta',message_id=mid)
        self.assertEqual(self.ack(mid)['status'],'ACKED')

    def test_replay_after_restart(self):
        mid = self.post()
        self.ack(mid)
        first = self.db.execute('SELECT acked_at FROM ae_agent_messages WHERE message_id=?',(mid,)).fetchone()[0]
        self.db.close()
        self.connect()
        self.assertEqual(self.ack(mid)['status'],'ALREADY_ACKED')
        self.assertEqual(self.db.execute('SELECT acked_at FROM ae_agent_messages WHERE message_id=?',(mid,)).fetchone()[0],first)
        with self.assertRaisesRegex(ToolError,'ACK_SCOPE_MISMATCH'):
            self.ack(mid,'msg_'+'f'*32)

    def test_no_intent_or_not_sent(self):
        for mid, error in ((self.post(claim=False),'SEND_INTENT_NOT_FOUND'),
                           (self.post(outcome=SendStatus.NOT_SENT),'SEND_NOT_ACKNOWLEDGEABLE')):
            with self.assertRaisesRegex(ToolError,error):
                self.ack(mid)

    def test_other_project_and_peer_denied(self):
        mid = self.post()
        for principal, error in ((MessagePrincipal('owner','other','beta',frozenset({'alpha'})),'SCOPE_DENIED'),
                                 (MessagePrincipal('owner','project','beta',frozenset({'gamma'})),'ACK_SCOPE_MISMATCH')):
            with self.assertRaisesRegex(ToolError,error):
                self.ack(mid,server=self.server('beta',principal))

    def test_legacy_mailbox_unchanged(self):
        mid = self.post(claim=False)
        self.assertEqual(self.server().call('message_ack',agent_id='beta',message_id=mid),
                         {'message_id':mid,'status':'ACKED'})

    def test_reply_correlation_and_reverse_direction(self):
        original = self.post()
        reply = self.post(source='beta',dest='alpha',reply=original)
        with self.assertRaisesRegex(ToolError,'ACK_SCOPE_MISMATCH'):
            self.ack(reply,agent='alpha')
        self.assertEqual(self.ack(reply,corr=original,agent='alpha')['status'],'ACKED')

    def test_expired_message(self):
        mid = self.post()
        with self.db:
            self.db.execute('UPDATE ae_agent_messages SET expires_at=0 WHERE message_id=?',(mid,))
        with self.assertRaisesRegex(ToolError,'MESSAGE_EXPIRED'):
            self.ack(mid)

    def test_multi_role_binding_rejected(self):
        with self.assertRaisesRegex(ValueError,'single-agent binding'):
            register_message_tools(Server(),self.bus,self.roles,bound_agent_id='beta')


if __name__ == '__main__':
    unittest.main()
