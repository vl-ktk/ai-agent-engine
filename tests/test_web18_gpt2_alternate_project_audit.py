"""WEB-18 alternate Project root read-only probe tests."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

LINUX=sys.platform.startswith("linux")
if LINUX:
  FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_alternate_project_audit.py"
  SPEC=importlib.util.spec_from_file_location("web18_gpt2_alternate_project_audit",FILE)
  assert SPEC is not None and SPEC.loader is not None
  m=importlib.util.module_from_spec(SPEC)
  SPEC.loader.exec_module(m)


@unittest.skipUnless(LINUX,"owner Netcup read-only Linux CDP probe")
class AlternateProjectEntryTests(unittest.TestCase):
    def reply(self,**overrides):
        result={
           "status":"ALTERNATE_PROJECT_CLEAN_COMPOSER",
           "temporary_tab_opened":True,
           "temporary_tab_closed":True,
           "original_tabs_preserved":True,
           "exact_owner_project":True,
           "login_ui":False,
           "challenge_ui":False,
           "editor_visible":True,
           "editor_empty":True,
           "editor_in_main":True,
           "new_chat_control_count":1,
        }
        result.update(overrides)
        return (b"WEB18_GPT2_ALT_ENTRY_CHILD "+
                json.dumps(result).encode()+b"\n")

    def test_sanitized_receipt_passes(self):
        result=m.parse_child(self.reply())
        self.assertTrue(result["editor_empty"])
        self.assertEqual(result["status"],"ALTERNATE_PROJECT_CLEAN_COMPOSER")
        self.assertNotIn("chat_id",result)

    def test_unknown_status_and_private_keys_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_OUTPUT_HOLD"):
            m.parse_child(self.reply(status="OWNER_MESSAGE_SENT"))
        payload=json.loads(self.reply().split(b" ",1)[1])
        payload["private_url"]="https://chatgpt.com/private"
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_OUTPUT_HOLD"):
            m.parse_child(b"WEB18_GPT2_ALT_ENTRY_CHILD "+
                          json.dumps(payload).encode()+b"\n")

    def test_wrong_bool_and_counts_refused(self):
        with self.assertRaises(RuntimeError):
            m.parse_child(self.reply(editor_empty=1))
        with self.assertRaises(RuntimeError):
            m.parse_child(self.reply(new_chat_control_count=100))

    def test_probe_cannot_send_or_read_chat_output(self):
        src=m.PROBE
        self.assertIn("ctx.new_page()",src)
        self.assertIn("temp.goto(base",src)
        self.assertIn("temp.close()",src)
        self.assertIn('WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")',src)
        self.assertNotIn("button.click(",src)
        self.assertNotIn("editor.fill(",src)
        self.assertNotIn("message_send(",src)
        self.assertNotIn("inner_text(",src)
        self.assertNotIn("new_chat_url",src)

    def test_source_only_readonly_and_no_db_writer(self):
        src=FILE.read_text(encoding="utf-8")
        self.assertNotIn("sqlite3.connect(",src)
        self.assertNotIn("SQLiteTaskStore(",src)
        self.assertIn('"browser_send":False',src)
        self.assertIn('"sqlite_modified":False',src)


if __name__=="__main__":
    unittest.main()
