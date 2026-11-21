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

    def test_owner_release_guard_blocks_before_network(self):
        with mock.patch.object(mod.os, "geteuid", return_value=1000):
            with self.assertRaisesRegex(RuntimeError, "owner inspection"):
                mod.baseline()


if __name__ == "__main__":
    unittest.main()
