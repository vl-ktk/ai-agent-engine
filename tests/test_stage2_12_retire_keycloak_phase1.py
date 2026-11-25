"""Offline checks for the exact OAuth-only unit edit."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "ops/admin-scripts/stage2_12_retire_keycloak_phase1.py"
spec = importlib.util.spec_from_file_location("retire_keycloak", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class RetireKeycloakTests(unittest.TestCase):
    def setUp(self):
        self.exec = "ExecStart=/opt/test --token-file /private/token --preserve-owner-connector"
        self.raw = ("[Service]\nUser=ae-runtime\nGroup=ae-runtime\n" +
                    self.exec + mod.FLAG + "\nRestart=on-failure\n").encode()

    def test_only_oauth_flag_removed(self):
        self.assertEqual(mod.detach(self.raw, self.exec), self.raw.replace(mod.FLAG.encode(), b""))
        self.assertIn(b"--preserve-owner-connector", mod.detach(self.raw, self.exec))

    def test_unknown_exec_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "EXACT_EXEC_HOLD"):
            mod.detach(self.raw.replace(b"--token-file", b"--unknown"), self.exec)

    def test_multiple_execs_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "EXACT_EXEC_HOLD"):
            mod.detach(self.raw + b"ExecStart=/bin/false\n", self.exec)

    def test_wrong_runtime_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "RUNTIME_IDENTITY_HOLD"):
            mod.detach(self.raw.replace(b"User=ae-runtime", b"User=root"), self.exec)

    def test_duplicate_flag_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "UNIT_FORMAT_HOLD"):
            mod.detach(self.raw + b"# " + mod.FLAG.encode() + b"\n", self.exec)
