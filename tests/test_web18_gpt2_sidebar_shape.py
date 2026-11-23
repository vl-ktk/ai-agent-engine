"""Synthetic safe WEB-18 known Project sidebar DOM shape classifier tests."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import sys
import unittest

LINUX=sys.platform.startswith("linux")
if LINUX:
    FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_sidebar_shape.py"
    SPEC=importlib.util.spec_from_file_location("web18_gpt2_sidebar_shape",FILE)
    assert SPEC is not None and SPEC.loader is not None
    mod=importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(mod)

def example(**changes):
    data=dict(
        visible_navigation_count=1,navigation_dom_count=2,
        project_title_in_navigation_count=1,
        project_url_link_dom_count=0,project_url_link_visible_count=0,
        project_title_candidate_count=1,
        sidebar_open_toggle_count=0,projects_header_toggle_count=1,
        project_row_controls_per_match=[1],
        project_title_visible_elsewhere=False,
        project_row_controls=[dict(
            depth=2,plus_icon=True,new_chat_label=False,
            disabled=False,nav_member=True,menu_label=False)],
    )
    data.update(changes)
    return data

@unittest.skipUnless(LINUX,"owner Netcup read-only Linux CDP classifier")
class ProjectSidebarShapeTests(unittest.TestCase):
    def test_title_non_anchor_plus_is_candidate(self):
        self.assertEqual(mod.classify(example()),
                         "ONE_PROJECT_ROW_PLUS_CANDIDATE")

    def test_collapsed_sidebar_without_project_link(self):
        data=example(
            project_title_in_navigation_count=0,
            project_title_candidate_count=0,
            project_row_controls=[],project_row_controls_per_match=[],
            sidebar_open_toggle_count=1,
        )
        self.assertEqual(mod.classify(data),
                         "OWNER_SIDEBAR_COLLAPSED_CANDIDATE")
        data["sidebar_open_toggle_count"]=0
        self.assertEqual(mod.classify(data),
                         "OWNER_PROJECT_ROW_NOT_RENDERED")

    def test_ambiguous_or_distant_project_row_refused(self):
        item=dict(example()["project_row_controls"][0])
        item["depth"]=4
        self.assertEqual(mod.classify(example(project_row_controls=[item])),
                         "PROJECT_ROW_PLUS_AMBIGUOUS")
        self.assertEqual(mod.classify(example(
            project_title_in_navigation_count=2)),
            "OWNER_PROJECT_ROW_NOT_RENDERED")

    def test_schema_rejects_raw_dom_title_url_and_bad_bool(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_SIDEBAR_SHAPE_HOLD"):
            mod.classify({**example(),"private_chat_url":"secret"})
        item=dict(example()["project_row_controls"][0])
        item["aria_label"]="private"
        with self.assertRaisesRegex(RuntimeError,"OWNER_SIDEBAR_SHAPE_HOLD"):
            mod.classify(example(project_row_controls=[item]))
        with self.assertRaisesRegex(RuntimeError,"OWNER_SIDEBAR_SHAPE_HOLD"):
            mod.classify(example(visible_navigation_count=True))

    def test_readonly_has_no_browser_mutation_or_second_writer(self):
        source=FILE.read_text(encoding="utf-8")
        for forbidden in ("sqlite3.connect(", "page.goto(", "page.click(",
                          "context.new_page(", "message_send(", "localStorage"):
            self.assertNotIn(forbidden,source)
        self.assertIn('"browser_send":False',source)
        self.assertIn('"model_output_read":False',source)

if __name__=="__main__":
    unittest.main()
