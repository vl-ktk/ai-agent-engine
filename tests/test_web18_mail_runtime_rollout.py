"""Rollout ordering and source-only rollback; no actual service commands."""
import importlib.util
from contextlib import closing
import sqlite3
import tempfile
from threading import RLock
from uuid import UUID
from pathlib import Path
import unittest
from unittest.mock import patch

path=Path(__file__).resolve().parents[1]/'ops/admin-scripts/web18_mail_runtime_rollout.py'
spec=importlib.util.spec_from_file_location('mail_rollout_test',path)
rollout=importlib.util.module_from_spec(spec)
spec.loader.exec_module(rollout)


class FakeHost:
    def __init__(self,tunnel=True):
        self.commands=[]
        self.probes=[]
        self.tunnel=tunnel
    def system_active(self,unit):
        return self.tunnel
    def external(self,argv,**kwargs):
        self.commands.append(argv)
    def http_health(self):
        self.probes.append('http')
    def mcp_idle(self,python):
        self.probes.append(str(python))


class RolloutTests(unittest.TestCase):
    def test_success_stops_before_private_writer_and_preserves_other_services(self):
        host=FakeHost()
        seen=[]
        def verify(*,backup):
            if backup:
                self.assertEqual(host.commands[-1],['/usr/bin/systemctl','stop',rollout.UNIT])
            seen.append(backup)
        with patch.object(rollout,'swap') as swap:
            rollout.activate(host,'a'*40,verify,lambda:seen.append('notice'))
        self.assertEqual(seen,[True,'notice',False])
        swap.assert_called_once_with('a'*40)
        self.assertTrue(all(c[2] in (rollout.UNIT,rollout.TUNNEL) for c in host.commands))

    def test_failed_postswitch_verification_restores_old_source(self):
        host=FakeHost()
        def verify(*,backup):
            if not backup:
                raise RuntimeError('route readback failed')
        with patch.object(rollout,'swap') as swap:
            with self.assertRaisesRegex(RuntimeError,'route readback failed'):
                rollout.activate(host,'b'*40,verify,lambda:None)
        self.assertEqual([c.args[0] for c in swap.call_args_list],['b'*40,rollout.OLD])
        self.assertIn(str(rollout.APP/'releases'/rollout.OLD/'venv/bin/python'),host.probes)
        self.assertEqual(host.commands[-1],['/usr/bin/systemctl','restart',rollout.TUNNEL])

    def test_failed_private_notice_does_not_switch_source(self):
        host=FakeHost(tunnel=False)
        def notice():
            raise RuntimeError('notice failed')
        with patch.object(rollout,'swap') as swap:
            with self.assertRaisesRegex(RuntimeError,'notice failed'):
                rollout.activate(host,'c'*40,lambda **kw:None,notice)
        swap.assert_not_called()
        self.assertNotIn(['/usr/bin/systemctl','restart',rollout.TUNNEL],host.commands)
        self.assertEqual(host.commands[-1],['/usr/bin/systemctl','start',rollout.UNIT])


class RouteFingerprintTests(unittest.TestCase):
    def setUp(self):
        from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.db=sqlite3.connect(root/'tasks.sqlite')
        self.addCleanup(self.db.close)
        patcher=patch.object(rollout,'STATE',root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.agents=frozenset('gpt'+str(i) for i in range(1,65))
        self.routes=ChatGPTProjectRouteRegistry(self.db,RLock(),
            owner_id='vl-ktk',project_id='ai-agent-engine',
            chatgpt_project_id='g-p-fixture',allowed_agents=self.agents)

    def observation(self,agent,n):
        from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation
        cid=str(UUID(int=n))
        return BrowserChatObservation('vl-ktk','ai-agent-engine',agent,
            'g-p-fixture',cid,'https://chatgpt.com/g/g-p-fixture/c/'+cid,True)

    def bind(self,agent,n):
        return self.routes.bind_initial(agent_id=agent,
            observation=self.observation(agent,n))

    def test_any_number_of_registered_agents_and_rotation_history(self):
        with self.assertRaisesRegex(RuntimeError,'OWNER_ROUTES_REQUIRED'):
            rollout.fingerprint()
        first=self.bind('gpt1',1)
        initial=rollout.fingerprint()
        self.bind('gpt2',2)
        two=rollout.fingerprint()
        self.assertNotEqual(initial,two)
        self.routes.rotate(agent_id='gpt1',observation=self.observation('gpt1',100),
            expected_conversation_id=first.conversation_id,expected_revision=1,
            rotation_key='rotation-test-1')
        rotated=rollout.fingerprint()
        self.assertNotEqual(two,rotated)
        for n in range(3,65):
            self.bind('gpt'+str(n),n)
        many=rollout.fingerprint()
        self.assertNotEqual(rotated,many)
        self.assertEqual(many,rollout.fingerprint())
        self.assertEqual(self.db.execute('SELECT count(*) FROM ae_chatgpt_routes').fetchone()[0],65)
        self.assertEqual(self.routes.active(agent_id='gpt1').revision,2)

    def test_detects_broken_predecessor_or_missing_revision(self):
        first=self.bind('gpt1',1)
        self.routes.rotate(agent_id='gpt1',observation=self.observation('gpt1',100),
            expected_conversation_id=first.conversation_id,expected_revision=1,
            rotation_key='rotation-test-1')
        with self.db:
            self.db.execute("UPDATE ae_chatgpt_routes SET predecessor_id='wrong' WHERE revision=2")
        with self.assertRaisesRegex(RuntimeError,'OWNER_ROUTE_HISTORY_HOLD'):
            rollout.fingerprint()
        with self.db:
            self.db.execute("UPDATE ae_chatgpt_routes SET predecessor_id=?,revision=3 WHERE revision=2",
                            (first.conversation_id,))
        with self.assertRaisesRegex(RuntimeError,'OWNER_ROUTE_HISTORY_HOLD'):
            rollout.fingerprint()

    def test_fingerprint_covers_historical_rows_without_writes(self):
        first=self.bind('gpt1',1)
        self.routes.rotate(agent_id='gpt1',observation=self.observation('gpt1',100),
            expected_conversation_id=first.conversation_id,expected_revision=1,
            rotation_key='rotation-test-1')
        changes=self.db.total_changes
        before=rollout.fingerprint()
        self.assertEqual(self.db.total_changes,changes)
        with self.db:
            self.db.execute("UPDATE ae_chatgpt_routes SET created_at=created_at+1 WHERE revision=1")
        self.assertNotEqual(before,rollout.fingerprint())
