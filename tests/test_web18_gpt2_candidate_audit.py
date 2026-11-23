"""WEB-18 owner Netcup gpt2 candidate audit: synthetic, no network."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from uuid import uuid4
import unittest


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_gpt2_candidate_audit.py"
SPEC = importlib.util.spec_from_file_location("web18_gpt2_candidate_audit", FILE)
assert SPEC is not None and SPEC.loader is not None
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
GPT1 = mod.PREFIX + "c/" + str(uuid4())
PROJECT = mod.PREFIX + "project?utm_source=chatgpt.com"


def page(identifier, url, ready=True):
    return {"id": identifier, "url": url, "ready": ready}


def audit(extras=None, routes=None):
    rows = routes if routes is not None else [("gpt1", mod.PROJECT_ID, GPT1, 1)]
    pages = [page("proj", PROJECT), page("gpt1", GPT1)] + (extras or [])
    return mod.classify(pages, rows, GPT1, PROJECT, lambda x: x["ready"])


class GPT2RouteCandidateAuditTests(unittest.TestCase):
    def test_only_exact_project_chat_url(self):
        good = mod.PREFIX + "c/" + str(uuid4())
        self.assertTrue(mod.valid_project_chat(good))
        for bad in (
            mod.PREFIX,
            mod.PREFIX + "project",
            "https://chatgpt.com/c/" + str(uuid4()),
            "https://chatgpt.com/g/g-p-other/c/" + str(uuid4()),
            good + "?share=1",
            good + "#secret",
            good.replace("https://", "http://"),
            good + "/",
            GPT1 + "-extra",
            "https://evil.example/c/" + str(uuid4()),
        ):
            with self.subTest(url=bad):
                self.assertFalse(mod.valid_project_chat(bad))

    def test_current_live_shape_no_other_chat(self):
        result = audit()
        self.assertTrue(result["gpt1_route_registered"])
        self.assertTrue(result["project_tab_ready"])
        self.assertFalse(result["gpt2_route_registered"])
        self.assertEqual(result["registered_owner_routes"], 1)
        self.assertEqual(result["unregistered_project_chat_tabs"], 0)
        self.assertFalse(result["single_gpt2_candidate_ready"])
        self.assertNotIn(GPT1, str(result))

    def test_one_separate_verified_chat_is_candidate_not_binding(self):
        candidate = mod.PREFIX + "c/" + str(uuid4())
        result = audit([page("gpt2", candidate)])
        self.assertTrue(result["single_gpt2_candidate_ready"])
        self.assertFalse(result["gpt2_route_registered"])
        self.assertEqual(result["unique_unregistered_urls"], 1)
        self.assertEqual(result["unregistered_project_chat_tabs"], 1)
        self.assertNotIn(candidate, str(result))

    def test_duplicate_and_unready_candidates_refused(self):
        c = mod.PREFIX + "c/" + str(uuid4())
        self.assertFalse(audit([page("one", c), page("two", c)])
                         ["single_gpt2_candidate_ready"])
        self.assertFalse(audit([page("one", c, False)])
                         ["single_gpt2_candidate_ready"])
        self.assertFalse(audit([page("one", c), page("two", mod.PREFIX + "c/" + str(uuid4()))])
                         ["single_gpt2_candidate_ready"])

    def test_registered_gpt2_not_mistaken_as_unbound_candidate(self):
        c = mod.PREFIX + "c/" + str(uuid4())
        result = audit([page("two", c)], routes=[
            ("gpt1", mod.PROJECT_ID, GPT1, 1),
            ("gpt2", mod.PROJECT_ID, c, 1),
        ])
        self.assertTrue(result["gpt2_route_registered"])
        self.assertEqual(result["unregistered_project_chat_tabs"], 0)
        self.assertFalse(result["single_gpt2_candidate_ready"])

    def test_tab_ids_and_private_url_export_denied(self):
        with self.assertRaisesRegex(RuntimeError, "OWNER_TABS_CHANGED_HOLD"):
            mod.classify(
                [page("dup", PROJECT), page("dup", GPT1)],
                [("gpt1", mod.PROJECT_ID, GPT1, 1)],
                GPT1, PROJECT, lambda x: True)


if __name__ == "__main__":
    unittest.main()
