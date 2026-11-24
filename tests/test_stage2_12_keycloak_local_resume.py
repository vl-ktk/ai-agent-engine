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
