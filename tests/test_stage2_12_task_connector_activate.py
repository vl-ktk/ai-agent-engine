"""Offline tests for the staged addon pointer switch and rollback."""
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/"ops/admin-scripts/stage2_12_task_connector_activate.py"
spec=importlib.util.spec_from_file_location("task_activate",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class ActivationTests(unittest.TestCase):
    def test_switch(self):
        events=[]
        mod.switch(lambda *a:events.append(a),lambda sha:events.append(sha),
                   lambda:events.append("stopped"),lambda sha:events.append(("verify",sha)))
        self.assertEqual(events,[("stop",*mod.TUNNELS),("stop",mod.UNIT),"stopped",mod.NEW,
            ("start",mod.UNIT),("start",*mod.TUNNELS),("verify",mod.NEW)])

    def test_failure_restores_previous(self):
        events=[]
        def verify(sha):
            events.append(("verify",sha))
            if sha==mod.NEW:
                raise RuntimeError("synthetic check failure")
        with self.assertRaisesRegex(RuntimeError,"synthetic"):
            mod.switch(lambda *a:events.append(a),lambda sha:events.append(sha),
                       lambda:events.append("stopped"),verify)
        self.assertEqual(events[-7:],[("stop",*mod.TUNNELS),("stop",mod.UNIT),"stopped",mod.OLD,
            ("start",mod.UNIT),("start",*mod.TUNNELS),("verify",mod.OLD)])
