"""Synthetic owner Project tab bootstrap checks; never opens Chromium."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_gpt2_project_bootstrap.py"
SPEC = importlib.util.spec_from_file_location("web18_gpt2_project_bootstrap",FILE)
assert SPEC is not None and SPEC.loader is not None
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class GPT2ProjectBootstrapTests(unittest.TestCase):
    def test_inventory_exact_unique_tabs(self):
        rows=[{"id":"p1","url":"https://example.com"},
              {"id":"p2","url":"https://example.com/2"}]
        self.assertEqual(len(m.inventory(rows)),2)
        with self.assertRaisesRegex(RuntimeError,"OWNER_TAB_DUPLICATE_HOLD"):
            m.inventory([rows[0],rows[0]])
        with self.assertRaisesRegex(RuntimeError,"OWNER_TAB_INVENTORY_HOLD"):
            m.inventory([{"id":"p1"}])

    def facts(self):
        return {
            "valid_origin":True,"project_route":True,
            "app_root_present":True,"generic_editor_visible":True,
            "composer_visible":False,"auth_route":False,
            "title_challenge":False,"challenge_marker_present":False,
            "login_button_visible":False,
            "new_chat_named_controls":1,
            "new_chat_testid_controls":0,
            "project_new_chat_links":1,
        }

    def test_ready_owner_project_ui(self):
        h=SimpleNamespace(safe_target=lambda p:"ws-valid",
                          probe_ui=lambda v:self.facts())
        d=m.read_ui(h,None,{"id":"new"})
        self.assertTrue(d["ready"])
        self.assertEqual(d["named_new_chat_controls"],1)
        self.assertEqual(d["project_new_chat_links"],1)

    def test_auth_challenge_and_unready_editor_holds(self):
        for marker in ("auth_route","title_challenge",
                       "challenge_marker_present","login_button_visible"):
            facts=self.facts()
            facts[marker]=True
            h=SimpleNamespace(safe_target=lambda p:"ws",
                              probe_ui=lambda v:facts)
            self.assertFalse(m.read_ui(h,None,{"id":"new"})["ready"])
        facts=self.facts()
        facts["generic_editor_visible"]=False
        h=SimpleNamespace(safe_target=lambda p:"ws",
                          probe_ui=lambda v:facts)
        self.assertFalse(m.read_ui(h,None,{"id":"new"})["ready"])

    def test_incomplete_or_inaccessible_ui_holds(self):
        h=SimpleNamespace(safe_target=lambda p:None,
                          probe_ui=lambda v:self.facts())
        self.assertIsNone(m.read_ui(h,None,{"id":"bad"}))
        h=SimpleNamespace(safe_target=lambda p:"ws",
                          probe_ui=lambda v:{"valid_origin":True})
        self.assertIsNone(m.read_ui(h,None,{"id":"bad"}))


if __name__ == "__main__":
    unittest.main()
