from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'ops/admin-scripts/stage2_14_dispatcher_backup.py'
TABLES = ('ae_chatgpt_routes', 'ae_task_assignments', 'ae_task_capabilities',
          'ae_task_chains', 'ae_capability_dispatch', 'ae_chain_offer_receipts')


@unittest.skipUnless(os.name == 'posix', 'private POSIX backup')
class DispatcherBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'tasks.sqlite'
        self.dest = self.root / 'snapshot'
        self.writer = sqlite3.connect(self.source)
        self.addCleanup(self.writer.close)
        self.writer.execute('PRAGMA journal_mode=WAL')
        for table in TABLES:
            self.writer.execute(f'CREATE TABLE {table} (id INTEGER PRIMARY KEY, value TEXT)')
            self.writer.execute(f'INSERT INTO {table} VALUES (1, ?)', ('private fixture',))
        self.writer.commit()
        self.assertTrue(SCRIPT.is_file(), 'dispatcher backup helper is missing')
        spec = importlib.util.spec_from_file_location('dispatcher_backup', SCRIPT)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_committed_wal_data_restores_without_uncommitted_row(self):
        self.writer.execute("INSERT INTO ae_task_chains VALUES (2, 'uncommitted')")
        receipt = self.mod.snapshot(self.source, self.dest)
        self.assertEqual(receipt['integrity'], 'ok')
        self.assertEqual(receipt['restore_integrity'], 'ok')
        self.assertEqual(receipt['table_counts']['ae_task_chains'], 1)
        self.assertEqual(set(receipt['table_counts']), set(TABLES))
        copy = self.dest / 'tasks.sqlite'
        self.assertEqual(receipt['sha256'], hashlib.sha256(copy.read_bytes()).hexdigest())
        self.assertEqual(json.loads((self.dest / 'manifest.json').read_text()), receipt)
        self.assertNotIn('private fixture', json.dumps(receipt))
        with closing(sqlite3.connect(copy)) as db:
            self.assertEqual(db.execute('SELECT * FROM ae_task_chains').fetchall(), [(1, 'private fixture')])
        self.assertEqual(self.writer.execute('SELECT count(*) FROM ae_task_chains').fetchone(), (2,))
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o700)
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)

    def test_missing_schema_does_not_publish_manifest(self):
        self.writer.execute('DROP TABLE ae_task_chains')
        self.writer.commit()
        with self.assertRaises(RuntimeError):
            self.mod.snapshot(self.source, self.dest)
        self.assertFalse((self.dest / 'manifest.json').exists())

    def test_existing_destination_is_never_replaced(self):
        self.dest.mkdir()
        marker = self.dest / 'tasks.sqlite'
        marker.write_bytes(b'prior backup')
        with self.assertRaises(FileExistsError):
            self.mod.snapshot(self.source, self.dest)
        self.assertEqual(marker.read_bytes(), b'prior backup')

    def test_missing_source_is_not_created(self):
        missing = self.root / 'missing.sqlite'
        with self.assertRaises((FileNotFoundError, sqlite3.OperationalError)):
            self.mod.snapshot(missing, self.dest)
        self.assertFalse(missing.exists())
        self.assertFalse((self.dest / 'manifest.json').exists())

    def test_release_metadata_is_recorded(self):
        release = {'version': '0.3.75a0', 'addon': 'a' * 40,
                   'rollback': 'b' * 40, 'core': 'c' * 40}
        receipt = self.mod.snapshot(self.source, self.dest, release_check=lambda: release)
        self.assertEqual(receipt['release'], release)

    def test_release_drift_prevents_publication(self):
        states = iter(({'addon': 'a' * 40}, {'addon': 'b' * 40}))
        with self.assertRaisesRegex(RuntimeError, 'release changed'):
            self.mod.snapshot(self.source, self.dest, release_check=lambda: next(states))
        self.assertFalse((self.dest / 'manifest.json').exists())

    def test_public_backup_parent_is_refused(self):
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.mod.snapshot(self.source, self.dest)
        self.assertFalse(self.dest.exists())

    def test_release_guard_rejects_wrong_current_pointer(self):
        root = self.root / 'releases-root'
        core = 'c' * 40
        addon = 'a' * 40
        rollback = 'b' * 40
        for base, releases, current in ((root, (core,), core),
                                         (root / 'web18-mcp', (addon, rollback), addon)):
            for release in releases:
                (base / 'releases' / release).mkdir(parents=True)
            (base / 'current').symlink_to('releases/' + current)
        expected = {'version': '0.3.75a0', 'addon': addon, 'rollback': rollback, 'core': core}
        self.assertEqual(self.mod.release_state(root, expected, uid=os.geteuid()), expected)
        (root / 'web18-mcp/current').unlink()
        (root / 'web18-mcp/current').symlink_to('releases/' + rollback)
        with self.assertRaises(RuntimeError):
            self.mod.release_state(root, expected, uid=os.geteuid())

    def test_release_guard_requires_retained_rollback(self):
        root = self.root / 'releases-root'
        core = 'c' * 40
        addon = 'a' * 40
        rollback = 'b' * 40
        for base, current in ((root, core), (root / 'web18-mcp', addon)):
            (base / 'releases' / current).mkdir(parents=True)
            (base / 'current').symlink_to('releases/' + current)
        expected = {'version': '0.3.75a0', 'addon': addon, 'rollback': rollback, 'core': core}
        with self.assertRaises((RuntimeError, FileNotFoundError)):
            self.mod.release_state(root, expected, uid=os.geteuid())

    def test_insufficient_disk_space_refuses_before_creating_snapshot(self):
        # Simulate a nearly full volume without filling the actual test disk.
        with patch.object(self.mod.os, 'statvfs', return_value=SimpleNamespace(
                f_bavail=1, f_frsize=4096)):
            with self.assertRaisesRegex(RuntimeError, 'insufficient backup space'):
                self.mod.snapshot(self.source, self.dest)
        self.assertFalse(self.dest.exists())

    def test_disk_space_loss_during_backup_does_not_publish_manifest(self):
        plenty = SimpleNamespace(f_bavail=1_000_000, f_frsize=4096)
        low = SimpleNamespace(f_bavail=1, f_frsize=4096)
        with patch.object(self.mod.os, 'statvfs', side_effect=(plenty, plenty, low)):
            with self.assertRaisesRegex(RuntimeError, 'insufficient backup space'):
                self.mod.snapshot(self.source, self.dest)
        self.assertFalse((self.dest / 'manifest.json').exists())
