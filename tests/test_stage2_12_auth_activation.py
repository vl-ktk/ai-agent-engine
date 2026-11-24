"""Offline activation/rollback tests; no systemd, network or production keys."""
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

S = runpy.run_path(str(Path(__file__).resolve().parents[1]/'ops/admin-scripts/stage2_12_activate_mailbox_auth.py'))


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.raw = ('[Service]\nUser=ae-runtime\nGroup=ae-runtime\n'+S['BASE_EXEC']+'\n').encode()
        self.desired = S['enabled_unit'](self.raw)
        self.events = []
        self.base = SimpleNamespace(external=lambda args,**kw:self.events.append(tuple(args[1:])),
            system_active=lambda unit:unit==S['TUNNEL'],http_health=lambda:self.events.append('health'),
            mcp_idle=lambda path:self.events.append('owner-idle'))
        self.rollout = SimpleNamespace(swap=lambda source:self.events.append(('swap',source)))
        self.g = S['activate'].__globals__
        self.mock = patch.dict(self.g, {'replace_unit':lambda p,a,b:self.events.append(('unit',a,b))})
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_exact_unit_delta(self):
        self.assertEqual(self.desired,self.raw.replace(S['BASE_EXEC'].encode(),S['AUTH_EXEC'].encode()))
        for wrong in (self.desired,self.raw.replace(b'ae-runtime',b'root'), self.raw+b'ExecStart=/other\n'):
            with self.assertRaises(RuntimeError): S['enabled_unit'](wrong)

    def activate(self, probe):
        S['activate'](self.base,self.rollout,'new',self.raw,self.desired,
            lambda *,backup:self.events.append(('verify',backup)),probe)

    def test_success_preserves_owner_route_and_single_writer_order(self):
        self.activate(lambda:self.events.append('probe'))
        self.assertEqual(self.events,[('stop',S['UNIT']),('verify',True),('unit',self.raw,self.desired),
            ('daemon-reload',),('swap','new'),('start',S['UNIT']),'health','probe',
            ('verify',False),('start',S['TUNNEL'])])

    def test_probe_failure_rolls_back_source_unit_and_owner_health(self):
        def failed(): raise RuntimeError('probe')
        with self.assertRaisesRegex(RuntimeError,'probe'): self.activate(failed)
        self.assertEqual(self.events[-8:],[('stop',S['UNIT']),('swap',S['OLD']),('unit',self.desired,self.raw),
            ('daemon-reload',),('start',S['UNIT']),'health','owner-idle',('start',S['TUNNEL'])])

    def test_backup_failure_never_switches_source(self):
        def failed(*,backup): raise RuntimeError('backup')
        with self.assertRaisesRegex(RuntimeError,'backup'):
            S['activate'](self.base,self.rollout,'new',self.raw,self.desired,failed,lambda:None)
        self.assertFalse(any(isinstance(e,tuple) and e[0] in ('swap','unit') for e in self.events))
        self.assertIn('owner-idle',self.events)
