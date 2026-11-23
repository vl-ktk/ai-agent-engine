"""Real MCP stdio -> disposable Chromium, with local synthetic HTTPS routes."""
from base64 import b64decode
import json
import os
from pathlib import Path
import sys
import unittest

try:
    from mcp import Client, StdioServerParameters
    from mcp.types import ImageContent
except ImportError:
    Client = None
    StdioServerParameters = None
    ImageContent = None


@unittest.skipUnless(sys.platform.startswith("linux"),
                     "the isolated pilot explicitly requires POSIX flock")
class PilotCLIRequiresOptIn(unittest.TestCase):
    def test_without_explicit_synthetic_flag_refuses_to_start(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, "-m", "ai_agent_engine.browser_mcp_pilot"],
            cwd=Path(__file__).resolve().parent.parent,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--confirm-synthetic-only", result.stderr)


@unittest.skipUnless(os.environ.get("AE_WEB18_CHROMIUM_SMOKE") == "1",
                     "real Chromium stdio smoke requires an isolated runner")
@unittest.skipUnless(Client is not None, "MCP SDK v2 required for isolated smoke")
class RealChromiumStdioMCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_subprocess_actual_chromium_png_click_and_original_draft(self):
        child = StdioServerParameters(
            command=sys.executable,
            args=["-m", "ai_agent_engine.browser_mcp_pilot",
                  "--confirm-synthetic-only"],
            cwd=Path(__file__).resolve().parent.parent,
            env={})
        async with Client(child) as client:
            inventory = await client.list_tools()
            self.assertEqual(len(inventory.tools), 17)

            # A real original tab exists but cannot be closed or mutated.
            initial = await client.call_tool("browser_tabs")
            self.assertFalse(initial.is_error)
            self.assertEqual(len(json.loads(initial.content[0].text)), 1)

            original_close = await client.call_tool(
                "browser_close_tab", {"tab_id": "tab-1"})
            self.assertTrue(original_close.is_error)
            self.assertIn("ORIGINAL_TAB_PROTECTED", original_close.content[0].text)

            denied = await client.call_tool("browser_open_tab", {
                "url": "https://other.example/project-a/new"})
            self.assertTrue(denied.is_error)
            self.assertIn("OUT_OF_SCOPE", denied.content[0].text)

            opened = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertFalse(opened.is_error)
            tab_id = json.loads(opened.content[0].text)["tab_id"]

            frame = await client.call_tool("browser_observe")
            self.assertFalse(frame.is_error)
            images = [part for part in frame.content
                      if isinstance(part, ImageContent)]
            self.assertEqual(len(images), 1)
            self.assertTrue(b64decode(images[0].data).startswith(
                b"\x89PNG\r\n\x1a\n"))

            click = await client.call_tool("browser_visual_click",
                                           {"x": 60, "y": 45})
            self.assertFalse(click.is_error)
            self.assertIn("CLICK_ATTEMPTED", click.content[0].text)

            replay = await client.call_tool("browser_visual_click",
                                            {"x": 60, "y": 45})
            self.assertTrue(replay.is_error)
            self.assertIn("STALE_VISUAL_FRAME", replay.content[0].text)

            snapshot = await client.call_tool("browser_snapshot")
            self.assertFalse(snapshot.is_error)
            self.assertIn("Clicked once", snapshot.content[0].text)

            closed = await client.call_tool("browser_close_tab",
                                            {"tab_id": tab_id})
            self.assertFalse(closed.is_error)

            final_tabs = await client.call_tool("browser_tabs")
            self.assertFalse(final_tabs.is_error)
            self.assertEqual(len(json.loads(final_tabs.content[0].text)), 1)
