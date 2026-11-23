"""WEB-18: privacy/safety test for temporary owner Project row audit."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest

FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_fresh_project_row_audit.py"
SPEC=importlib.util.spec_from_file_location("web18_gpt2_fresh_project_row_audit",FILE)
assert SPEC and SPEC.loader
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

CONTROL=dict(plus_icon=True,new_chat_label=False,menu_icon=False,
             disabled=False,nav_member=True,project_label=False,
             has_href=False)

def receipt(**updates):
    x=dict(
        status="EXACT_PROJECT_ROW_PLUS_FOUND",one_context=True,
        temporary_tab_opened=True,temporary_tab_closed=True,
        original_tabs_preserved=True,project_page_ready=True,
        exact_owner_anchor_count=1,project_anchor_in_nav=True,
        row_button_count=1,nearest_depth=2,plus_candidate_count=1,
        new_chat_label_count=0,menu_candidate_count=0,
        global_button_count=1,button_details=[dict(CONTROL)]
    )
    x.update(updates)
    return x

def encode(d):
    return ("WEB18_GPT2_FRESH_ROW_CHILD "+json.dumps(d,separators=(",",":"))+"\n").encode()


class ProjectFreshRowAuditTests(unittest.TestCase):
    def test_strict_sanitized_receipt(self):
        self.assertEqual(mod.parsed(encode(receipt())),receipt())

    def test_menu_button_not_accepted_by_live_status(self):
        r=receipt(status="NO_UNAMBIGUOUS_PROJECT_ROW_PLUS",
                  plus_candidate_count=0,menu_candidate_count=1,
                  button_details=[dict(CONTROL,plus_icon=False,
                                       menu_icon=True)])
        self.assertEqual(mod.parsed(encode(r))["status"],
                         "NO_UNAMBIGUOUS_PROJECT_ROW_PLUS")

    def test_no_private_raw_chat_url_allowed(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_FRESH_ROW_RECEIPT_HOLD"):
            mod.parsed(encode(receipt(url="https://chatgpt.com/c/private")))
        with self.assertRaisesRegex(RuntimeError,"OWNER_FRESH_ROW_RECEIPT_HOLD"):
            mod.parsed(encode(receipt(button_details=[
                dict(CONTROL,raw_label="owner sensitive text")
            ])))

    def test_limits_and_malformed_records_fail_closed(self):
        for bad in (
            receipt(row_button_count=2),
            receipt(exact_owner_anchor_count=100),
            receipt(button_details="not-list"),
            receipt(status="SENT"),
            receipt(temporary_tab_closed="yes"),
        ):
            with self.subTest(item=str(bad)[:100]):
                with self.assertRaisesRegex(RuntimeError,"OWNER_FRESH_ROW_RECEIPT_HOLD"):
                    mod.parsed(encode(bad))

    def test_source_has_zero_chat_message_mutations(self):
        child=mod.CHILD
        self.assertIn("ctx.new_page()",child)
        self.assertIn("temp.close()",child)
        self.assertNotIn(".fill(",child)
        self.assertNotIn(".click(",child)
        self.assertNotIn("send_button(",child)
        self.assertNotIn("inner_text(",child)
        self.assertNotIn("localStorage.",child)
        self.assertNotIn("sessionStorage.",child)


if __name__=="__main__":
    unittest.main()
