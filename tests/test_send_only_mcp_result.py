"""Offline result/error handler tests using the existing SQLite/MCP fixture."""
import unittest
from contextlib import closing
import sqlite3
import test_send_only_mcp_ack as ack_fixture
from test_send_only_mcp_ack import ToolError
from ai_agent_engine.chatgpt_web_send_only import SendStatus


class ResultTests(unittest.TestCase):
    setUp = ack_fixture.AckTests.setUp
    connect = ack_fixture.AckTests.connect
    server = ack_fixture.AckTests.server
    post = ack_fixture.AckTests.post
    ack = ack_fixture.AckTests.ack

    def task(self, **kwargs):
        mid = self.post(**kwargs)
        self.ack(mid)
        return mid

    def result(self, mid, *, corr=None, kind='result', body='synthetic output',
               key='result_0001', agent='beta', recipient='alpha', server=None):
        return (server or self.server(agent)).call('message_send', agent_id=agent,
            recipient_id=recipient, body=body, request_id=key, kind=kind,
            in_reply_to=mid, correlation_id=mid if corr is None else corr)

    def test_durable_result_queued_before_delivery(self):
        mid = self.task(outcome=SendStatus.SUBMITTED)
        out = self.result(mid)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute('SELECT kind,body,correlation_id,in_reply_to,acked_at FROM ae_agent_messages WHERE message_id=?', (out['message_id'],)).fetchone()
        self.assertEqual(row, ('result','synthetic output',mid,mid,None))
        self.assertIsNone(self.journal.entry(out['message_id']))
        self.assertEqual(self.server('alpha').call('message_status',agent_id='alpha',message_id=mid)['status'],'ACKED')

    def test_error_terminal_result(self):
        mid = self.task()
        out = self.result(mid,kind='error')
        incoming = self.server('alpha').call('message_receive',agent_id='alpha')['messages'][0]
        self.assertEqual((incoming['kind'],incoming['message_id']),('error',out['message_id']))
        with self.assertRaisesRegex(ToolError,'TERMINAL_RESULT_ALREADY_EXISTS'):
            self.result(mid,kind='result',key='result_0002')

    def test_replay_after_reopen(self):
        mid = self.task()
        out = self.result(mid)
        self.db.close()
        self.connect()
        retry = self.result(mid)
        self.assertEqual(retry['message_id'],out['message_id'])
        self.assertEqual(retry['status'],'ALREADY_RECORDED')
        self.assertEqual(len(self.server('alpha').call('message_list',agent_id='alpha')['messages']),1)

    def test_conflicting_payload_or_key(self):
        mid = self.task()
        self.result(mid)
        for kw in ({'body':'different'},{'key':'result_0002'}):
            with self.assertRaisesRegex(ToolError,'TERMINAL_RESULT_ALREADY_EXISTS'):
                self.result(mid,**kw)

    def test_identity_and_correlation(self):
        mid = self.task()
        for kw,err in (({'corr':'msg_'+'f'*32},'RESULT_SCOPE_MISMATCH'),
                       ({'agent':'gamma'},'RESULT_SCOPE_MISMATCH'),
                       ({'recipient':'gamma'},'RESULT_SCOPE_MISMATCH'),
                       ({'server':self.server()},'BOUND_AGENT_REQUIRED')):
            with self.assertRaisesRegex(ToolError,err):
                self.result(mid,**kw)

    def test_uncorrelated_legacy_bypass_rejected(self):
        mid = self.task()
        with self.assertRaisesRegex(ToolError,'CORRELATED_RESULT_REQUIRED'):
            self.server().call('message_send',agent_id='beta',recipient_id='alpha',body='bypass',request_id='result_0001',kind='result',in_reply_to=mid)

    def test_requires_existing_intent_and_ack(self):
        for mid,err in ((self.post(claim=False),'SEND_INTENT_NOT_FOUND'),
                        (self.post(),'RESULT_REQUIRES_ACK'),
                        (self.post(outcome=SendStatus.NOT_SENT),'RESULT_REQUIRES_ACK')):
            with self.assertRaisesRegex(ToolError,err):
                self.result(mid)

    def test_expired_new_result_and_replay(self):
        mid = self.task()
        with self.db:
            self.db.execute('UPDATE ae_agent_messages SET expires_at=0 WHERE message_id=?',(mid,))
        with self.assertRaisesRegex(ToolError,'MESSAGE_EXPIRED'):
            self.result(mid)
        mid = self.task()
        first = self.result(mid)
        with self.db:
            self.db.execute('UPDATE ae_agent_messages SET expires_at=0 WHERE message_id=?',(mid,))
        self.assertEqual(self.result(mid)['message_id'],first['message_id'])

    def test_legacy_result_kept_but_not_adopted_as_callback(self):
        mid = self.post(claim=False)
        self.server().call('message_send',agent_id='beta',recipient_id='alpha',body='synthetic output',request_id='result_0001',kind='result',in_reply_to=mid)
        self.journal.claim(self.resolver.resolve(mid,attempt_sha256='a'*64))
        self.ack(mid)
        with self.assertRaisesRegex(ToolError,'TERMINAL_RESULT_ALREADY_EXISTS'):
            self.result(mid)

    def test_result_cannot_spawn_terminal_reply(self):
        mid = self.task()
        result = self.result(mid)['message_id']
        self.journal.claim(self.resolver.resolve(result,attempt_sha256='a'*64))
        self.ack(result,corr=mid,agent='alpha')
        with self.assertRaisesRegex(ToolError,'RESULT_SCOPE_MISMATCH'):
            self.result(result,corr=mid,agent='alpha',recipient='beta',key='result_0002')

    def test_fault_before_commit_rolls_back(self):
        mid = self.task()
        with self.db:
            self.db.execute("CREATE TRIGGER fail_result BEFORE INSERT ON ae_agent_messages WHEN NEW.kind='result' BEGIN SELECT RAISE(ABORT,'synthetic fault'); END")
        with self.assertRaisesRegex(ToolError,'MESSAGE_SERVICE_UNAVAILABLE'):
            self.result(mid)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages WHERE in_reply_to=?',(mid,)).fetchone()[0],0)
        with self.db:
            self.db.execute('DROP TRIGGER fail_result')
        self.assertEqual(self.result(mid)['status'],'QUEUED')

    def test_non_durable_writer_denied(self):
        mid = self.task()
        self.db.execute('PRAGMA synchronous=OFF')
        with self.assertRaisesRegex(ToolError,'DURABLE_WRITER_REQUIRED'):
            self.result(mid)


if __name__ == '__main__':
    unittest.main()
