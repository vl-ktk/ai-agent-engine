"""Offline profile isolation and service rollback; never touches systemd or network."""
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

S = runpy.run_path(str(Path(__file__).resolve().parents[1]/'ops/admin-scripts/stage2_12_connect_agent_tunnels.py'))


class PilotTunnelTests(unittest.TestCase):
    def test_distinct_profiles_single_local_runtime_and_file_references(self):
        a,b = (S['config'](role).decode() for role in ('gpt1','gpt2'))
        for role, config in (('gpt1',a),('gpt2',b)):
            work, service, tunnel, port = S['profile'](role)
            self.assertIn('tunnel_id: '+tunnel,config)
            self.assertIn('listen_addr: 127.0.0.1:'+str(port),config)
            self.assertIn('url: http://127.0.0.1:9381/mcp',config)
            self.assertIn('Authorization: file:'+str(work/'upstream-authorization'),config)
            self.assertIn('api_key: file:'+str(S['KEY']),config)
            self.assertIn('pid_file: '+str(work/'client.pid'),config)
            self.assertNotIn('Bearer ',config)
            self.assertIn('ExecStart='+str(S['BINARY'])+' run --config '+str(work/'config.yaml'),S['unit'](role).decode())
        self.assertNotEqual(a,b)
        self.assertNotIn('tunnel-gpt2/upstream-authorization',a)
        self.assertNotIn('tunnel-gpt1/upstream-authorization',b)

    def test_start_only_new_services_and_verify_owner(self):
        events=[]
        base=SimpleNamespace(external=lambda args,**kw:events.append(tuple(args[1:])),system_active=lambda _:True)
        with patch.dict(S['start_profiles'].__globals__,{'ready':lambda p:events.append(('ready',p))}):
            S['start_profiles'](base,lambda:events.append('check-owner'))
        self.assertEqual(events,[('daemon-reload',),('enable','--now','ae-web18-tunnel-gpt1.service'),
            ('ready',9383),('enable','--now','ae-web18-tunnel-gpt2.service'),('ready',9384),'check-owner'])

    def test_partial_start_failure_rolls_back_only_new_services(self):
        events=[]
        base=SimpleNamespace(external=lambda args,**kw:events.append(tuple(args[1:])),system_active=lambda _:True)
        def ready(port):
            if port==9384: raise RuntimeError('synthetic failure')
        stopped=set()
        base.system_active=lambda service: service not in stopped
        with patch.dict(S['start_profiles'].__globals__,{'ready':ready}), patch('subprocess.run') as run:
            def disable(args, **kwargs):
                stopped.add(args[-1])
                return SimpleNamespace(returncode=0)
            run.side_effect=disable
            with self.assertRaisesRegex(RuntimeError,'synthetic failure'):
                S['start_profiles'](base,lambda:None)
        self.assertEqual([c.args[0][1:] for c in run.call_args_list], [
            ['disable','--now','ae-web18-tunnel-gpt2.service'],['disable','--now','ae-web18-tunnel-gpt1.service']])
        self.assertNotIn(('stop',S['MCP_UNIT']),events)
