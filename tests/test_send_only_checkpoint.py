"""Scoped checkpoint tests, real SQLite, no browser or provider access."""
import json
import unittest
from dataclasses import replace
import test_send_only_recovery as fixture
from ai_agent_engine.chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
from ai_agent_engine.chatgpt_web_send_only import SendStatus


class CheckpointTests(unittest.TestCase):
    setUp = fixture.RecoveryTests.setUp
    connect = fixture.RecoveryTests.connect
    server = fixture.RecoveryTests.server
    post = fixture.RecoveryTests.post
    ack = fixture.RecoveryTests.ack
    recovery = fixture.RecoveryTests.recovery
    restart = fixture.RecoveryTests.restart
    callback = fixture.RecoveryTests.callback

    def store(self):
        return SendCheckpointStore(self.recovery())

    def save(self, store, contexts=None, agent='alpha', **kwargs):
        args = dict(instructions='Approved role instructions',source_sha256='a'*64,
                    summary='Approved progress summary',task_context=contexts or {})
        args.update(kwargs)
        return store.capture(self.roles[agent],**args)

    def test_empty_and_durable_replay(self):
        store = self.store()
        cp = self.save(store)
        self.assertEqual(cp,self.save(store))
        self.assertNotIn('Approved progress summary',repr(cp))
        store = SendCheckpointStore(self.restart())
        self.assertEqual(store.load(self.roles['alpha'],cp.checkpoint_id),cp)
        self.assertEqual(store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='a'*64),cp)

    def test_incoming_outgoing_and_callback_context(self):
        a = self.post()
        b = self.post(source='beta',dest='alpha',claim=False)
        q = self.recovery()
        q.enroll(a);q.enroll(b)
        rid = self.callback(a)
        store = SendCheckpointStore(q)
        cp = self.save(store,{a:'Task done; result pending',b:'Incoming task'})
        data = json.loads(cp.bootstrap)
        self.assertEqual(data['agent_id'],'alpha')
        self.assertEqual([(t['task_id'],t['state'],t['result_id']) for t in data['tasks']],[(a,'READY',rid),(b,'QUEUED',None)])
        self.assertEqual(data['tasks'][0]['correlation_id'],a)
        self.assertNotIn('synthetic answer',cp.bootstrap)
        self.assertEqual(self.calls,[])

    def test_unknown_and_acked_task_preserved(self):
        a,b = self.post(),self.post()
        q = self.recovery();q.enroll(a);q.enroll(b)
        self.ack(b)
        cp = self.save(SendCheckpointStore(q),{a:'Do not repeat',b:'Work pending'},agent='beta')
        self.assertEqual([t['state'] for t in json.loads(cp.bootstrap)['tasks']],['UNKNOWN_SEND','WAITING_RESULT'])

    def test_missing_or_foreign_context_rejected(self):
        a,b = self.post(claim=False),self.post(source='beta',dest='gamma',claim=False)
        q = self.recovery();q.enroll(a);q.enroll(b)
        store = SendCheckpointStore(q)
        for context in ({},{a:'one',b:'foreign'}):
            with self.assertRaisesRegex(CheckpointHold,'TASK_CONTEXT_INCOMPLETE_OR_FOREIGN'):
                self.save(store,context)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_send_only_checkpoints').fetchone()[0],0)

    def test_scope_denied(self):
        store = self.store();cp = self.save(store)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_NOT_FOUND'):
            store.load(self.roles['beta'],cp.checkpoint_id)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_SCOPE_DENIED'):
            store.load(replace(self.roles['alpha'],project_id='other'),cp.checkpoint_id)

    def test_stale_on_task_change_and_new_task(self):
        mid = self.post(claim=False)
        q = self.recovery();q.enroll(mid)
        store = SendCheckpointStore(q);cp = self.save(store,{mid:'Pending'})
        q.resume(mid)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='a'*64)
        self.assertEqual(store.load(self.roles['alpha'],cp.checkpoint_id),cp)
        cp = self.save(store,{mid:'Waiting ACK'})
        other = self.post(claim=False);q.enroll(other)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='a'*64)

    def test_stale_source_and_route(self):
        store = self.store();cp = self.save(store)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='b'*64)
        from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation
        from uuid import UUID
        route = self.routes.active(agent_id='alpha');cid = str(UUID(int=20))
        self.routes.rotate(agent_id='alpha',observation=BrowserChatObservation('owner','project','alpha','g-p-fixture',cid,f'https://chatgpt.com/c/{cid}',True),expected_conversation_id=route.conversation_id,expected_revision=route.revision,rotation_key='checkpoint_rotation')
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='a'*64)
        self.assertEqual(self.save(store).route_revision,2)

    def test_oversize_does_not_truncate(self):
        store = self.store()
        with self.assertRaisesRegex(CheckpointHold,'BOOTSTRAP_TOO_LARGE'):
            self.save(store,instructions='x'*4096,summary='y'*4096)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_send_only_checkpoints').fetchone()[0],0)

    def test_tampered_checkpoint_rejected(self):
        store = self.store();cp = self.save(store)
        with self.db:
            self.db.execute("UPDATE ae_send_only_checkpoints SET bootstrap='{}'")
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_INTEGRITY_MISMATCH'):
            store.load(self.roles['alpha'],cp.checkpoint_id)

    def test_completed_task_excluded_without_deletion(self):
        mid = self.post();q = self.recovery();q.enroll(mid)
        rid = self.callback(mid);q.resume(mid);self.ack(rid,corr=mid,agent='alpha')
        store = SendCheckpointStore(q);cp = self.save(store)
        self.assertEqual(json.loads(cp.bootstrap)['tasks'],[])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],2)

    def test_invalid_context_and_non_durable_writer(self):
        store = self.store()
        for kwargs in ({'instructions':' '},{'summary':'\ud800'},{'source_sha256':'bad'}):
            with self.assertRaises(CheckpointHold):
                self.save(store,**kwargs)
        self.db.execute('PRAGMA synchronous=OFF')
        with self.assertRaisesRegex(Exception,'DURABLE_WRITER_REQUIRED'):
            self.save(store)


    def test_unfinished_capability_task_requires_approved_context(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic capability task',
                          request_id='checkpoint_capability_a')['task_id']
        store = self.store()
        with self.assertRaisesRegex(CheckpointHold, 'TASK_CONTEXT_INCOMPLETE_OR_FOREIGN'):
            self.save(store)
        cp = self.save(store, {mid: 'Approved pending work'})
        task, = json.loads(cp.bootstrap)['tasks']
        self.assertEqual(task['task_id'], mid)
        self.assertEqual(task['recipient_id'], 'alpha')
        self.assertEqual(task['correlation_id'], mid)
        self.assertEqual(task['approved_context'], 'Approved pending work')
        self.assertNotIn('synthetic capability task', cp.bootstrap)

    def test_new_capability_task_invalidates_old_checkpoint(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        caps = TaskCapabilityStore(self.bus)
        store = self.store()
        cp = self.save(store)
        caps.assign(self.roles['beta'], recipient_id='alpha',
                    body='new synthetic capability task',
                    request_id='checkpoint_capability_b')
        with self.assertRaisesRegex(CheckpointHold, 'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'], cp.checkpoint_id, source_sha256='a'*64)

    def test_completed_capability_task_invalidates_pending_checkpoint(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic capability task',
                          request_id='checkpoint_capability_c')['task_id']
        grant = caps.issue(mid, agent_id='alpha', expected_generation=0)
        store = self.store()
        cp = self.save(store, {mid: 'Approved pending work'})
        self.assertNotIn(grant.token, cp.bootstrap)
        caps.submit_result(mid, grant.token, kind='result', body='synthetic result')
        with self.assertRaisesRegex(CheckpointHold, 'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'], cp.checkpoint_id, source_sha256='a'*64)
        self.assertEqual(json.loads(self.save(store).bootstrap)['tasks'], [])
        self.assertEqual(caps.collect_result(mid)['body'], 'synthetic result')


    def test_dispatch_receipt_change_invalidates_checkpoint_without_grant_change(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, ActivationReceipt)
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic', request_id='checkpoint_dispatch_change')['task_id']
        store = self.store()
        snapshots = []
        owner = self
        class PendingPort:
            def activate(self, request):
                snapshots.append(owner.save(store, {mid:'Await actual send outcome'}))
                return ActivationReceipt(request.attempt_id, SendStatus.SUBMITTED)
        d = CapabilityDispatcher(caps, self.routes, PendingPort())
        self.assertEqual(d.dispatch(DispatchApproval(mid,'alpha',1)).status,'SUBMITTED')
        cp, = snapshots
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            store.assert_current(self.roles['alpha'],cp.checkpoint_id,source_sha256='a'*64)
        current = self.save(store,{mid:'Await result, do not resend'})
        self.assertNotEqual(current.checkpoint_id,cp.checkpoint_id)

    def test_checkpoint_distinguishes_uncertain_and_confirmed_dispatch(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, ActivationReceipt)
        caps = TaskCapabilityStore(self.bus)
        store = self.store()
        contexts = {}
        expected = {}
        for index, outcome in enumerate((SendStatus.UNKNOWN_SEND, SendStatus.SUBMITTED, SendStatus.NOT_SENT)):
            mid = caps.assign(self.roles['beta'],recipient_id='alpha',
                              body='synthetic',request_id=f'checkpoint_dispatch_{index}')['task_id']
            class Port:
                def activate(self, request):
                    return ActivationReceipt(request.attempt_id,outcome)
            self.assertEqual(CapabilityDispatcher(caps,self.routes,Port()).dispatch(
                DispatchApproval(mid,'alpha',1)).status,outcome.value)
            contexts[mid] = 'Preserve task and confirm status before action'
            expected[mid] = outcome.value
        cp = self.save(store,contexts)
        self.assertEqual({t['task_id']:t['dispatch_status'] for t in json.loads(cp.bootstrap)['tasks']},
                         expected)


if __name__ == '__main__':
    unittest.main()
