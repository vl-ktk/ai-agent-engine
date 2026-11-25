"""Disposable database checks and simulated pointer changes; no Netcup calls."""
import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

path=Path(__file__).resolve().parents[1]/"ops/admin-scripts/stage2_12_task_release_guard.py"
spec=importlib.util.spec_from_file_location("task_release_guard",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class DrainTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"tasks.sqlite"
        self.db=sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE ae_task_capabilities
            (owner_id TEXT,project_id TEXT,task_id TEXT,expires_at REAL,
            revoked INTEGER,completed_at REAL)""")
        self.db.commit()

    def grant(self, task, expires=200, revoked=0, done=None, owner="owner"):
        self.db.execute("INSERT INTO ae_task_capabilities VALUES(?,?,?,?,?,?)",
                        (owner,"project",task,expires,revoked,done))
        self.db.commit()

    def assignments(self):
        self.db.execute("""CREATE TABLE ae_task_assignments
            (owner_id TEXT,project_id TEXT,task_id TEXT,expires_at REAL)""")
        self.db.commit()

    def assign(self, task, expires=200):
        self.db.execute("INSERT INTO ae_task_assignments VALUES(?,?,?,?)",
                        ("owner","project",task,expires))
        self.db.commit()

    def check(self, direction):
        before=self.path.read_bytes()
        try:
            mod.check_drain(self.path,direction,now=100)
        finally:
            self.assertEqual(self.path.read_bytes(),before)

    def test_legacy_live_blocks_upgrade(self):
        self.grant("old")
        with self.assertRaisesRegex(RuntimeError,"LEGACY_GRANTS_ACTIVE"):
            self.check("upgrade")

    def test_expired_revoked_completed_legacy_are_safe(self):
        self.grant("expired",expires=100)
        self.grant("revoked",revoked=1)
        self.grant("done",done=90)
        self.check("upgrade")

    def test_existing_new_grant_not_legacy(self):
        self.assignments()
        self.assign("new")
        self.grant("new")
        self.check("upgrade")

    def test_cross_scope_not_mistaken_for_new(self):
        self.assignments()
        self.assign("same")
        self.grant("same",owner="other")
        with self.assertRaisesRegex(RuntimeError,"LEGACY_GRANTS_ACTIVE"):
            self.check("upgrade")

    def test_unissued_assignment_blocks_rollback(self):
        self.assignments()
        self.assign("unissued")
        with self.assertRaisesRegex(RuntimeError,"NEW_ASSIGNMENTS_PENDING"):
            self.check("rollback")

    def test_revoked_reissuable_assignment_blocks_rollback(self):
        self.assignments()
        self.assign("revoked")
        self.grant("revoked",revoked=1)
        with self.assertRaisesRegex(RuntimeError,"NEW_ASSIGNMENTS_PENDING"):
            self.check("rollback")

    def test_expired_and_completed_allow_rollback(self):
        self.assignments()
        self.assign("expired",expires=100)
        self.assign("done")
        self.grant("done",done=90)
        self.check("rollback")

    def test_missing_assignment_schema_refuses_rollback(self):
        with self.assertRaisesRegex(RuntimeError,"ASSIGNMENT_SCHEMA_HOLD"):
            self.check("rollback")

    def test_no_new_schema_before_ingress_can_rollback(self):
        self.check("rollback_before_ingress")

    def test_new_tasks_block_even_before_ingress(self):
        self.assignments()
        self.assign("new")
        with self.assertRaisesRegex(RuntimeError,"NEW_ASSIGNMENTS_PENDING"):
            self.check("rollback_before_ingress")

    def test_missing_database_not_created(self):
        p=self.path.with_name("missing.sqlite")
        with self.assertRaisesRegex(RuntimeError,"TASK_DB_HOLD"):
            mod.check_drain(p,"upgrade",now=100)
        self.assertFalse(p.exists())


class SwitchTests(unittest.TestCase):
    def run_switch(self, *, fail_local=False, fail_ingress=False, block=None):
        self.events=[]
        self.pointer="old"
        def swap(target):
            self.events.append(("swap",target))
            self.pointer=target
        def drain(direction):
            self.events.append(("drain",direction))
            if direction==block:
                raise RuntimeError("pending")
        def local(target):
            self.events.append(("local",target))
            if target=="new" and fail_local:
                raise RuntimeError("local failure")
        def ingress(target):
            self.events.append(("ingress",target))
            if target=="new" and fail_ingress:
                raise RuntimeError("ingress failure")
        mod.switch(old="old",new="new",stop=lambda:self.events.append("stop"),
            start_local=lambda:self.events.append("start-local"),
            start_ingress=lambda:self.events.append("start-ingress"),
            current=lambda:self.pointer,swap=swap,
            stopped_check=lambda:self.events.append("stopped"),
            drain=drain,verify_local=local,verify_ingress=ingress)

    def test_local_verified_before_ingress(self):
        self.run_switch()
        self.assertEqual(self.pointer,"new")
        self.assertLess(self.events.index(("local","new")),self.events.index("start-ingress"))

    def test_upgrade_hold_restores_original_without_swap(self):
        with self.assertRaisesRegex(RuntimeError,"pending"):
            self.run_switch(block="upgrade")
        self.assertEqual(self.pointer,"old")
        self.assertNotIn(("swap","new"),self.events)
        self.assertIn(("ingress","old"),self.events)

    def test_failed_local_check_rolls_back_after_drain(self):
        with self.assertRaisesRegex(RuntimeError,"local failure"):
            self.run_switch(fail_local=True)
        self.assertEqual(self.pointer,"old")
        self.assertLess(self.events.index(("drain","rollback_before_ingress")),
                        self.events.index(("swap","old")))

    def test_pending_new_tasks_prevent_rollback(self):
        with self.assertRaisesRegex(RuntimeError,"ROLLBACK_BLOCKED_NEW_SOURCE_RETAINED"):
            self.run_switch(fail_ingress=True,block="rollback")
        self.assertEqual(self.pointer,"new")
        self.assertNotIn(("swap","old"),self.events)
        self.assertEqual(self.events[-1],"stop")
        self.assertEqual(self.events.count(("local","new")),2)
