"""Synthetic private-log postmortem checks; no live services."""
from pathlib import Path
import os
import runpy
import tempfile
import unittest

S = runpy.run_path(str(Path(__file__).resolve().parents[1]/'ops/admin-scripts/stage2_12_pilot_postmortem.py'))
L = runpy.run_path(str(Path(__file__).resolve().parents[1]/'ops/admin-scripts/web18_tunnel_private_log.py'))


@unittest.skipUnless(hasattr(os, 'getuid') and hasattr(os, 'O_NOFOLLOW'), 'POSIX file metadata')
class PilotPostmortemTests(unittest.TestCase):
    def test_fixed_codes_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'runtime.ndjson'
            path.write_text('{"level":"error","message":"managed runtime credentials request returned HTTP 404 private-marker"}\n')
            path.chmod(0o600)
            result = S['log_tail'](path, os.getuid(), L['categorize'])
            self.assertEqual(result['sample']['precise_supervisor_error_codes'], {'MANAGED_RUNTIME_HTTP_404': 1})
            self.assertNotIn('private-marker', repr(result))

    def test_missing_and_unsafe_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'runtime.ndjson'
            self.assertEqual(S['log_tail'](path, os.getuid(), L['categorize']), {'present': False})
            path.write_text('private-marker')
            path.chmod(0o644)
            self.assertEqual(S['log_tail'](path, os.getuid(), L['categorize']),
                             {'present': True, 'private_metadata_ok': False})
            self.assertNotIn('private-marker', repr(S['log_tail'](path, os.getuid(), L['categorize'])))

    def test_unrecognized_role_refused_before_io(self):
        with self.assertRaises(ValueError):
            S['inspect_role']('other', os.getuid(), None, None)
