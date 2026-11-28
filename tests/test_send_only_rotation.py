"""Synthetic creation + file-backed registry/checkpoint; no live traffic."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID
import test_send_only_checkpoint as fixture
from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation
from ai_agent_engine.chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
from ai_agent_engine.chatgpt_web_send_rotation import SendChatRotation, CreatedChat, RotationHold


class Port:
    def __init__(self, effect):
        self.effect = effect
        self.calls = []

    def create_chat(self, request):
        self.calls.append(request)
        return self.effect(request)


def created(request, n=20):
    cid = str(UUID(int=n))
    return CreatedChat(BrowserChatObservation(request.owner_id,request.project_id,
        request.agent_id,request.chatgpt_project_id,cid,f'https://chatgpt.com/c/{cid}',True),
        request.checkpoint_id,request.operation_id)


class RotationTests(unittest.TestCase):
    setUp = fixture.CheckpointTests.setUp
    connect = fixture.CheckpointTests.connect
    server = fixture.CheckpointTests.server
    post = fixture.CheckpointTests.post
    ack = fixture.CheckpointTests.ack
    recovery = fixture.CheckpointTests.recovery
    restart = fixture.CheckpointTests.restart
    callback = fixture.CheckpointTests.callback
    save = fixture.CheckpointTests.save

    def setup_rotation(self, contexts=None, agent='alpha'):
        self.store = SendCheckpointStore(self.recovery())
        self.cp = self.save(self.store,contexts,agent=agent)
        self.rotation = SendChatRotation(self.store)

    def run_rotation(self, port, cp=None, agent='alpha', source='a'*64):
        return self.rotation.rotate(self.roles[agent],(cp or self.cp).checkpoint_id,
            source_sha256=source,port=port)

    def reopen(self):
        self.store = SendCheckpointStore(self.restart())
        self.rotation = SendChatRotation(self.store)

    def test_create_checkpoint_and_history(self):
        mid = self.post(claim=False)
        q = self.recovery(); q.enroll(mid)
        self.setup_rotation({mid:'Pending'})
        old = self.routes.active(agent_id='alpha')
        port = Port(created)
        out = self.run_rotation(port)
        self.assertEqual((out.state,out.route_revision),('COMPLETE',2))
        req, = port.calls
        self.assertEqual(req.predecessor_id,old.conversation_id)
        self.assertEqual(req.chatgpt_project_id,'g-p-fixture')
        self.assertEqual(json.loads(req.bootstrap)['tasks'][0]['task_id'],mid)
        self.assertEqual(self.routes.history(agent_id='alpha')[0],old)
        self.assertEqual(self.routes.active(agent_id='alpha').predecessor_id,old.conversation_id)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],1)
        self.assertEqual(self.run_rotation(port),out)
        self.reopen()
        self.assertEqual(self.run_rotation(port),out)
        self.assertEqual(len(port.calls),1)

    def test_capture_and_rotate_transfers_context_and_replays_same_request(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, DispatchApproval
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic', request_id='auto_rotation_pending')['task_id']
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        received = {}
        old = self.routes.active(agent_id='alpha')

        def successor(req):
            chat = created(req)
            received[chat.observation.conversation_id] = json.loads(req.bootstrap)
            return chat

        port = Port(successor)
        args = dict(expected_revision=1, instructions='Keep agent role',
                    source_sha256='a'*64, summary='Continue unfinished work',
                    task_context={mid:'Use previously computed subtotal 17'})
        def advance(**overrides):
            return self.rotation.capture_and_rotate(
                self.roles['alpha'], port=port, **{**args, **overrides})

        out = advance()
        self.assertEqual((out.state, out.route_revision), ('COMPLETE', 2))
        route = self.routes.active(agent_id='alpha')
        data = received[route.conversation_id]
        self.assertEqual(data['instructions'], 'Keep agent role')
        self.assertEqual(data['summary'], 'Continue unfinished work')
        self.assertEqual(data['agent_id'], 'alpha')
        self.assertEqual(data['tasks'][0]['task_id'], mid)
        self.assertEqual(data['tasks'][0]['correlation_id'], mid)
        self.assertEqual(data['tasks'][0]['approved_context'], 'Use previously computed subtotal 17')
        self.assertEqual(self.routes.history(agent_id='alpha')[0], old)
        self.reopen()
        caps = TaskCapabilityStore(self.bus)
        worker = SyntheticPort(caps)
        result = CapabilityDispatcher(caps, self.routes, worker).dispatch(
            DispatchApproval(mid, 'alpha', 2))
        self.assertEqual(result.status, 'RESULT_RECORDED')
        self.assertEqual(caps.collect_result(mid)['correlation_id'], mid)
        self.assertEqual(advance(), out)
        with self.assertRaisesRegex(RotationHold, 'ROTATION_REQUEST_CHANGED'):
            advance(summary='Different summary')
        self.assertEqual(len(port.calls), 1)
        self.assertEqual(len(self.routes.history(agent_id='alpha')), 2)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_send_only_checkpoints').fetchone()[0], 1)

    def test_rotation_and_continuation_share_one_task_and_context(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, ActivationReceipt
        from ai_agent_engine.chatgpt_web_send_only import SendStatus
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='Add 5 to the saved subtotal',
                          request_id='rotation_resume_context')['task_id']
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        contexts = {}
        calls = []
        def successor(req):
            chat = created(req)
            contexts[chat.observation.conversation_id] = json.loads(req.bootstrap)
            return chat
        port = Port(successor)

        class Worker:
            def activate(_, req):
                calls.append(req.approval.task_id)
                data = contexts[req.route.conversation_id]
                saved = next(t for t in data['tasks'] if t['task_id'] == req.approval.task_id)
                task = caps.read_task(req.approval.task_id, req.grant.token)
                if task['body'] != 'Add 5 to the saved subtotal':
                    raise AssertionError('wrong task')
                result = int(saved['approved_context']) + 5
                caps.submit_result(task['task_id'], req.grant.token,
                                   kind='result', body=str(result))
                return ActivationReceipt(req.attempt_id, SendStatus.SUBMITTED)

        args = dict(expected_revision=1, instructions='Keep agent role',
                    source_sha256='a'*64, summary='Calculation paused',
                    task_context={mid:'17'}, port=port, task_id=mid)
        worker = Worker()
        dispatcher = CapabilityDispatcher(caps, self.routes, worker)
        out, result = self.rotation.capture_rotate_and_continue(
            self.roles['alpha'], dispatcher=dispatcher, **args)
        self.assertEqual((out.state, out.route_revision), ('COMPLETE', 2))
        self.assertEqual((result.status, result.task_id, result.route_revision),
                         ('RESULT_RECORDED', mid, 2))
        receipt = caps.collect_result(mid)
        self.assertEqual((receipt['agent_id'], receipt['correlation_id'], receipt['body']),
                         ('alpha', mid, '22'))
        self.reopen()
        caps = TaskCapabilityStore(self.bus)
        dispatcher = CapabilityDispatcher(caps, self.routes, worker)
        self.assertEqual(self.rotation.capture_rotate_and_continue(
            self.roles['alpha'], dispatcher=dispatcher, **args), (out, result))
        self.assertEqual(calls, [mid])
        self.assertEqual(len(port.calls), 1)

    def test_rotation_and_continuation_does_not_dispatch_after_uncertain_create(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic', request_id='rotation_resume_unknown')['task_id']
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        def uncertain(_):
            raise TimeoutError('unknown')
        port = Port(uncertain)
        worker = SyntheticPort(caps)
        dispatcher = CapabilityDispatcher(caps, self.routes, worker)
        args = dict(expected_revision=1, instructions='Keep role',
                    source_sha256='a'*64, summary='Continue',
                    task_context={mid:'Pending'}, port=port, task_id=mid,
                    dispatcher=dispatcher)
        out, result = self.rotation.capture_rotate_and_continue(self.roles['alpha'], **args)
        self.assertEqual(out.state, 'UNKNOWN_CREATE')
        self.assertIsNone(result)
        self.assertEqual(worker.calls, 0)
        self.assertIsNone(dispatcher.state(mid))
        self.assertIsNone(caps._row(mid))
        self.assertEqual(self.rotation.capture_rotate_and_continue(self.roles['alpha'], **args),
                         (out, result))
        self.assertEqual(len(port.calls), 1)

    def test_capture_and_rotate_unknown_create_replays_without_second_chat(self):
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        def uncertain(_):
            raise TimeoutError('unknown')
        port = Port(uncertain)
        args = dict(expected_revision=1, instructions='Keep role',
                    source_sha256='a'*64, summary='Continue', task_context={}, port=port)
        def advance():
            return self.rotation.capture_and_rotate(self.roles['alpha'], **args)
        out = advance()
        self.assertEqual(out.state, 'UNKNOWN_CREATE')
        self.reopen()
        self.assertEqual(advance(), out)
        self.assertEqual(len(port.calls), 1)
        self.assertEqual(len(self.routes.history(agent_id='alpha')), 1)

    def test_unknown_create_no_retry_even_new_checkpoint(self):
        self.setup_rotation()
        def uncertain(_):
            raise TimeoutError('unknown')
        p = Port(uncertain)
        self.assertEqual(self.run_rotation(p).state,'UNKNOWN_CREATE')
        self.reopen()
        self.assertEqual(self.run_rotation(p).state,'UNKNOWN_CREATE')
        changed = self.save(self.store,summary='New summary')
        with self.assertRaisesRegex(RotationHold,'ROTATION_ALREADY_FENCED'):
            self.run_rotation(p,cp=changed)
        self.assertEqual(len(p.calls),1)
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)

    def test_wrong_project_no_route_change(self):
        self.setup_rotation()
        p = Port(lambda req: replace(created(req),observation=replace(created(req).observation,chatgpt_project_id='other')))
        self.assertEqual(self.run_rotation(p).state,'UNKNOWN_CREATE')
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)

    def test_wrong_receipt_no_route_change(self):
        self.setup_rotation()
        p = Port(lambda req: replace(created(req),checkpoint_id='wrong'))
        self.assertEqual(self.run_rotation(p).state,'UNKNOWN_CREATE')
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)

    def test_reused_chat_no_route_change(self):
        self.setup_rotation()
        self.assertEqual(self.run_rotation(Port(lambda req: created(req,2))).state,'UNKNOWN_CREATE')
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)

    def test_stale_checkpoint_before_create(self):
        self.setup_rotation()
        mid = self.post(claim=False)
        self.store._recovery.enroll(mid)
        p = Port(created)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            self.run_rotation(p)
        self.assertEqual(p.calls,[])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_send_only_rotations').fetchone()[0],0)

    def test_source_and_principal_mismatch(self):
        self.setup_rotation()
        p = Port(created)
        with self.assertRaisesRegex(RotationHold,'SOURCE_CHANGED'):
            self.run_rotation(p,source='b'*64)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_NOT_FOUND'):
            self.run_rotation(p,agent='beta')
        self.assertEqual(p.calls,[])

    def test_recover_observed_before_cas(self):
        self.setup_rotation()
        p = Port(created)
        with patch.object(self.routes,'rotate',side_effect=RuntimeError('synthetic crash')):
            with self.assertRaises(RuntimeError):
                self.run_rotation(p)
        self.reopen()
        self.assertEqual(self.run_rotation(p).state,'COMPLETE')
        self.assertEqual(len(p.calls),1)

    def test_recover_after_cas_before_settlement(self):
        self.setup_rotation()
        p = Port(created)
        orig = self.routes.rotate
        def crash(**kw):
            orig(**kw)
            raise RuntimeError('synthetic crash after CAS')
        with patch.object(self.routes,'rotate',side_effect=crash):
            with self.assertRaises(RuntimeError):
                self.run_rotation(p)
        self.reopen()
        self.assertEqual(self.run_rotation(p).state,'COMPLETE')
        self.assertEqual(len(p.calls),1)
        self.assertEqual(len(self.routes.history(agent_id='alpha')),2)

    def test_checkpoint_changed_during_create_no_cas(self):
        self.setup_rotation()
        def effect(req):
            self.store._recovery.enroll(self.post(claim=False))
            return created(req)
        p = Port(effect)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            self.run_rotation(p)
        with self.assertRaisesRegex(CheckpointHold,'CHECKPOINT_STALE'):
            self.run_rotation(p)
        self.assertEqual(len(p.calls),1)
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)

    def test_second_agent_independent_and_next_revision(self):
        self.setup_rotation()
        p = Port(created)
        self.run_rotation(p)
        beta = self.save(self.store,agent='beta')
        self.assertEqual(self.run_rotation(Port(lambda req:created(req,21)),cp=beta,agent='beta').state,'COMPLETE')
        again = self.save(self.store)
        self.assertEqual(self.run_rotation(Port(lambda req:created(req,22)),cp=again).route_revision,3)
        self.assertEqual(len(self.routes.history(agent_id='alpha')),3)
        self.assertEqual(len(self.routes.history(agent_id='beta')),2)

    def test_actual_process_exit_after_create(self):
        self.setup_rotation()
        marker = Path(self.temp.name)/'created'
        self.db.close()
        script = '''import os,sys
from test_chatgpt_web_send_journal import open_host,Port
from ai_agent_engine.agent_message_bus import MessagePrincipal
from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost
from ai_agent_engine.chatgpt_web_send_recovery import SendRecovery
from ai_agent_engine.chatgpt_web_send_checkpoint import SendCheckpointStore
from ai_agent_engine.chatgpt_web_send_rotation import SendChatRotation
_,bus,routes,_,_=open_host(sys.argv[1])
roles={a:MessagePrincipal('owner','project',a,frozenset({'alpha','beta','gamma'}-{a})) for a in ('alpha','beta','gamma')}
class Crash:
    def create_chat(self,req):
        with open(sys.argv[3],'a') as f:
            f.write('created');f.flush();os.fsync(f.fileno())
        os._exit(37)
SendChatRotation(SendCheckpointStore(SendRecovery(SendOnlyHost(bus,routes,roles,lambda d:None)))).rotate(roles['alpha'],sys.argv[2],source_sha256='a'*64,port=Crash())
'''
        env = dict(os.environ,PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parent.parent)]))
        proc = subprocess.run([sys.executable,'-c',script,str(self.path),self.cp.checkpoint_id,str(marker)],env=env,timeout=15)
        self.assertEqual(proc.returncode,37)
        self.connect()
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        p = Port(created)
        self.assertEqual(self.run_rotation(p).state,'UNKNOWN_CREATE')
        self.assertEqual(p.calls,[])
        self.assertEqual(marker.read_text(),'created')
        self.assertEqual(len(self.routes.history(agent_id='alpha')),1)


    def test_pending_capability_task_dispatches_once_on_successor(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, DispatchHold)
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='synthetic', request_id='rotation_pending_cap')['task_id']
        self.setup_rotation({mid:'Continue approved task'})
        old = self.routes.active(agent_id='alpha')
        port = Port(created)
        out = self.run_rotation(port)
        self.assertEqual((out.state,out.route_revision), ('COMPLETE',2))
        bootstrap = json.loads(port.calls[0].bootstrap)
        self.assertEqual(bootstrap['agent_id'],'alpha')
        self.assertEqual(bootstrap['tasks'][0]['task_id'],mid)
        self.assertEqual(bootstrap['tasks'][0]['correlation_id'],mid)
        self.assertEqual(self.routes.history(agent_id='alpha')[0],old)
        self.assertEqual(self.routes.active(agent_id='alpha').predecessor_id,old.conversation_id)
        self.reopen()
        caps = TaskCapabilityStore(self.bus)
        worker = SyntheticPort(caps)
        dispatcher = CapabilityDispatcher(caps,self.routes,worker)
        with self.assertRaisesRegex(DispatchHold,'ROUTE_REVISION_CHANGED'):
            dispatcher.dispatch(DispatchApproval(mid,'alpha',1))
        self.assertEqual(worker.calls,0)
        approved = DispatchApproval(mid,'alpha',2)
        result = dispatcher.dispatch(approved)
        self.assertEqual((result.status,result.task_id,result.route_revision,result.generation),
                         ('RESULT_RECORDED',mid,2,1))
        self.assertTrue(worker.fenced)
        receipt = caps.collect_result(mid)
        self.assertEqual((receipt['task_id'],receipt['agent_id'],receipt['correlation_id'],receipt['body']),
                         (mid,'alpha',mid,'synthetic completed'))
        self.assertEqual(dispatcher.dispatch(approved),result)
        self.assertEqual(worker.calls,1)
        self.assertEqual(self.run_rotation(port),out)
        self.assertEqual(len(port.calls),1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_task_assignments').fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ae_agent_messages').fetchone()[0],0)
        self.assertEqual(json.loads(self.save(self.store).bootstrap)['tasks'],[])

    def test_existing_grant_requires_explicit_rotation_before_continuation(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, DispatchHold)
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'],recipient_id='alpha',
                          body='synthetic',request_id='rotation_existing_cap')['task_id']
        prior = caps.issue(mid,agent_id='alpha',expected_generation=0)
        caps.revoke(mid,expected_generation=1)
        self.setup_rotation({mid:'Resume reviewed work without repeating effects'})
        self.assertNotIn(prior.token,self.cp.bootstrap)
        self.assertEqual(self.run_rotation(Port(created)).route_revision,2)
        worker = SyntheticPort(caps)
        with self.assertRaisesRegex(DispatchHold,'GRANT_ALREADY_ISSUED'):
            CapabilityDispatcher(caps,self.routes,worker).dispatch(DispatchApproval(mid,'alpha',2))
        self.assertEqual(worker.calls,0)
        fresh = caps.issue(mid,agent_id='alpha',expected_generation=1)
        self.assertEqual(fresh.generation,2)
        self.assertLessEqual(fresh.expires_at,caps._assignment(mid)[5])
        with self.assertRaisesRegex(CapabilityDenied,'CAPABILITY_DENIED'):
            caps.read_task(mid,prior.token)
        read = caps.read_task(mid,fresh.token)
        self.assertEqual((read['task_id'],read['agent_id'],read['correlation_id']),(mid,'alpha',mid))
        self.assertEqual(caps.submit_result(mid,fresh.token,kind='result',body='continued')['status'],'RECORDED')
        self.assertEqual(caps.collect_result(mid)['body'],'continued')

    def test_revoked_checkpoint_task_continues_with_fresh_generation(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, ActivationReceipt
        from ai_agent_engine.chatgpt_web_send_only import SendStatus
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'], recipient_id='alpha',
                          body='Add 5 to subtotal', request_id='rotation_resume_revoked')['task_id']
        prior = caps.issue(mid,agent_id='alpha',expected_generation=0)
        self.assertEqual(caps.read_task(mid,prior.token)['body'],'Add 5 to subtotal')
        # Explicitly quiesced, reviewed handoff; no uncertain external effect.
        caps.revoke(mid,expected_generation=prior.generation)
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        context = {}
        calls = []
        def successor(req):
            context.update(json.loads(req.bootstrap))
            self.assertNotIn(prior.token,req.bootstrap)
            return created(req)
        port = Port(successor)
        test = self
        class Worker:
            def activate(_, req):
                calls.append(req.grant.generation)
                with test.assertRaises(CapabilityDenied):
                    caps.read_task(mid,prior.token)
                task = caps.read_task(mid,req.grant.token)
                test.assertEqual(task['correlation_id'],mid)
                saved = next(t for t in context['tasks'] if t['task_id']==mid)
                caps.submit_result(mid,req.grant.token,kind='result',
                    body=str(int(saved['approved_context'])+5))
                return ActivationReceipt(req.attempt_id,SendStatus.SUBMITTED)
        args = dict(expected_revision=1,instructions='Keep role',
            source_sha256='a'*64,summary='Resume reviewed calculation',
            task_context={mid:'17'},port=port,task_id=mid)
        worker = Worker()
        result = self.rotation.capture_rotate_and_continue(self.roles['alpha'],
            dispatcher=CapabilityDispatcher(caps,self.routes,worker),**args)
        out, dispatched = result
        self.assertEqual((out.state,out.route_revision),('COMPLETE',2))
        self.assertEqual((dispatched.status,dispatched.generation,dispatched.task_id),
                         ('RESULT_RECORDED',2,mid))
        self.assertEqual(caps.collect_result(mid)['body'],'22')
        self.assertEqual(caps.collect_result(mid)['correlation_id'],mid)
        self.reopen()
        caps = TaskCapabilityStore(self.bus)
        self.assertEqual(self.rotation.capture_rotate_and_continue(self.roles['alpha'],
            dispatcher=CapabilityDispatcher(caps,self.routes,worker),**args),result)
        self.assertEqual(calls,[2])
        self.assertEqual(len(port.calls),1)

    def test_revoked_uncertain_dispatch_is_not_renewed_by_rotation(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, DispatchApproval
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'],recipient_id='alpha',
            body='synthetic',request_id='rotation_resume_uncertain')['task_id']
        worker = SyntheticPort(caps,mode='unknown')
        dispatcher = CapabilityDispatcher(caps,self.routes,worker)
        self.assertEqual(dispatcher.dispatch(DispatchApproval(mid,'alpha',1)).status,'UNKNOWN_SEND')
        caps.revoke(mid,expected_generation=1)
        self.store = SendCheckpointStore(self.recovery())
        self.rotation = SendChatRotation(self.store)
        port = Port(created)
        with self.assertRaises(RotationHold):
            self.rotation.capture_rotate_and_continue(self.roles['alpha'],
                expected_revision=1,instructions='Keep role',source_sha256='a'*64,
                summary='Uncertain external send',task_context={mid:'Do not repeat'},
                port=port,task_id=mid,dispatcher=dispatcher)
        self.assertEqual(worker.calls,1)
        self.assertEqual(len(port.calls),0)
        self.assertEqual(dispatcher.state(mid).generation,1)

    def test_unknown_capability_send_is_not_replayed_on_successor(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, DispatchHold)
        from test_task_capability_dispatch import SyntheticPort
        caps = TaskCapabilityStore(self.bus)
        mid = caps.assign(self.roles['beta'],recipient_id='alpha',
                          body='synthetic',request_id='rotation_unknown_cap')['task_id']
        worker = SyntheticPort(caps,mode='unknown')
        dispatcher = CapabilityDispatcher(caps,self.routes,worker)
        previous = DispatchApproval(mid,'alpha',1)
        self.assertEqual(dispatcher.dispatch(previous).status,'UNKNOWN_SEND')
        self.setup_rotation({mid:'Uncertain send; do not repeat'})
        self.assertEqual(self.run_rotation(Port(created)).route_revision,2)
        self.reopen()
        caps = TaskCapabilityStore(self.bus)
        fresh_port = SyntheticPort(caps)
        dispatcher = CapabilityDispatcher(caps,self.routes,fresh_port)
        with self.assertRaisesRegex(DispatchHold,'DISPATCH_APPROVAL_CHANGED'):
            dispatcher.dispatch(DispatchApproval(mid,'alpha',2))
        self.assertEqual(dispatcher.dispatch(previous).status,'UNKNOWN_SEND')
        self.assertEqual(fresh_port.calls,0)
        self.assertEqual(worker.calls,1)
        self.assertIsNone(caps.collect_result(mid))

    def test_expired_assignment_is_preserved_but_not_activated(self):
        from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
        from ai_agent_engine.task_capability_dispatch import (
            CapabilityDispatcher, DispatchApproval, DispatchHold)
        from test_task_capability_dispatch import SyntheticPort
        now = [1000.0]
        caps = TaskCapabilityStore(self.bus,clock=lambda:now[0])
        mid = caps.assign(self.roles['beta'],recipient_id='alpha',
                          body='synthetic',request_id='rotation_expired_cap',ttl_seconds=60)['task_id']
        now[0] = 1061.0
        historical_assignment = caps._assignment(mid)
        self.assertEqual(historical_assignment[5],1060.0)
        self.setup_rotation({})
        self.assertEqual(json.loads(self.cp.bootstrap)['tasks'],[])
        self.assertEqual(self.run_rotation(Port(created)).route_revision,2)
        self.assertEqual(caps._assignment(mid),historical_assignment)
        worker = SyntheticPort(caps)
        with self.assertRaisesRegex(DispatchHold,'ASSIGNMENT_DENIED'):
            CapabilityDispatcher(caps,self.routes,worker).dispatch(DispatchApproval(mid,'alpha',2))
        with self.assertRaisesRegex(CapabilityDenied,'ASSIGNMENT_DENIED'):
            caps.issue(mid,agent_id='alpha',expected_generation=0)
        self.assertEqual(worker.calls,0)
        self.assertIsNone(caps.collect_result(mid))


if __name__ == '__main__':
    unittest.main()
