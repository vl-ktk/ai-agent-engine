"""Fail-closed owner project UI inspection safety checks."""

from pathlib import Path
import importlib.util
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_inspect_project_tab.py"
SPEC = importlib.util.spec_from_file_location("web18_inspect_project_tab", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ProjectInspectionTests(unittest.TestCase):
    def test_only_one_exact_project_page_can_be_inspected(self):
        funcs = {"local_pages": lambda: [{"id": "unrelated"}],
                 "safe_target": lambda page: "ws://127.0.0.1:9222/devtools/page/test",
                 "probe_ui": mock.Mock()}
        nav = {"baseline": lambda: None, "helpers": lambda: funcs,
               "project_page": lambda pages: []}
        with mock.patch.object(mod.runpy, "run_path", return_value=nav):
            with self.assertRaisesRegex(RuntimeError, "one exact"):
                mod.main()
        funcs["probe_ui"].assert_not_called()

    def test_missing_loopback_target_blocks_inspection(self):
        page = {"id": "exact"}
        funcs = {"local_pages": lambda: [page],
                 "safe_target": lambda item: None,
                 "probe_ui": mock.Mock()}
        nav = {"baseline": lambda: None, "helpers": lambda: funcs,
               "project_page": lambda pages: [page]}
        with mock.patch.object(mod.runpy, "run_path", return_value=nav):
            with self.assertRaisesRegex(RuntimeError, "safe loopback"):
                mod.main()
        funcs["probe_ui"].assert_not_called()

    def test_does_not_contain_any_send_or_cookie_probe(self):
        source = FILE.read_text(encoding="utf-8")
        for forbidden in ("Network.getCookies", "Storage.getCookies",
                          ".click(", ".fill(", "Page.navigate", "Input.insertText"):
            self.assertNotIn(forbidden, source)
        self.assertIn('"browser_send": False', source)


if __name__ == "__main__":
    unittest.main()
