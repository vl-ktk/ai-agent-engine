"""Offline contract checks for the dedicated local Keycloak candidate."""
from pathlib import Path
import unittest
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("kc_local", ROOT / "ops/admin-scripts/stage2_12_keycloak_local.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class KeycloakLocalConfigTest(unittest.TestCase):
    def test_local_config(self):
        config = dict(line.split("=", 1) for line in (ROOT / "infra/keycloak/local-keycloak.conf").read_text().splitlines()
                      if line and not line.startswith("#"))
        self.assertEqual(config["db-url"], "jdbc:postgresql://127.0.0.1:15432/aekeycloak")
        self.assertEqual(config["hostname"], "https://127.0.0.1:18443")
        self.assertEqual(config["http-host"], "127.0.0.1")
        self.assertEqual(config["http-enabled"], "false")
        self.assertNotIn("db-password", config)

    def test_service_contract(self):
        service = (ROOT / "infra/keycloak/ae-keycloak.service").read_text()
        self.assertIn("User=ae-keycloak", service)
        self.assertIn("Requires=postgresql@17-aekeycloak.service", service)
        self.assertIn("start --optimized", service)
        self.assertNotIn("start-dev", service)

    def test_password_format(self):
        first, second = module.database_password(), module.database_password()
        self.assertRegex(first, r"^[a-f0-9]{64}$")
        self.assertNotEqual(first, second)
