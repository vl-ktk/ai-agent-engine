"""Bounded fixed-code journal diagnostics for local Keycloak."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("kc_resume", Path(__file__).resolve().parents[1] /
    "ops/admin-scripts/stage2_12_keycloak_local_resume.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class KeycloakLocalResumeTest(unittest.TestCase):
    def test_categories_only(self):
        self.assertEqual(module.classify_log("Failed at step CHDIR: Permission denied"),
                         ["CHDIR", "FILE_PERMISSION"])
    def test_no_raw_content(self):
        self.assertEqual(module.classify_log("unrecognized confidential value"), [])
    def test_db_auth(self):
        self.assertEqual(module.classify_log("FATAL: password authentication failed"),
                         ["DB_AUTH"])

    def test_ipv4_and_mapped_loopback(self):
        for address in ("127.0.0.1", "[::ffff:127.0.0.1]", "[::ffff:7f00:1]", "::ffff:127.0.0.1"):
            self.assertTrue(module.listener_is_private([
                f"LISTEN 0 4096 {address}:18443 *:*"]))

    def test_public_and_wildcard_never_accepted(self):
        good = "LISTEN 0 4096 127.0.0.1:18443 *:*"
        for address in ("*", "0.0.0.0", "[::]", "192.0.2.1",
                        "[::ffff:192.0.2.1]", "[::1]", "127.0.0.2"):
            bad = f"LISTEN 0 4096 {address}:18443 *:*"
            self.assertFalse(module.listener_is_private([good, bad]))
        self.assertFalse(module.listener_is_private([]))
        self.assertFalse(module.listener_is_private(["malformed"]))
        self.assertFalse(module.listener_is_private(["LISTEN 0 4096 127.0.0.1:8443 *:*"]))
