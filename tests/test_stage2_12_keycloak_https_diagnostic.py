import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("https_diag", Path(__file__).resolve().parents[1] /
    "ops/admin-scripts/stage2_12_keycloak_https_diagnostic.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class HttpsDiagnosticTest(unittest.TestCase):
    def test_fixed_categories(self):
        self.assertEqual(module.classify("TLS-ALPN-01: timeout during connect"),
                         ["ACME_CONNECTION", "ACME_TLS_ALPN"])
    def test_no_raw_values(self):
        self.assertEqual(module.classify("private example unclassified"), [])
    def test_certificate_success(self):
        self.assertEqual(module.classify("certificate obtained successfully"), ["CERT_OBTAINED"])
