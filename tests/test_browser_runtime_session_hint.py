"""Real MCP SDK tests for anonymous ChatGPT tool-call session hints.

No cloud ChatGPT or Netcup actions. Hints never grant agent privileges.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

LINUX = sys.platform.startswith("linux")
try:
    from mcp import Client
except ImportError:
    Client = None
if LINUX:
    from ai_agent_engine.browser_runtime import create_owner_runtime_mcp
    from tests.test_browser_runtime import fixture


@unittest.skipUnless(LINUX and Client is not None, "Linux and MCP SDK required")
class SessionHintTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime, _ = fixture(Path(self.tmp.name))
        self.server = create_owner_runtime_mcp(self.runtime)

    async def asyncTearDown(self):
        await self.runtime.aclose()
        self.tmp.cleanup()

    async def test_real_tool_call_meta_is_correlated_without_exposing_raw_id(self):
        async with Client(self.server) as client:
            listed = await client.list_tools()
            self.assertEqual(len(listed.tools), 27)
            tool = next(x for x in listed.tools if x.name == "browser_task_status")
            # Context is server injected and never appears in the tool schema.
            self.assertNotIn("ctx", tool.input_schema.get("properties", {}))

            async def status(meta=None):
                result = await client.call_tool("browser_task_status", {}, meta=meta)
                self.assertFalse(result.is_error, str(result))
                self.assertEqual(len(result.content), 1)
                return json.loads(result.content[0].text)

            a = await status({"openai/session": "synthetic-chat-alpha"})
            again = await status({"openai/session": "synthetic-chat-alpha"})
            b = await status({"openai/session": "synthetic-chat-beta"})
            absent = await status()
            malformed = await status({"openai/session": 5})
            huge = await status({"openai/session": "X" * 513})
            for result in (a, again, b, absent, malformed, huge):
                self.assertEqual(result["status"], "IDLE")
                self.assertIs(result["session_hint"]["authenticated"], False)
                self.assertIs(result["session_hint"]["can_wake_chat"], False)
                self.assertNotIn("synthetic-chat", json.dumps(result))
            self.assertTrue(a["session_hint"]["present"])
            self.assertEqual(len(a["session_hint"]["correlation"]), 20)
            self.assertEqual(a["session_hint"]["correlation"],
                             again["session_hint"]["correlation"])
            self.assertNotEqual(a["session_hint"]["correlation"],
                                b["session_hint"]["correlation"])
            for result in (absent, malformed, huge):
                self.assertFalse(result["session_hint"]["present"])
                self.assertIsNone(result["session_hint"]["correlation"])

    async def test_session_hints_not_stable_across_new_server_process(self):
        from ai_agent_engine.browser_runtime import create_owner_runtime_mcp
        other_server = create_owner_runtime_mcp(self.runtime)
        async with Client(self.server) as a, Client(other_server) as b:
            async def query(c):
                result=await c.call_tool("browser_task_status", {},
                                         meta={"openai/session":"same-chat"})
                self.assertFalse(result.is_error)
                return json.loads(result.content[0].text)["session_hint"]["correlation"]
            self.assertNotEqual(await query(a), await query(b))


if __name__ == "__main__":
    unittest.main()
