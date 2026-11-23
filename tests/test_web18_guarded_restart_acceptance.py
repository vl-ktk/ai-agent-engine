"""Offline defensive tests for exact one-shot WEB-18 restart acceptance."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest


@unittest.skipUnless(os.name == "posix", "Linux owner-admin service only")
class GuardedRestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = (Path(__file__).resolve().parents[1] / "ops/admin-scripts"
                / "web18_guarded_restart_acceptance.py")
        spec = importlib.util.spec_from_file_location("web18_guarded_restart_acceptance", path)
        assert spec and spec.loader
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "tasks.sqlite"
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE web18_sessions(task_id TEXT, expires REAL, state TEXT)")
            con.execute("CREATE TABLE web18_commands(task_id TEXT, operation_id TEXT,"
                        "command TEXT, outcome TEXT)")
            con.execute("INSERT INTO web18_sessions VALUES(?,?,?)",
                        (self.module.EXPECTED_TASK,time.time()+3600,"active"))
            con.executemany("INSERT INTO web18_commands VALUES(?,?,?,?)", [
                (self.module.EXPECTED_TASK,self.module.OPEN_OP,
                 "browser_open_tab","returned"),
                (self.module.EXPECTED_TASK,self.module.CLOSE_OP,
                 "browser_close_tab","returned")])
        return db

    def test_readonly_pre_and_post_hold_and_exact_replay_receipts(self):
        db = self.fixture()
        before = self.module.read_task_state(db)
        self.module.validate_pre(*before,time.time())
        with sqlite3.connect(db) as con:
            con.execute("UPDATE web18_sessions SET state='hold'")
        after = self.module.read_task_state(db)
        self.module.validate_post(*after,before)
        self.assertEqual(len(after[1]),2)

    def test_restart_does_not_pass_if_session_not_held(self):
        db = self.fixture()
        before = self.module.read_task_state(db)
        with self.assertRaisesRegex(RuntimeError,"NOT_FAIL_CLOSED"):
            self.module.validate_post(*before,before)

    def test_changed_command_or_expiry_fails_closed(self):
        db = self.fixture()
        before = self.module.read_task_state(db)
        with sqlite3.connect(db) as con:
            con.execute("UPDATE web18_sessions SET state='hold', expires=expires+100")
            con.execute("INSERT INTO web18_commands VALUES(?,?,?,?)",
                        (self.module.EXPECTED_TASK, "unexpected_replay",
                         "browser_click", "returned"))
        after = self.module.read_task_state(db)
        with self.assertRaisesRegex(RuntimeError,"NOT_FAIL_CLOSED"):
            self.module.validate_post(*after,before)
        with sqlite3.connect(db) as con:
            con.execute("UPDATE web18_sessions SET expires=?", (before[0][0][1],))
        after = self.module.read_task_state(db)
        with self.assertRaisesRegex(RuntimeError,"COMMAND_JOURNAL_CHANGED"):
            self.module.validate_post(*after,before)

    def test_unknown_or_other_task_blocks_restart(self):
        db = self.fixture()
        with sqlite3.connect(db) as con:
            con.execute("UPDATE web18_commands SET outcome='unknown' WHERE operation_id=?",
                        (self.module.CLOSE_OP,))
        with self.assertRaisesRegex(RuntimeError,"COMMAND_RECEIPT_HOLD"):
            self.module.validate_pre(*self.module.read_task_state(db),time.time())
        with sqlite3.connect(db) as con:
            con.execute("UPDATE web18_commands SET outcome='returned'")
            con.execute("UPDATE web18_sessions SET task_id='task_foreign'")
        with self.assertRaisesRegex(RuntimeError,"UNEXPECTED_OWNER_TASK"):
            self.module.validate_pre(*self.module.read_task_state(db),time.time())

    def test_restart_unit_baseline_needs_active_chrome_and_enabled_transports(self):
        flags = {
            self.module.MCP: {"active":True,"enabled":True},
            self.module.TUNNEL: {"active":True,"enabled":True},
            self.module.CHROME: {"active":True,"enabled":False},
        }
        self.assertTrue(self.module.unit_ready_for_mcp_restart(flags))
        flags[self.module.MCP]["enabled"] = False
        self.assertFalse(self.module.unit_ready_for_mcp_restart(flags))
        flags[self.module.MCP]["enabled"] = True
        flags[self.module.TUNNEL]["active"] = False
        self.assertFalse(self.module.unit_ready_for_mcp_restart(flags))
        flags[self.module.TUNNEL]["active"] = True
        flags[self.module.CHROME]["active"] = False
        self.assertFalse(self.module.unit_ready_for_mcp_restart(flags))

    def test_scope_systemctl_only_mcp_restart(self):
        with self.assertRaisesRegex(ValueError,"UNREVIEWED_SYSTEMCTL_OPERATION"):
            self.module.systemctl("disable",self.module.MCP)
        with self.assertRaisesRegex(ValueError,"ONLY_MCP_MAY_RESTART"):
            self.module.systemctl("restart",self.module.TUNNEL)
        with self.assertRaisesRegex(ValueError,"UNREVIEWED_UNIT"):
            self.module.systemctl("is-active","ssh.service")


if __name__ == "__main__":
    unittest.main()
