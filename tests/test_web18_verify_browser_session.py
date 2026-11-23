"""Offline safety/format checks for WEB-18 read-only owner CDP probe."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_verify_browser_session.py"
SPEC = importlib.util.spec_from_file_location("web18_verify_browser_session", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class BrowserSessionProbeTest(unittest.TestCase):
    def test_accepts_only_chatgpt_origin_and_local_target(self):
        page = {
            "url": "https://chatgpt.com/",
            "webSocketDebuggerUrl":
                "ws://127.0.0.1:9222/devtools/page/AA012345-abcd",
        }
        self.assertEqual(mod.safe_target(page), page["webSocketDebuggerUrl"])
        for changed in (
            {**page, "url": "https://evil.example/"},
            {**page, "url": "https://chatgpt.com.evil.example/"},
            {**page, "webSocketDebuggerUrl":
             "ws://0.0.0.0:9222/devtools/page/AA012345-abcd"},
            {**page, "webSocketDebuggerUrl":
             "ws://127.0.0.1:9222/devtools/browser/AA012345-abcd"},
            {**page, "webSocketDebuggerUrl":
             "ws://127.0.0.1:9222/devtools/page/AA012345-abcd?token=x"},
        ):
            self.assertIsNone(mod.safe_target(changed))

    def test_read_exact_fails_closed(self):
        from io import BytesIO
        self.assertEqual(mod.read_exact(BytesIO(b"hello"), 5), b"hello")
        with self.assertRaises(RuntimeError):
            mod.read_exact(BytesIO(b"short"), 10)

    def test_bounded_extended_websocket_request(self):
        sock = mock.Mock()
        mod.send_frame(sock, b"x" * 5000)
        frame = sock.sendall.call_args.args[0]
        self.assertEqual(frame[:4], b"\x81\xfe\x13\x88")
        self.assertEqual(len(frame), 5000 + 8)
        with self.assertRaisesRegex(RuntimeError, "too large"):
            mod.send_frame(sock, b"x" * 8193)
        self.assertEqual(sock.sendall.call_count, 1)

    def test_unmasked_text_response_parsed(self):
        from io import BytesIO
        self.assertEqual(mod.receive_frame(BytesIO(b'\x81\x08{"id":1}')),
                         {"id": 1})

    def test_bad_frames_fail_closed(self):
        from io import BytesIO
        for frame in (b'\x01\x02{}', b'\x81\x82abcd', b'\x82\x02{}',
                      b'\x81\x7f' + b'\0\0\0\0\0\x01\0\0'):
            with self.assertRaises(RuntimeError):
                mod.receive_frame(BytesIO(frame))

    def test_read_only_command_and_no_secrets_api(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn('"method": "Runtime.evaluate"', source)
        self.assertIn("generic_editable_count", source)
        self.assertIn("generic_editor_visible", source)
        self.assertIn("sendish_button_count", source)
        self.assertIn("current_engine_project_link", source)
        self.assertIn("new_chat_named_controls", source)
        self.assertIn("new_chat_testid_controls", source)
        self.assertIn("title_challenge", source)
        self.assertIn("user_menu_marker_present", source)
        for forbidden in ("Network.getCookies", "Storage.getCookies",
                          "Runtime.callFunctionOn", "Input.dispatchKeyEvent",
                          "Page.navigate", "Network.getAllCookies",
                          "innerText", "textContent", "document.cookie"):
            self.assertNotIn(forbidden, source)

    def test_persistent_owner_browser_is_inspected_without_legacy_gui(self):
        import contextlib
        from io import StringIO
        import json
        page = {
            "url": "https://chatgpt.com/",
            "webSocketDebuggerUrl":
                "ws://127.0.0.1:9222/devtools/page/AA012345-abcd",
        }
        ui = {"composer_visible": True, "valid_origin": True,
              "login_button_visible": False}
        output = StringIO()
        with (mock.patch.object(mod, "baseline"),
              mock.patch.object(mod, "command",
                  side_effect=lambda args: args[-1] == mod.PERSISTENT_UNIT),
              mock.patch.object(mod, "local_pages", return_value=[page]),
              mock.patch.object(mod, "probe_ui", return_value=ui),
              contextlib.redirect_stdout(output)):
            mod.main()
        reported = json.loads(output.getvalue().split(" ", 1)[1])
        self.assertEqual(reported["status"], "CHATGPT_COMPOSER_VISIBLE")
        self.assertTrue(reported["persistent_browser_active"])
        self.assertTrue(reported["chromium_running"])
        self.assertFalse(reported["browser_send"])

    def test_no_browser_does_not_touch_cdp_or_assume_login(self):
        import contextlib
        from io import StringIO
        import json
        output = StringIO()
        with (mock.patch.object(mod, "baseline"),
              mock.patch.object(mod, "command", return_value=False),
              mock.patch.object(mod, "local_pages") as pages,
              contextlib.redirect_stdout(output)):
            mod.main()
        pages.assert_not_called()
        reported = json.loads(output.getvalue().split(" ", 1)[1])
        self.assertEqual(reported["status"], "LOGIN_NOT_VERIFIED")
        self.assertFalse(reported["chromium_running"])
        self.assertFalse(reported["persistent_browser_active"])

    def test_owner_release_guard_blocks_before_network(self):
        with mock.patch.object(mod.os, "geteuid", return_value=1000):
            with self.assertRaisesRegex(RuntimeError, "owner inspection"):
                mod.baseline()


if __name__ == "__main__":
    unittest.main()
