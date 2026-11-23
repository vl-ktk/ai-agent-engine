"""WEB-18 owner Project sidebar new chat icon structural audit tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest

LINUX=sys.platform.startswith("linux")
if LINUX:
 FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_project_sidebar_icon_audit.py"
 SPEC=importlib.util.spec_from_file_location("web18_gpt2_project_sidebar_icon_audit",FILE)
 assert SPEC is not None and SPEC.loader is not None
 m=importlib.util.module_from_spec(SPEC)
 SPEC.loader.exec_module(m)


def row(**overrides):
  controls=[
    {"button":True,"plus_icon":False,"menu_icon":True,
     "new_chat_hint":False,"project_hint":True,
     "global_hint":False,"menu_hint":True,"disabled":False,
     "links_to_project":False,"in_nav":True},
    {"button":True,"plus_icon":True,"menu_icon":False,
     "new_chat_hint":False,"project_hint":True,
     "global_hint":False,"menu_hint":False,"disabled":False,
     "links_to_project":False,"in_nav":True},
  ]
  data={
    "owner_project_link_count":1,
    "project_navigation_present":True,
    "navigation_role_present":True,
    "candidate_count":2,
    "nearest_depths":[2],
    "row_candidate_counts":[2],
    "controls":controls,
  }
  data.update(overrides)
  return data


@unittest.skipUnless(LINUX,"Linux owner-CDP project row audit")
class ProjectRowIconAuditTests(unittest.TestCase):
    def test_one_neighbor_plus_beside_ellipsis_is_candidate(self):
        self.assertEqual(m.candidate_status(row()),
                         "PROJECT_ROW_NEW_CHAT_ICON_CANDIDATE")

    def test_global_or_distant_sidebar_button_refused(self):
        data=row()
        data["controls"][1]["global_hint"]=True
        self.assertEqual(m.candidate_status(data),
                         "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED")
        self.assertEqual(m.candidate_status(row(nearest_depths=[4])),
                         "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED")
        self.assertEqual(m.candidate_status(row(row_candidate_counts=[5])),
                         "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED")

    def test_ambiguous_project_nav_link_refused(self):
        self.assertEqual(m.candidate_status(row(
            owner_project_link_count=0,nearest_depths=[],
            row_candidate_counts=[],candidate_count=0,controls=[])),
            "OWNER_PROJECT_ROW_AMBIGUOUS")
        self.assertEqual(m.candidate_status(row(
            owner_project_link_count=2,nearest_depths=[2,2],
            row_candidate_counts=[2,2])),
            "OWNER_PROJECT_ROW_AMBIGUOUS")

    def test_two_pluses_refused(self):
        data=row()
        data["controls"][0]["menu_icon"]=False
        data["controls"][0]["menu_hint"]=False
        data["controls"][0]["plus_icon"]=True
        self.assertEqual(m.candidate_status(data),
                         "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED")

    def test_unknown_shape_and_url_leak_refused(self):
        with self.assertRaisesRegex(RuntimeError,"OWNER_PROJECT_ROW_SCHEMA_HOLD"):
            m.schema({**row(),"url":"https://chatgpt.com/private"})
        bad=row()
        bad["controls"][0]["raw_title"]="AI Agent Engine"
        with self.assertRaisesRegex(RuntimeError,"OWNER_PROJECT_ROW_SCHEMA_HOLD"):
            m.schema(bad)

    def test_readonly_probe_has_no_browser_effects(self):
        source=FILE.read_text(encoding="utf-8")
        self.assertNotIn("sqlite3.connect(",source)
        self.assertNotIn("context.new_page(",source)
        self.assertNotIn("button.click(",source)
        self.assertNotIn("message_send(",source)
        self.assertIn('"browser_click":False',source)
        self.assertIn('"browser_send":False',source)


if __name__=="__main__":
    unittest.main()
