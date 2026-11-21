"""A candidate CDP wheel must not mutate the active Netcup controller."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_stage_cdp_release.py"
spec = importlib.util.spec_from_file_location("web18_stage_cdp_release", SCRIPT)
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class CandidateStageTests(unittest.TestCase):
    def test_release_switch_is_never_accepted_before_preflight(self):
        with patch.object(stage.os, "readlink", return_value="releases/" + "b" * 40), \
                patch.object(stage.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                stage._unchanged()
            run.assert_not_called()

    def test_admin_request_requires_exact_previous_release(self):
        with patch.object(stage.os, "geteuid", return_value=0), \
                patch.dict(stage.os.environ, {
                    "AE_SOURCE_SHA": "a" * 40, "AE_EXPECTED_CURRENT": "b" * 40,
                    "AE_REQUEST_ID": "a" * 32, "AE_REQUEST_SHA": "a" * 40,
                    "AE_EVIDENCE": "/root/evidence",
                }), patch.object(stage, "_unchanged") as preflight:
            with self.assertRaisesRegex(RuntimeError, "authenticated"):
                stage.main()
            preflight.assert_not_called()

    def test_low_disk_space_blocks_before_installer_runs(self):
        with patch.object(stage.os, "geteuid", return_value=0), \
                patch.dict(stage.os.environ, {
                    "AE_SOURCE_SHA": "a" * 40,
                    "AE_EXPECTED_CURRENT": stage.EXPECTED,
                    "AE_REQUEST_ID": "a" * 32,
                    "AE_REQUEST_SHA": "a" * 40,
                    "AE_EVIDENCE": "/root/evidence",
                }), patch.object(stage, "_unchanged"), \
                patch.object(stage.pwd, "getpwnam", return_value=Mock(pw_uid=1000)), \
                patch.object(stage, "_schema", return_value=14), \
                patch.object(stage.shutil, "disk_usage", return_value=Mock(free=10)), \
                patch.object(stage.importlib.util, "spec_from_file_location") as loader:
            with self.assertRaisesRegex(RuntimeError, "space"):
                stage.main()
            loader.assert_not_called()


if __name__ == "__main__":
    unittest.main()
