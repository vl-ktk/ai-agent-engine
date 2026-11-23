"""WEB-18: strict sanitized disclosure receipts and one-click invariants."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest

FILE=(Path(__file__).resolve().parents[1] /
      "ops/admin-scripts/web18_gpt2_sidebar_disclosure.py")
SPEC=importlib.util.spec_from_file_location("web18_gpt2_sidebar_disclosure",FILE)
assert SPEC is not None and SPEC.loader is not None
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def row(**updates):
    data={
        "status":"PROJECT_ROW_REVEALED",
        "click_attempted":True,
        "temporary_tab_opened":True,
        "temporary_tab_closed":True,
        "original_tabs_preserved":True,
        "one_context":True,
        "project_editor_ready":True,
        "login_or_challenge":False,
        "sidebar_disclosure_candidates":0,
        "project_section_candidates":1,
        "owner_project_anchors_before":0,
        "owner_project_anchors_after":1,
        "project_row_button_candidates":1,
    }
    data.update(updates)
    return data


def encoded(item):
    return ("WEB18_GPT2_SIDEBAR_DISCLOSURE_CHILD "+
            json.dumps(item,separators=(",",":"))+"\n").encode()


class GPT2SidebarDisclosureTests(unittest.TestCase):
    def test_sanitized_receipt(self):
        self.assertEqual(mod.parse_child(encoded(row())),row())

    def test_no_click_with_existing_link(self):
        x=row(status="PROJECT_LINK_ALREADY_VISIBLE",
              click_attempted=False,
              owner_project_anchors_before=1,
              owner_project_anchors_after=0)
        self.assertFalse(mod.parse_child(encoded(x))["click_attempted"])

    def test_private_url_or_unexpected_data_refused(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            mod.parse_child(encoded(row(private_url="https://chatgpt.com/c/secret")))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            mod.parse_child(encoded(row(project_row_button_candidates=100)))

    def test_wrong_shape_and_status_refused(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            mod.parse_child(b"other "+encoded(row()))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            mod.parse_child(encoded(row(status="SEND_DONE")))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            mod.parse_child(encoded(row(click_attempted="True")))

    def test_reviewed_child_no_message_send_or_draft_access(self):
        child=mod.CHILD
        self.assertIn('ctx.new_page()',child)
        self.assertIn('temp.close()',child)
        self.assertIn('buttons.nth(index).click(timeout=4000)',child)
        self.assertNotIn('.fill(',child)
        self.assertNotIn('send_button(',child)
        self.assertNotIn('inner_text(',child)
        self.assertNotIn('chat_history',child)
        self.assertNotIn('message_send(',child)


if __name__=="__main__":
    unittest.main()
