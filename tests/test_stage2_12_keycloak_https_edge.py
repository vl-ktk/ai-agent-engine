"""Offline contract tests for the dedicated HTTPS-only edge."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("edge", Path(__file__).resolve().parents[1] /
    "ops/admin-scripts/stage2_12_keycloak_https_edge.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class KeycloakHttpsEdgeTest(unittest.TestCase):
    def test_config(self):
        conf = module.render_config("8.8.8.8")
        self.assertIn("bind 8.8.8.8", conf)
        self.assertIn("profile shortlived", conf)
        self.assertIn("disable_http_challenge", conf)
        self.assertIn("auto_https disable_redirects", conf)
        self.assertIn("admin off", conf)
        self.assertIn("respond 404", conf)
        self.assertNotIn("reverse_proxy", conf)

    def test_reject_nonpublic(self):
        for ip in ("127.0.0.1", "192.168.1.1", "192.0.2.1", "0.0.0.0", "10.0.0.1"):
            with self.subTest(ip=ip), self.assertRaises(RuntimeError):
                module.render_config(ip)

    def test_exact_binding(self):
        for address in ("8.8.8.8", "[::ffff:8.8.8.8]"):
            self.assertTrue(module.verify_binding([f"LISTEN 0 4096 {address}:443 *:*"], "8.8.8.8"))
        for address in ("*", "0.0.0.0", "[::]", "8.8.4.4"):
            self.assertFalse(module.verify_binding([f"LISTEN 0 4096 {address}:443 *:*"], "8.8.8.8"))
        self.assertFalse(module.verify_binding([], "8.8.8.8"))

    def test_service_contract(self):
        unit = module.render_unit()
        self.assertIn("DynamicUser=true", unit)
        self.assertIn("StateDirectoryMode=0700", unit)
        self.assertIn("AmbientCapabilities=CAP_NET_BIND_SERVICE", unit)
        self.assertNotIn("User=root", unit)
