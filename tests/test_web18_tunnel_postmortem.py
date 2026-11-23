"""Ensure WEB-18 postmortem cannot display raw tunnel logs or tokens."""
from pathlib import Path
import importlib.util
import unittest

PATH = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_tunnel_postmortem.py"
spec = importlib.util.spec_from_file_location("web18_tunnel_postmortem", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SafeSystemdPostmortemTests(unittest.TestCase):
    def test_whitelist_systemd_properties_and_no_raw_config(self):
        raw = ("ActiveState=failed\nSubState=failed\nResult=exit-code\n"
               "ExecMainStatus=1\nNRestarts=3\n"
               "Environment=SUPER_SECRET_TOKEN\n"
               "ExecStart=--api-key sk-private\n"
               "UnitFileState=disabled\n")
        safe = module.safe_properties(raw)
        self.assertEqual(safe, {"ActiveState": "failed", "SubState": "failed",
                                "Result": "exit-code", "ExecMainStatus": 1,
                                "NRestarts": 3, "UnitFileState": "disabled"})
        self.assertNotIn("private", repr(safe))

    def test_journal_categories_no_raw_lines_or_secrets(self):
        raw = ("failed to connect to service using sk-SENSITIVE_KEY\n"
               "failed to parse config at /private/location\n"
               "api token: sk-SENSITIVE_KEY\n"
               "process: permission denied on /private/location\n"
               "unknown flag: --mystery (secret sk-SENSITIVE_KEY)\n")
        cats = module.safe_journal_categories(raw)
        self.assertEqual(cats, {
            "CONNECTIVITY": 1, "CONFIG_PARSE": 1,
            "FILE_ACCESS_DENIED": 1, "CLI_USAGE": 1})
        self.assertNotIn("SENSITIVE_KEY", repr(cats))
        self.assertNotIn("/private", repr(cats))

    def test_numeric_overflow_and_unsafe_strings(self):
        safe = module.safe_properties(
            "NRestarts=123456789\nExecMainStatus=2\n"
            "Result=sk-private\nActiveState=inactive\n")
        self.assertEqual(safe, {
            "ExecMainStatus": 2, "Result": "unknown",
            "ActiveState": "inactive"})
