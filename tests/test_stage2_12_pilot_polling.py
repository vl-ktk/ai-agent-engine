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
