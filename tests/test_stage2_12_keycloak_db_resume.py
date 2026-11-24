"""Tests for the narrow dedicated PostgreSQL config repair."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "db_resume", Path(__file__).resolve().parents[1] / "ops/admin-scripts/stage2_12_keycloak_db_resume.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class LoopbackLiteralTest(unittest.TestCase):
    def test_bare_address(self):
        raw = b"port = 15432\nlisten_addresses = 127.0.0.1 # loopback\nshared_buffers = 128MB\n"
        fixed, count = module.quote_loopback(raw)
        self.assertEqual(count, 1)
        self.assertEqual(fixed, raw.replace(b"= 127.0.0.1", b"= '127.0.0.1'"))

    def test_no_other_value_changed(self):
        for raw in (b"listen_addresses = '127.0.0.1'\n", b"listen_addresses = '*'\n",
                    b"#listen_addresses = 127.0.0.1\n", b"listen_addresses = 127.0.0.10\n"):
            self.assertEqual(module.quote_loopback(raw), (raw, 0))

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "MULTIPLE_LOOPBACK_SETTINGS"):
            module.quote_loopback(b"listen_addresses=127.0.0.1\nlisten_addresses=127.0.0.1\n")
