"""Synthetic WEB-18 Project New chat control audit tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_new_chat_ui_audit.py"
SPEC=importlib.util.spec_from_file_location("web18_gpt2_new_chat_ui_audit",FILE)
assert SPEC is not None and SPEC.loader is not None
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def facts(**overrides):
    control={
        "in_main":True,"in_nav":False,
        "project_ancestor":True,"project_href":False,
        "outside_href":False,"exact_new_label":True,
        "project_label":False,"project_testid":True,
        "tag_kind":"button","disabled":False,"menu_ancestor":False,
    }
    data={
        "project_landing":True,"root_present":True,
        "main_present":True,"visible_editor_count":1,
        "editor_empty":True,"editor_in_main":True,
        "login_visible":False,"challenge_present":False,
        "title_challenge":False,
        "visible_new_chat_count":1,
        "controls":[control],
    }
    data.update(overrides)
    return data


class ProjectNewChatControlAuditTests(unittest.TestCase):
    def test_exact_project_control_accepted(self):
        self.assertEqual(mod.classify(facts()),
                         "PROJECT_SCOPED_NEW_CHAT_CONTROL_VERIFIED")

    def test_global_sidebar_new_chat_must_hold(self):
        item=dict(facts()["controls"][0])
        item.update(in_main=False,in_nav=True,project_ancestor=False,
                    project_testid=False)
        self.assertEqual(mod.classify(facts(controls=[item])),
                         "NEW_CHAT_CONTROL_GLOBAL_OR_UNVERIFIED")

    def test_non_project_url_and_disabled_controls_refused(self):
        item=dict(facts()["controls"][0])
        item["outside_href"]=True
        self.assertEqual(mod.classify(facts(controls=[item])),
                         "PROJECT_NEW_CHAT_CONTROL_UNSAFE")
        item["outside_href"]=False
        item["disabled"]=True
        self.assertEqual(mod.classify(facts(controls=[item])),
                         "PROJECT_NEW_CHAT_CONTROL_UNSAFE")

    def test_ambiguous_or_missing_button_holds(self):
        self.assertEqual(mod.classify(facts(
            visible_new_chat_count=0,controls=[])),
            "PROJECT_NEW_CHAT_CONTROL_AMBIGUOUS")
        ctrl=facts()["controls"][0]
        self.assertEqual(mod.classify(facts(
            visible_new_chat_count=2,controls=[ctrl,ctrl])),
            "PROJECT_NEW_CHAT_CONTROL_AMBIGUOUS")

    def test_draft_login_challenge_and_wrong_project_holds(self):
        for bad in [
            {"editor_empty":False},
            {"visible_editor_count":2},
            {"project_landing":False},
            {"root_present":False},
            {"login_visible":True},
            {"challenge_present":True},
            {"title_challenge":True},
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(mod.classify(facts(**bad)),
                  "PROJECT_UI_NOT_SAFE_FOR_NEW_CHAT")

    def test_unknown_schema_refused_not_laundered(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_CONTROL_SCHEMA_HOLD"):
            mod.classify({**facts(),"private_url":"secret"})
        with self.assertRaisesRegex(RuntimeError,"OWNER_CONTROL_SCHEMA_HOLD"):
            mod.classify(facts(visible_new_chat_count=200))
        item=dict(facts()["controls"][0])
        item["href"]="https://chatgpt.com/c/private"
        with self.assertRaisesRegex(RuntimeError,"OWNER_CONTROL_SCHEMA_HOLD"):
            mod.classify(facts(controls=[item]))


if __name__=="__main__":
    unittest.main()
