"""Offline return delivery: real SQLite, synthetic send-only port and MCP handlers."""
import unittest
import test_send_only_mcp_result as result_fixture
from test_send_only_mcp_ack import ToolError
from ai_agent_engine.chatgpt_web_return_delivery import ReturnDelivery, ReturnDeliveryHold
from ai_agent_engine.chatgpt_web_send_only import SendReceipt, SendStatus
from test_chatgpt_web_send_journal import Port


class ReturnTests(unittest.TestCase):
    setUp = result_fixture.ResultTests.setUp
    connect = result_fixture.ResultTests.connect
    server = result_fixture.ResultTests.server
    post = result_fixture.ResultTests.post
    ack = result_fixture.ResultTests.ack
    task = result_fixture.ResultTests.task
    result = result_fixture.ResultTests.result

    def flow(self):
        return ReturnDelivery(self.resolver,self.journal)

    def deliver(self,mid,port):
        return self.flow().deliver(mid,attempt_sha256='f'*64,port=port)

    def test_return_once_and_final_ack(self):
        mid = self.task()
        rid = self.result(mid)['message_id']
        seen = []
        def effect(request):
            seen.append(request)
            self.assertEqual(request.pin.recipient_id,'alpha')
            self.assertEqual(request.pin.message_id,rid)
            self.assertEqual(request.pin.correlation_id,mid)
            self.assertEqual(request.body,'synthetic output')
            return SendReceipt(request.pin,SendStatus.SUBMITTED)
        port = Port(effect)
        self.assertEqual(self.deliver(mid,port).state,'AWAITING_ACK')
        self.assertEqual(self.deliver(mid,port).state,'AWAITING_ACK')
        self.assertEqual(port.calls,1)
        self.assertEqual(self.ack(rid,corr=mid,agent='alpha')['status'],'ACKED')
        self.assertEqual(self.ack(rid,corr=mid,agent='alpha')['status'],'ALREADY_ACKED')
        self.assertEqual(self.deliver(mid,port).state,'COMPLETE')
        self.assertEqual(port.calls,1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],2)

    def test_no_result_no_effect(self):
        mid = self.task()
        port = Port(lambda r: self.fail('unexpected send'))
        self.assertEqual(self.deliver(mid,port).state,'WAITING_RESULT')
        self.assertEqual(port.calls,0)

    def test_premature_legacy_ack_denied(self):
        mid = self.task()
        rid = self.result(mid)['message_id']
        with self.assertRaisesRegex(ToolError,'SEND_INTENT_NOT_FOUND'):
            self.server().call('message_ack',agent_id='alpha',message_id=rid)
        with self.assertRaisesRegex(ToolError,'SEND_INTENT_NOT_FOUND'):
            self.ack(rid,corr=mid,agent='alpha')
        self.assertEqual(self.flow().status(mid).state,'READY')

    def test_wrong_final_ack(self):
        mid = self.task()
        rid = self.result(mid)['message_id']
        self.deliver(mid,Port(lambda r: SendReceipt(r.pin,SendStatus.SUBMITTED)))
        with self.assertRaisesRegex(ToolError,'ACK_SCOPE_MISMATCH'):
            self.ack(rid,corr=rid,agent='alpha')
        with self.assertRaisesRegex(ToolError,'MESSAGE_NOT_FOUND'):
            self.ack(rid,corr=mid,agent='gamma')
        self.assertEqual(self.flow().status(mid).state,'AWAITING_ACK')

    def test_uncertain_and_restart(self):
        mid = self.task()
        self.result(mid)
        def effect(request):
            raise TimeoutError('unknown')
        self.assertEqual(self.deliver(mid,Port(effect)).state,'UNKNOWN_SEND')
        self.db.close()
        self.connect()
        port = Port(lambda r: self.fail('duplicate'))
        self.assertEqual(self.deliver(mid,port).state,'UNKNOWN_SEND')
        self.assertEqual(port.calls,0)

    def test_error_result_and_not_sent(self):
        mid = self.task()
        rid = self.result(mid,kind='error')['message_id']
        port = Port(lambda r: SendReceipt(r.pin,SendStatus.NOT_SENT))
        self.assertEqual(self.deliver(mid,port).state,'NOT_SENT')
        self.assertEqual(self.deliver(mid,port).state,'NOT_SENT')
        with self.assertRaisesRegex(ToolError,'SEND_NOT_ACKNOWLEDGEABLE'):
            self.ack(rid,corr=mid,agent='alpha')
        self.assertEqual(port.calls,1)

    def test_corrupted_result_denied(self):
        mid = self.task()
        rid = self.result(mid)['message_id']
        with self.db:
            self.db.execute('UPDATE ae_agent_messages SET body=? WHERE message_id=?',('changed',rid))
        port = Port(lambda r: self.fail('unexpected send'))
        with self.assertRaisesRegex(ReturnDeliveryHold,'RESULT_EVIDENCE_MISMATCH'):
            self.deliver(mid,port)
        self.assertEqual(port.calls,0)

    def test_legacy_result_denied(self):
        mid = self.post(claim=False)
        self.server().call('message_send',agent_id='beta',recipient_id='alpha',body='legacy',
                          request_id='legacy_0001',kind='result',in_reply_to=mid)
        self.journal.claim(self.resolver.resolve(mid,attempt_sha256='b'*64))
        self.ack(mid)
        with self.assertRaisesRegex(ReturnDeliveryHold,'RESULT_EVIDENCE_MISMATCH'):
            self.flow().status(mid)

    def test_complete_after_restart(self):
        mid = self.task()
        rid = self.result(mid)['message_id']
        self.deliver(mid,Port(lambda r: SendReceipt(r.pin,SendStatus.SUBMITTED)))
        self.ack(rid,corr=mid,agent='alpha')
        self.db.close()
        self.connect()
        self.assertEqual(self.flow().status(mid).state,'COMPLETE')

    def test_expired_return_not_sent(self):
        mid = self.task()
        self.result(mid)
        self.bus._clock = lambda: 10**12
        port = Port(lambda r: self.fail('unexpected send'))
        self.assertEqual(self.deliver(mid,port).state,'EXPIRED')
        self.assertEqual(port.calls,0)


if __name__ == '__main__':
    unittest.main()
