"""WEB-18: actual MCP stdio subprocess, synthetic task/SQLite, no network."""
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


@unittest.skipUnless(Client is not None, "optional MCP SDK v2 not installed")
class BrowserMCPStdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_subprocess_lists_tools_png_click_and_rejects_replay(self):
        child = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tests.web18_mcp_stdio_fixture"],
            cwd=Path(__file__).resolve().parent.parent,
            env={"AE_WEB18_TEST_STDIO": "1"})
        async with Client(child) as client:
            available = await client.list_tools()
            self.assertEqual(len(available.tools), 17)

            tabs = await client.call_tool("browser_tabs")
            self.assertFalse(tabs.is_error)

            denied = await client.call_tool("browser_open_tab", {
                "url": "https://other.example/project-a"})
            self.assertTrue(denied.is_error)
            self.assertIn("OUT_OF_SCOPE", denied.content[0].text)

            opened = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertFalse(opened.is_error)

            screenshot = await client.call_tool("browser_observe")
            self.assertFalse(screenshot.is_error)
            frames = [item for item in screenshot.content
                      if isinstance(item, ImageContent)]
            self.assertEqual(len(frames), 1)
            self.assertEqual(frames[0].mime_type, "image/png")

            clicked = await client.call_tool("browser_visual_click", {
                "x": 120, "y": 80})
            self.assertFalse(clicked.is_error)
            self.assertIn("CLICK_ATTEMPTED", clicked.content[0].text)

            replay = await client.call_tool("browser_visual_click", {
                "x": 120, "y": 80})
            self.assertTrue(replay.is_error)
            self.assertIn("STALE_VISUAL_FRAME", replay.content[0].text)
