"""Rollout ordering and source-only rollback; no actual service commands."""
import importlib.util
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
