"""Real private file provisioning, no Netcup or production credentials."""
import json
import os
from pathlib import Path
import runpy
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1]/'ops/admin-scripts/stage2_12_provision_mailbox_credentials.py'


@unittest.skipUnless(sys.platform.startswith('linux'), 'POSIX private file metadata required')
class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.fn = runpy.run_path(str(SCRIPT))['provision']
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'credentials.json'
        self.owner = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        self.request = 'a'*32

    def provision(self):
        return self.fn(self.path, self.owner, self.request)

    def test_create_private_distinct_pair_and_repeat_preserves_bytes_inode(self):
        self.assertTrue(self.provision())
        before = self.path.read_bytes()
        info = self.path.stat()
        values = json.loads(before)
        self.assertEqual(set(values), {'gpt1','gpt2'})
        self.assertEqual([len(v) for v in values.values()], [43,43])
        self.assertNotEqual(values['gpt1'], values['gpt2'])
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
        self.assertEqual(info.st_nlink, 1)
        self.assertFalse(self.provision())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.path.stat().st_ino, info.st_ino)
        self.assertEqual(len(list(self.path.parent.iterdir())), 1)

    def test_bad_existing_file_never_rotates(self):
        self.path.write_text('{incomplete')
        self.path.chmod(0o600)
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.provision()
        self.assertEqual(self.path.read_bytes(), before)

    def test_symlink_and_hardlink_rejected(self):
        other = self.path.with_name('other')
        other.write_text(json.dumps({'gpt1':'a'*43,'gpt2':'b'*43}))
        other.chmod(0o600)
        self.path.symlink_to(other)
        with self.assertRaises(OSError):
            self.provision()
        self.path.unlink()
        os.link(other, self.path)
        with self.assertRaises(ValueError):
            self.provision()

    def test_unsafe_mode_rejected(self):
        self.provision()
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            self.provision()

    def test_staging_failure_leaves_no_partial_target(self):
        with patch('os.link', side_effect=OSError('synthetic failure')):
            with self.assertRaises(OSError):
                self.provision()
        self.assertFalse(self.path.exists())
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_bad_request_and_duplicate_rng_refused_before_file_creation(self):
        with self.assertRaises(ValueError):
            self.fn(self.path,self.owner,'../invalid')
        with patch('secrets.token_urlsafe', return_value='x'*43):
            with self.assertRaises(ValueError):
                self.provision()
        self.assertEqual(list(self.path.parent.iterdir()), [])
