"""Offline tests for the staged source receipt and new MCP probe."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

path=Path(__file__).resolve().parents[1]/"ops/admin-scripts/stage2_12_isolated_task_activate.py"
spec=importlib.util.spec_from_file_location("isolated_task_activate",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


@unittest.skipUnless(os.name=="posix","receipt requires POSIX file metadata")
class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"receipt.json"
        self.data={"source":"c"*40,"old":"a"*40,"core":"b"*40,"version":"0.3.55a0"}

    def write(self, mode=0o600):
        self.path.write_text(json.dumps(self.data),encoding="utf-8")
        self.path.chmod(mode)

    def read(self):
        return mod.load_receipt(self.path,old="a"*40,core="b"*40,
            version="0.3.55a0",uid=os.getuid())

    def test_exact_receipt(self):
        self.write()
        self.assertEqual(self.read(),"c"*40)

    def test_reject_version_drift(self):
        self.data["version"]="0.3.54a0"
        self.write()
        with self.assertRaisesRegex(RuntimeError,"STAGED_RECEIPT_HOLD"):
            self.read()

    def test_reject_permissive_mode(self):
        self.write(0o644)
        with self.assertRaisesRegex(RuntimeError,"STAGED_RECEIPT_HOLD"):
            self.read()

    def test_reject_symlink(self):
        self.write()
        original=self.path.with_name("real")
        self.path.rename(original)
        self.path.symlink_to(original)
        with self.assertRaises(OSError):
            self.read()


class ProbeTests(unittest.TestCase):
    def test_owner_tool_added_without_changing_worker(self):
        worker=mod.helper("stage2_12_enable_task_connector")
        new=mod.new_probe(worker.PROBE)
        self.assertIn('admin={"task_assign","task_delegate","task_revoke","task_collect"}',new)
        self.assertIn("len(names)==31",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"probe","exec")

    def test_refuses_probe_drift(self):
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            mod.new_probe("unknown")
