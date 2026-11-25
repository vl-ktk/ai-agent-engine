"""Purge preflight only: never touch actual system services or data."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

path = Path(__file__).resolve().parents[1] / "ops/admin-scripts/stage2_12_retire_keycloak_phase2.py"
spec = importlib.util.spec_from_file_location("purge_keycloak", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PurgePreflightTests(unittest.TestCase):
    row = "17 aekeycloak 15432 down postgres /var/lib/postgresql/17/aekeycloak /var/log/postgresql/postgresql-17-aekeycloak.log"

    def test_exact_stopped_cluster(self):
        mod.validate_cluster([self.row, "17 other 5432 online postgres /other /log"])

    def test_online_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "DEDICATED_CLUSTER_PATH_HOLD"):
            mod.validate_cluster([self.row.replace("down", "online")])

    def test_wrong_data_path_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "DEDICATED_CLUSTER_PATH_HOLD"):
            mod.validate_cluster([self.row.replace(str(mod.PGDATA), "/unrelated")])

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "DEDICATED_CLUSTER_COUNT_HOLD"):
            mod.validate_cluster([self.row, self.row])

    def test_missing_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "DEDICATED_CLUSTER_COUNT_HOLD"):
            mod.validate_cluster([])

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            target = root / "target"
            target.mkdir()
            link = root / "link"
            link.symlink_to(target)
            with self.assertRaisesRegex(RuntimeError, "TARGET_SYMLINK_HOLD"):
                mod.validate_target(link, directory=True, required=True)

    def test_file_not_directory(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d).resolve() / "file"
            path.touch()
            with self.assertRaisesRegex(RuntimeError, "TARGET_TYPE_HOLD"):
                mod.validate_target(path, directory=True, required=True)
