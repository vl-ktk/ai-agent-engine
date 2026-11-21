"""WEB-18 owner-admin prerequisite checks never masquerade as live ChatGPT."""

import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_netcup_readiness.py"
spec = importlib.util.spec_from_file_location("web18_netcup_readiness", SCRIPT)
readiness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readiness)


class Web18NetcupReadinessTests(unittest.TestCase):
    def test_release_requires_exact_sha_and_link(self):
        with patch.object(readiness.os, "readlink", return_value="releases/" + "a" * 40):
            readiness._live_release("a" * 40)
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                readiness._live_release("b" * 40)
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                readiness._live_release("a" * 39)

    def test_live_database_is_read_only_and_schema_checked(self):
        rows = iter(((readiness.SCHEMA_APPLICATION_ID,), (14,), ("ok",)))
        connection = Mock()
        connection.execute.side_effect = lambda sql: Mock(fetchone=lambda: next(rows))
        context = Mock()
        context.__enter__ = Mock(return_value=connection)
        context.__exit__ = Mock(return_value=False)
        with patch.object(readiness, "_require_private_file"), \
                patch.object(readiness.Path, "exists", return_value=False), \
                patch.object(readiness.sqlite3, "connect", return_value=context) as connect:
            self.assertEqual(readiness._task_schema(1000), 14)
            self.assertIn("mode=ro&immutable=1", connect.call_args.args[0])
            self.assertEqual([call.args[0] for call in connection.execute.call_args_list],
                             ["PRAGMA application_id", "PRAGMA user_version", "PRAGMA quick_check"])

    def test_reject_unknown_schema_without_mutation(self):
        rows = iter(((readiness.SCHEMA_APPLICATION_ID,), (16,), ("ok",)))
        connection = Mock()
        connection.execute.side_effect = lambda sql: Mock(fetchone=lambda: next(rows))
        context = Mock()
        context.__enter__ = Mock(return_value=connection)
        context.__exit__ = Mock(return_value=False)
        with patch.object(readiness, "_require_private_file"), \
                patch.object(readiness.Path, "exists", return_value=False), \
                patch.object(readiness.sqlite3, "connect", return_value=context):
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                readiness._task_schema(1000)

    def test_reject_unverified_scratch_restore_receipt(self):
        for output in ("{}", "not json", '{"verified":true,"scratch_restore":false,"snapshot_count":7}',
                       '{"verified":true,"scratch_restore":true,"snapshot_count":7,"secret":"x"}'):
            with self.subTest(output=output):
                with patch.object(readiness.subprocess, "run", return_value=Mock(returncode=0, stdout=output)):
                    with self.assertRaises(RuntimeError):
                        readiness._backup_restore(1000, 1000)

    def test_backup_runs_without_live_create_or_secret_output(self):
        with patch.object(readiness.subprocess, "run", return_value=Mock(
                returncode=0, stdout=json.dumps({
                    "verified": True, "scratch_restore": True, "snapshot_count": 7,
                }))) as run:
            self.assertEqual(readiness._backup_restore(1000, 1000), 7)
            argv = run.call_args.args[0]
            self.assertIn("restore_smoke", argv[-1])
            self.assertNotIn(".create(", argv[-1])
            self.assertTrue(run.call_args.kwargs["stderr"] is readiness.subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
