"""File-backed SQLite fault tests; no browser or provider calls."""
from dataclasses import replace
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import RLock
import unittest
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation, ChatGPTProjectRouteRegistry
from ai_agent_engine.chatgpt_web_send_routing import SendRouteResolver, SendRoutingHold
from ai_agent_engine.chatgpt_web_send_only import SendReceipt, SendStatus, SendContractError
from ai_agent_engine.chatgpt_web_send_journal import SendJournal, SendJournalHold


def open_host(path):
    db = sqlite3.connect(path)
    lock = RLock()
    bus = AgentMessageBus(db, lock, owner_id='owner', project_id='project')
    routes = ChatGPTProjectRouteRegistry(db, lock, owner_id='owner', project_id='project',
        chatgpt_project_id='g-p-fixture', allowed_agents=frozenset({'alpha','beta','gamma'}))
    resolver = SendRouteResolver(bus, routes)
    return db, bus, routes, resolver, SendJournal(resolver)


class Port:
    def __init__(self, callback):
        self.callback = callback
        self.calls = 0

    def send(self, request):
        self.calls += 1
        return self.callback(request)


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'task.sqlite'
        self.connect()
        for i, agent in enumerate(('alpha','beta','gamma'),1):
            cid = str(UUID(int=i))
            self.routes.bind_initial(agent_id=agent, observation=BrowserChatObservation(
                'owner','project',agent,'g-p-fixture',cid,f'https://chatgpt.com/c/{cid}',True))
        self.serial = 0

    def connect(self):
        self.db,self.bus,self.routes,self.resolver,self.journal = open_host(self.path)
        self.addCleanup(self.db.close)

    def post(self, dest='beta'):
        self.serial += 1
        return self.bus.post(MessagePrincipal('owner','project','alpha',frozenset({dest})),
            recipient_id=dest,kind='task',body='synthetic confidential body',
            request_id=f'request_{self.serial:08}')['message_id']

    def resolve(self, mid=None, attempt='a'):
        return self.resolver.resolve(mid or self.post(),attempt_sha256=attempt*64)

    def test_commit_visible_before_send(self):
        delivery = self.resolve()
        def effect(request):
            with closing(sqlite3.connect(self.path)) as observer:
                self.assertEqual(observer.execute('SELECT status FROM ae_send_only_journal').fetchone()[0], 'UNKNOWN_SEND')
            return SendReceipt(request.pin,SendStatus.SUBMITTED)
        port = Port(effect)
        self.assertIs(self.journal.send_once(delivery,port).status,SendStatus.SUBMITTED)
        self.assertEqual(port.calls,1)
        self.assertEqual(self.journal.entry(delivery.request.pin.message_id).status,'SUBMITTED')
        self.assertEqual(self.bus.receipt(MessagePrincipal('owner','project','alpha',frozenset({'beta'})),message_id=delivery.request.pin.message_id)['status'],'PENDING')

    def test_duplicate_after_reopen(self):
        delivery = self.resolve()
        self.journal.claim(delivery)
        self.db.close()
        self.connect()
        port = Port(lambda r: self.fail('duplicate send'))
        with self.assertRaisesRegex(SendJournalHold,'ATTEMPT_ALREADY_FENCED'):
            self.journal.send_once(self.resolve(delivery.request.pin.message_id,'b'),port)
        self.assertEqual(port.calls,0)

    def test_actual_process_exit_after_effect(self):
        mid = self.post()
        marker = Path(self.temp.name) / 'effect'
        script = '''import os,sys
from pathlib import Path
from test_chatgpt_web_send_journal import open_host,Port
_,_,_,resolver,journal=open_host(sys.argv[1])
def effect(request):
    with open(sys.argv[3],'w') as f:
        f.write('one effect'); f.flush(); os.fsync(f.fileno())
    os._exit(37)
journal.send_once(resolver.resolve(sys.argv[2],attempt_sha256='a'*64),Port(effect))
'''
        self.db.close()
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parent.parent)]))
        run = subprocess.run([sys.executable,'-c',script,str(self.path),mid,str(marker)],env=env,timeout=15)
        self.assertEqual(run.returncode,37)
        self.assertEqual(marker.read_text(),'one effect')
        self.connect()
        self.assertEqual(self.journal.entry(mid).status,'UNKNOWN_SEND')
        port = Port(lambda r: self.fail('duplicate'))
        with self.assertRaises(SendJournalHold):
            self.journal.send_once(self.resolve(mid,'b'),port)
        self.assertEqual(port.calls,0)

    def test_exception_or_invalid_receipt_stays_unknown(self):
        def fail(_):
            raise TimeoutError('unknown')
        for n, callback in enumerate((fail,lambda r: {'text':'invalid'})):
            delivery = self.resolve(attempt=str(n+1))
            self.assertIs(self.journal.send_once(delivery,Port(callback)).status,SendStatus.UNKNOWN_SEND)
            self.assertEqual(self.journal.entry(delivery.request.pin.message_id).status,'UNKNOWN_SEND')

    def test_not_sent_still_fenced(self):
        delivery = self.resolve()
        port = Port(lambda r: SendReceipt(r.pin,SendStatus.NOT_SENT))
        self.assertIs(self.journal.send_once(delivery,port).status,SendStatus.NOT_SENT)
        with self.assertRaises(SendJournalHold):
            self.journal.send_once(delivery,port)
        self.assertEqual(port.calls,1)

    def test_receipt_mismatch_and_terminal_conflict(self):
        delivery = self.resolve()
        self.journal.claim(delivery)
        with self.assertRaises(SendContractError):
            self.journal.record(delivery,SendReceipt(replace(delivery.request.pin,attempt_sha256='b'*64),SendStatus.SUBMITTED))
        submitted = SendReceipt(delivery.request.pin,SendStatus.SUBMITTED)
        self.assertEqual(self.journal.record(delivery,submitted),self.journal.record(delivery,submitted))
        with self.assertRaisesRegex(SendJournalHold,'OUTCOME_ALREADY_RECORDED'):
            self.journal.record(delivery,SendReceipt(delivery.request.pin,SendStatus.NOT_SENT))

    def test_stale_snapshot_and_active_transaction(self):
        delivery = self.resolve()
        self.db.execute('UPDATE ae_agent_messages SET body=? WHERE message_id=?',('changed',delivery.request.pin.message_id))
        with self.assertRaisesRegex(SendJournalHold,'WRITER_TRANSACTION_ACTIVE'):
            self.journal.claim(delivery)
        self.db.commit()
        with self.assertRaises(SendRoutingHold):
            self.journal.claim(delivery)
        self.assertIsNone(self.journal.entry(delivery.request.pin.message_id))

    def test_legacy_unsettled_destination_and_message(self):
        mid = self.post()
        with self.db:
            self.db.execute('CREATE TABLE ae_web18_mail_dispatch(owner_id,project_id,message_id,destination,reply_message_id)')
            self.db.execute('INSERT INTO ae_web18_mail_dispatch VALUES(?,?,?,?,NULL)',('owner','project',mid,'beta'))
        for message in (mid,self.post()):
            with self.assertRaisesRegex(SendJournalHold,'LEGACY_DELIVERY_EXISTS'):
                self.journal.claim(self.resolve(message))
        self.journal.claim(self.resolve(self.post('gamma')))
        with self.db:
            self.db.execute("UPDATE ae_web18_mail_dispatch SET reply_message_id='historical'")
        with self.assertRaisesRegex(SendJournalHold,'LEGACY_DELIVERY_EXISTS'):
            self.journal.claim(self.resolve(mid,'b'))
        self.journal.claim(self.resolve(self.post(),'c'))

    def test_legacy_orphan_response_blocks(self):
        mid = self.post()
        with self.db:
            self.db.execute('CREATE TABLE ae_web18_mail_responses(owner_id,project_id,message_id)')
            self.db.execute('INSERT INTO ae_web18_mail_responses VALUES(?,?,?)',('owner','project',mid))
        with self.assertRaisesRegex(SendJournalHold,'LEGACY_DELIVERY_EXISTS'):
            self.journal.claim(self.resolve(mid))

    def test_attempt_id_unique_and_no_plaintext(self):
        delivery = self.resolve()
        self.journal.claim(delivery)
        with self.assertRaisesRegex(SendJournalHold,'ATTEMPT_ALREADY_FENCED'):
            self.journal.claim(self.resolve())
        row = repr(self.db.execute('SELECT * FROM ae_send_only_journal').fetchall())
        self.assertNotIn(delivery.request.body,row)
        self.assertNotIn(delivery.direct_url,row)
        self.assertNotIn(delivery.request.pin.conversation_id,row)

    def test_non_durable_settings_refused(self):
        self.db.execute('PRAGMA synchronous=OFF')
        with self.assertRaisesRegex(SendJournalHold,'DURABLE_WRITER_REQUIRED'):
            self.journal.claim(self.resolve())


if __name__ == '__main__':
    unittest.main()
