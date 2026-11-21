"""Unit safety gates for the isolated WEB-18 owner project tab."""

import importlib.util
from pathlib import Path
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_open_project_tab.py"
SPEC = importlib.util.spec_from_file_location("web18_open_project_tab", FILE)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class ProjectTabTests(unittest.TestCase):
    def test_only_exact_owner_project_url_qualifies(self):
        exact = {"url": module.PROJECT_URL, "type": "page"}
        self.assertEqual(module.project_page([exact]), [exact])
        for permitted in (
            module.PROJECT_URL + "/c/12345678-1234-1234-1234-123456789abc",
            module.PROJECT_URL + "?tab=chats",
            module.PROJECT_URL + "#project",
            "https://chatgpt.com/project/" + module.PROJECT_ID,
        ):
            self.assertEqual(module.project_page([{"url": permitted}]),
                             [{"url": permitted}])
        for changed in (
            module.PROJECT_URL + "-evil",
            "http://chatgpt.com/g/" + module.PROJECT_ID,
            "https://chatgpt.com.evil.example/g/" + module.PROJECT_ID,
            "https://chatgpt.com/?project=" + module.PROJECT_ID,
        ):
            self.assertEqual(module.project_page([{"url": changed}]), [])

    def test_owner_proof_is_required_before_network(self):
        with mock.patch.object(module.os, "geteuid", return_value=1000):
            with self.assertRaisesRegex(RuntimeError, "owner-scoped"):
                module.baseline()

    def test_existing_project_tab_blocks_duplicate(self):
        self.assertEqual(module.project_page([{"url": module.PROJECT_URL}]),
                         [{"url": module.PROJECT_URL}])

    def test_project_open_uses_loopback_put_and_no_credentials(self):
        class Response:
            status = 200

            def read(self, size):
                return b'{"id":"AB012345","type":"page"}'

        connection = mock.Mock()
        connection.getresponse.return_value = Response()
        with mock.patch.object(module.http.client, "HTTPConnection",
                               return_value=connection) as client:
            result = module.open_exact_tab()
        self.assertEqual(result["type"], "page")
        client.assert_called_once_with("127.0.0.1", 9222, timeout=10)
        self.assertEqual(connection.request.call_args.args[0], "PUT")
        self.assertIn("/json/new?", connection.request.call_args.args[1])
        source = FILE.read_text(encoding="utf-8")
        for forbidden in ("Network.getCookies", "Storage.getCookies",
                          "Input.dispatchKeyEvent", "send.click"):
            self.assertNotIn(forbidden, source)

    def test_bad_new_tab_response_fails_closed(self):
        class Response:
            status = 500

            def read(self, size):
                return b"{}"

        connection = mock.Mock()
        connection.getresponse.return_value = Response()
        with mock.patch.object(module.http.client, "HTTPConnection",
                               return_value=connection):
            with self.assertRaises(RuntimeError):
                module.open_exact_tab()


if __name__ == "__main__":
    unittest.main()
