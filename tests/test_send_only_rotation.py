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


if __name__ == '__main__':
    unittest.main()
