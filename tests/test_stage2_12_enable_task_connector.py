"""Offline exact config delta and rollback tests, no host access."""
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/"ops/admin-scripts/stage2_12_enable_task_connector.py"
spec=importlib.util.spec_from_file_location("enable_worker",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class WorkerActivationTests(unittest.TestCase):
    def test_only_two_config_lines_change(self):
        raw=b"fixture\n"+mod.URL_OLD+mod.HEADER_OLD+b"end\n"
        self.assertEqual(mod.desired_config(raw,raw),
                         b"fixture\n"+mod.URL_NEW+mod.HEADER_NEW+b"end\n")
        for value in (raw+b"drift",raw+mod.URL_OLD,raw.replace(mod.URL_OLD,mod.URL_NEW)):
            with self.assertRaises(RuntimeError):
                mod.desired_config(value,raw)

    def test_unmanaged_polling_preserved(self):
        raw=b"cloudflared:\n  managed: false\n"+mod.URL_OLD+mod.HEADER_OLD
        actual=mod.desired_config(raw,raw)
        self.assertEqual(actual,b"cloudflared:\n  managed: false\n"+mod.URL_NEW+mod.HEADER_NEW)
        with self.assertRaises(RuntimeError):
            mod.desired_config(raw,raw.replace(b"managed: false",b"managed: true"))

    def test_unit_exact_flag(self):
        self.assertEqual(mod.desired_unit(b"ExecStart=fixture\n","ExecStart=fixture"),
                         ("ExecStart=fixture"+mod.FLAG+"\n").encode())
        with self.assertRaises(RuntimeError):
            mod.desired_unit(b"ExecStart=other\n","ExecStart=fixture")

    def test_switch_rollback(self):
        events=[]
        def verify(enabled):
            events.append(("verify",enabled))
            if enabled: raise RuntimeError("synthetic")
        with self.assertRaisesRegex(RuntimeError,"synthetic"):
            mod.switch(lambda *a:events.append(a),lambda:events.append("stopped"),
                lambda b:events.append(("unit",b)),lambda b:events.append(("cfg",b)),verify)
        self.assertEqual(events[-8:],[("stop",*mod.TUNNELS),("stop",mod.UNIT),
            ("cfg",True),("unit",True),("daemon-reload",),("start",mod.UNIT),
            ("start",*mod.TUNNELS),("verify",False)])

    def test_config_failure_restores_unit(self):
        events=[]
        def cfg(back):
            events.append(("cfg",back))
            raise RuntimeError("synthetic")
        with self.assertRaisesRegex(RuntimeError,"synthetic"):
            mod.switch(lambda *a:events.append(a),lambda:None,
                lambda b:events.append(("unit",b)),cfg,lambda b:events.append(("verify",b)))
        self.assertIn(("unit",True),events)
        self.assertNotIn(("cfg",True),events)
        self.assertEqual(events[-1],("verify",False))
