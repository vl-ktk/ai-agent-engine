"""File-backed restart recovery; synthetic port and trusted MCP handlers only."""
import unittest
import sqlite3
from pathlib import Path
import subprocess
import sys
import os
from contextlib import closing
import test_send_only_mcp_ack as fixture
from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost, SendHostHold
from ai_agent_engine.chatgpt_web_send_recovery import SendRecovery
from ai_agent_engine.chatgpt_web_send_journal import SendJournalHold
from ai_agent_engine.chatgpt_web_send_only import SendReceipt, SendStatus
from test_chatgpt_web_send_journal import Port


class RecoveryTests(unittest.TestCase):
    setUp = fixture.AckTests.setUp
    connect = fixture.AckTests.connect
    server = fixture.AckTests.server
    post = fixture.AckTests.post
    ack = fixture.AckTests.ack

    def recovery(self, outcome=SendStatus.SUBMITTED):
        self.calls = []
        def factory(delivery):
            def effect(request):
                self.calls.append(request)
                return SendReceipt(request.pin,outcome)
            return Port(effect)
        self.host = SendOnlyHost(self.bus,self.routes,self.roles,factory)
        return SendRecovery(self.host)

    def restart(self, outcome=SendStatus.SUBMITTED):
        self.db.close()
        self.connect()
        return self.recovery(outcome)

    def callback(self, mid):
        self.ack(mid)
        return self.server('beta').call('message_send',agent_id='beta',recipient_id='alpha',
            kind='result',body='synthetic answer',request_id='result_0001',in_reply_to=mid,
            correlation_id=mid)['message_id']

    def test_restart_before_first_send_and_submitted(self):
        mid = self.post(claim=False)
        q = self.recovery()
        q.enroll(mid)
        q.enroll(mid)
        q = self.restart()
        self.assertEqual(q.tick()[1][0].state,'SUBMITTED')
        self.assertEqual(len(self.calls),1)
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'AWAITING_ACK')
        self.assertEqual(self.calls,[])

    def test_unknown_fence_before_send_is_not_replayed(self):
        mid = self.post()
        q = self.recovery()
        q.enroll(mid)
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'UNKNOWN_SEND')
        self.assertEqual(self.calls,[])

    def test_callback_durable_then_reverse_and_complete(self):
        mid = self.post()
        q = self.recovery()
        q.enroll(mid)
        rid = self.callback(mid)
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'AWAITING_ACK')
        self.assertEqual(self.calls[0].pin.message_id,rid)
        self.assertEqual(self.calls[0].pin.recipient_id,'alpha')
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'AWAITING_ACK')
        self.assertEqual(self.calls,[])
        self.ack(rid,corr=mid,agent='alpha')
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'COMPLETE')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],2)

    def test_not_sent_retry_once_and_old_attempt_rejected(self):
        mid = self.post(claim=False)
        q = self.recovery(SendStatus.NOT_SENT)
        q.enroll(mid)
        self.assertEqual(q.resume(mid).state,'NOT_SENT')
        old = self.host.journal.entry(mid)
        old_route = self.host.resolver.resolve(mid,attempt_sha256=old.attempt_sha256)
        q = self.restart(SendStatus.NOT_SENT)
        self.assertEqual(q.resume(mid).state,'NOT_SENT')
        self.assertNotEqual(self.host.journal.entry(mid).attempt_sha256,old.attempt_sha256)
        with self.assertRaisesRegex(SendJournalHold,'RECEIPT_ATTEMPT_MISMATCH'):
            self.host.journal.record(old_route,SendReceipt(old_route.request.pin,SendStatus.NOT_SENT))
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'RETRY_EXHAUSTED')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.db.execute('SELECT attempt_sha256 FROM ae_send_only_retry_history').fetchone()[0],old.attempt_sha256)
        other = self.post(claim=False)
        with self.assertRaisesRegex(SendJournalHold,'ATTEMPT_ALREADY_FENCED'):
            self.host.journal.claim(self.host.resolver.resolve(other,attempt_sha256=old.attempt_sha256))

    def test_reverse_not_sent_retries_only_result(self):
        mid = self.post()
        q = self.recovery(SendStatus.NOT_SENT)
        q.enroll(mid)
        rid = self.callback(mid)
        self.assertEqual(q.resume(mid).state,'NOT_SENT')
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'AWAITING_ACK')
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0].pin.message_id,rid)
        self.ack(rid,corr=mid,agent='alpha')
        self.assertEqual(q.resume(mid).state,'COMPLETE')

    def test_actual_process_exit_after_effect(self):
        mid = self.post(claim=False)
        self.recovery().enroll(mid)
        marker = Path(self.temp.name)/'effect'
        self.db.close()
        script = '''import os,sys
from test_chatgpt_web_send_journal import open_host,Port
from ai_agent_engine.agent_message_bus import MessagePrincipal
from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost
from ai_agent_engine.chatgpt_web_send_recovery import SendRecovery
_,bus,routes,_,_=open_host(sys.argv[1])
roles={a:MessagePrincipal('owner','project',a,frozenset({'alpha','beta','gamma'}-{a})) for a in ('alpha','beta','gamma')}
def effect(req):
    with open(sys.argv[3],'a') as f:
        f.write('effect');f.flush();os.fsync(f.fileno())
    os._exit(37)
SendRecovery(SendOnlyHost(bus,routes,roles,lambda d:Port(effect))).resume(sys.argv[2])
'''
        env = dict(os.environ,PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parent.parent)]))
        proc = subprocess.run([sys.executable,'-c',script,str(self.path),mid,str(marker)],env=env,timeout=15)
        self.assertEqual(proc.returncode,37)
        self.connect()
        q = self.recovery()
        self.assertEqual(q.resume(mid).state,'UNKNOWN_SEND')
        self.assertEqual(self.calls,[])
        self.assertEqual(marker.read_text(),'effect')

    def test_unenrolled_legacy_and_page_cursor(self):
        ignored = self.post(claim=False)
        a,b = self.post(claim=False),self.post(claim=False)
        q = self.recovery()
        with self.assertRaisesRegex(SendHostHold,'TASK_NOT_ENROLLED'):
            q.resume(ignored)
        q.enroll(a);q.enroll(b)
        cursor,rows = q.tick(limit=1)
        self.assertEqual(rows[0].task_id,a)
        cursor,rows = q.tick(after_serial=cursor,limit=1)
        self.assertEqual(rows[0].task_id,b)
        self.assertEqual(q.tick(after_serial=cursor,limit=1),(0,()))
        self.assertEqual(len(self.calls),2)
        self.assertIsNone(self.host.journal.entry(ignored))

    def test_legacy_fence_refuses_enrollment(self):
        mid = self.post(claim=False)
        q = self.recovery()
        with self.db:
            self.db.execute('CREATE TABLE ae_web18_mail_dispatch(owner_id,project_id,message_id,destination,reply_message_id)')
            self.db.execute('INSERT INTO ae_web18_mail_dispatch VALUES(?,?,?,?,NULL)',('owner','project',mid,'beta'))
        with self.assertRaisesRegex(SendJournalHold,'LEGACY_DELIVERY_EXISTS'):
            q.enroll(mid)
        self.assertEqual(q.tick(),(0,()))

    def test_expired_before_send_and_after_submit(self):
        a,b = self.post(claim=False),self.post(outcome=SendStatus.SUBMITTED)
        q = self.recovery()
        q.enroll(a);q.enroll(b)
        with self.db:
            self.db.execute('UPDATE ae_agent_messages SET expires_at=0')
        self.assertEqual(q.resume(a).state,'EXPIRED')
        self.assertEqual(q.resume(b).state,'ACK_TIMEOUT')
        self.assertEqual(self.calls,[])

    def test_retry_crash_before_effect_no_new_attempt(self):
        mid = self.post(outcome=SendStatus.NOT_SENT)
        q = self.recovery()
        q.enroll(mid)
        self.host.journal.reclaim_not_sent(self.host.resolver.resolve(mid,attempt_sha256='f'*64))
        q = self.restart()
        self.assertEqual(q.resume(mid).state,'UNKNOWN_SEND')
        self.assertEqual(self.calls,[])

    def test_hold_does_not_stop_other_enrolled_task(self):
        a,b = self.post(claim=False),self.post(claim=False,dest='gamma')
        q = self.recovery()
        q.enroll(a);q.enroll(b)
        with self.db:
            self.db.execute("UPDATE ae_chatgpt_routes SET direct_url='bad' WHERE agent_id='beta'")
        self.assertEqual([s.state for s in q.tick()[1]],['HOLD','SUBMITTED'])
        self.assertEqual(len(self.calls),1)


if __name__ == '__main__':
    unittest.main()
