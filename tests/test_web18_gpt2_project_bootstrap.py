"""Synthetic owner Project tab bootstrap checks; never opens Chromium."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock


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
        self.assertTrue(d["origin_valid"])
        self.assertTrue(d["project_route"])
        self.assertTrue(d["app_root_present"])
        self.assertTrue(d["editor_visible"])
        self.assertFalse(d["challenge_detected"])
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

    def test_existing_project_tab_is_not_duplicated_when_unready(self):
        project = "https://chatgpt.com/g/g-p-test-project/project"
        chat = "https://chatgpt.com/g/g-p-test-project/c/1234"
        pages = [
            {"id":"project-old","url":project},
            {"id":"chat-old","url":chat},
        ]
        opener = mock.Mock()
        providers = {
            "web18_owner_route_preflight": SimpleNamespace(
                pinned_ack=lambda:(project + "?utm_source=chatgpt.com",chat),
                owner_config=lambda:{
                    "owner_id":"vl-ktk","project_id":"ai-agent-engine",
                    "allowed_url_prefixes":[
                        "https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine/"
                    ],
                }),
            "web18_verify_owner_chat_url": SimpleNamespace(
                ui_ready=lambda _s,_p:True,
                open_one_chat_tab=opener),
            "web18_verify_browser_session": SimpleNamespace(
                local_pages=lambda:pages),
            "web18_gpt2_candidate_audit": SimpleNamespace(
                PREFIX="https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine/",
                inspect_route_rows=lambda:[],
                classify=lambda *_args,**_kwargs:{
                    "registered_owner_routes":1,
                    "gpt1_route_registered":True,
                    "gpt2_route_registered":False,
                    "unregistered_project_chat_tabs":0,
                }),
            "web18_live_tab_route": SimpleNamespace(
                target_project_url=lambda u:u == project),
        }
        out = io.StringIO()
        with (mock.patch.object(m,"baseline"),
              mock.patch.object(m,"helper",side_effect=providers.get),
              mock.patch.object(m,"read_ui",return_value={"ready":False}),
              redirect_stdout(out)):
            m.main()
        result=json.loads(out.getvalue().split(" ",1)[1])
        self.assertEqual(result["status"],
                         "EXISTING_PROJECT_UI_HOLD_NO_NEW_TAB")
        self.assertFalse(result["new_tab_created"])
        self.assertFalse(result["browser_send"])
        opener.assert_not_called()

    def test_incomplete_or_inaccessible_ui_holds(self):
        h=SimpleNamespace(safe_target=lambda p:None,
                          probe_ui=lambda v:self.facts())
        self.assertIsNone(m.read_ui(h,None,{"id":"bad"}))
        h=SimpleNamespace(safe_target=lambda p:"ws",
                          probe_ui=lambda v:{"valid_origin":True})
        self.assertIsNone(m.read_ui(h,None,{"id":"bad"}))


if __name__ == "__main__":
    unittest.main()
