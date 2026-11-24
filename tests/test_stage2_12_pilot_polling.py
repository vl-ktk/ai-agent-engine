"""Offline narrow config delta and rollback tests."""
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest

S = runpy.run_path(str(Path(__file__).resolve().parents[1]/'ops/admin-scripts/stage2_12_pilot_polling.py'))
RAW = b'control_plane:\n  tunnel_id: pilot\ncloudflared:\n  managed: true\n'
OWNER = b'cloudflared:\n  managed: false\n'
NEW = RAW.replace(b'managed: true',b'managed: false')


class PilotPollingTests(unittest.TestCase):
    def test_only_optional_companion_flag_changes(self):
        self.assertEqual(S['candidate'](RAW,RAW,OWNER),NEW)
        for actual, expected, old in ((RAW+b'extra',RAW,OWNER),(RAW,RAW,RAW),(NEW,NEW,OWNER)):
            with self.assertRaises(RuntimeError):
                S['candidate'](actual,expected,old)

    def test_apply_and_rollback_preserve_both_configs(self):
        for fail in (False,True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as folder:
                paths = [Path(folder)/role for role in ('gpt1','gpt2')]
                for path in paths:
                    path.write_bytes(RAW)
                calls=[]
                base=SimpleNamespace(compare_main=lambda:calls.append('main'),system_active=lambda _:False)
                def start(base,check):
                    calls.append('start')
                    if fail: raise RuntimeError('synthetic startup failure')
                    check()
                pilot=SimpleNamespace(PROFILES=('gpt1','gpt2'), profile=lambda role:(None,role,None,None),
                    doctor=lambda role:calls.append(role),start_profiles=start)
                entries=[(role,path,RAW,NEW) for role,path in zip(pilot.PROFILES,paths)]
                def replace(path,data,owner,suffix): path.write_bytes(data)
                def apply():
                    S['apply_pair'](base,pilot,replace,None,entries,'test',lambda:calls.append('check'))
                if fail:
                    with self.assertRaisesRegex(RuntimeError,'synthetic startup failure'): apply()
                else: apply()
                self.assertEqual([p.read_bytes() for p in paths],[RAW,RAW] if fail else [NEW,NEW])
                self.assertEqual(calls[:4],['gpt1','gpt2','main','start'])


    def test_observation_is_bounded_and_never_accepts_readiness_alone(self):
        health = runpy.run_path(str(Path(__file__).resolve().parents[1]/
                                   'ops/admin-scripts/web18_tunnel_stability.py'))
        raw = {'ready':True,'components':{'control-plane':{'state':'polling',
                'details':{'consecutive_failures':0,'private_field':'synthetic secret'}}}}
        pending = S['poll_observation'](raw,health['project_health'])
        self.assertTrue(pending['ready'])
        self.assertFalse(pending['successful_poll_observed'])
        self.assertNotIn('synthetic secret',repr(pending))
        raw['components']['control-plane']['details'].update(
            last_success='2026-11-24T20:00:30Z',http_status=403,failure_category='http_error')
        result = S['poll_observation'](raw,health['project_health'])
        self.assertTrue(result['successful_poll_observed'])
        self.assertEqual(result['http_status'],403)
        self.assertEqual(result['failure_category'],'http_error')

    def test_waits_beyond_previous_short_window_and_stops_on_denial(self):
        import json
        from unittest.mock import patch
        from contextlib import redirect_stdout
        from io import StringIO
        health = runpy.run_path(str(Path(__file__).resolve().parents[1]/
                                   'ops/admin-scripts/web18_tunnel_stability.py'))
        for denied in (False,True):
            now=[0]
            class Response:
                status=200
                def __enter__(self): return self
                def __exit__(self,*args): pass
                def read(self,*args):
                    details={'consecutive_failures':0}
                    if denied: details.update(http_status=403,failure_category='http_error')
                    elif now[0]>=30: details['last_success']='2026-11-24T20:00:30Z'
                    return json.dumps({'ready':True,'components':{'control-plane':
                           {'state':'polling','details':details}}}).encode()
            opener=SimpleNamespace(open=lambda *args,**kw:Response())
            def sleep(seconds): now[0]+=seconds
            with patch('urllib.request.build_opener',return_value=opener), \
                 patch('time.monotonic',side_effect=lambda:now[0]), \
                 patch('time.sleep',side_effect=sleep),redirect_stdout(StringIO()):
                if denied:
                    with self.assertRaisesRegex(RuntimeError,'REMOTE_REJECTED'):
                        S['polling_health'](9383,health['project_health'])
                    self.assertEqual(now[0],0)
                else:
                    self.assertTrue(S['polling_health'](9383,health['project_health'])['successful_poll_observed'])
                    self.assertEqual(now[0],30)
