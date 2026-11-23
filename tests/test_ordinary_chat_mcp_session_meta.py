"""WEB-18 source-only feasibility of ChatGPT's per-call MCP session metadata.

The metadata is client-controlled by the protocol, NOT authenticated identity.
No browser, ChatGPT web session, provider call, or production config used.
"""
import hashlib
import json
import unittest


class OrdinaryChatMetadataTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_context_exposes_session_correlation_without_raw_value(self):
        try:
            from mcp import Client
            from mcp.server import MCPServer
            from mcp.server.mcpserver import Context
        except ImportError:
            self.skipTest("optional MCP SDK not installed")

        server = MCPServer("session-metadata-offline")

        @server.tool()
        async def observe_session(ctx: Context) -> dict[str, object]:
            """Synthetic session observation: NOT authentication or wake-up."""
            meta = ctx.request_context.meta
            token = meta.get("openai/session") if hasattr(meta, "get") else None
            valid = type(token) is str and 1 <= len(token) <= 512
            return {
                "present": valid,
                "fingerprint": (hashlib.sha256(token.encode("utf-8")).hexdigest()
                                if valid else None),
                "authenticated": False,
                "can_wake_chat": False,
            }

        async with Client(server) as client:
            listing = await client.list_tools()
            tool = next(t for t in listing.tools if t.name == "observe_session")
            self.assertNotIn("ctx", tool.input_schema.get("properties", {}))

            async def read(meta=None):
                result = await client.call_tool(
                    "observe_session", {}, meta=meta)
                self.assertFalse(result.is_error)
                self.assertEqual(len(result.content), 1)
                return json.loads(result.content[0].text)

            alpha = {"openai/session": "synthetic-chat-one"}
            beta = {"openai/session": "synthetic-chat-two"}
            first = await read(alpha)
            again = await read(alpha)
            other = await read(beta)
            missing = await read()
            malformed = await read({"openai/session": 42})

            self.assertTrue(first["present"])
            self.assertEqual(first["fingerprint"], again["fingerprint"])
            self.assertNotEqual(first["fingerprint"], other["fingerprint"])
            self.assertEqual(first["fingerprint"],
                             hashlib.sha256(b"synthetic-chat-one").hexdigest())
            self.assertFalse(missing["present"])
            self.assertFalse(malformed["present"])
            for response in (first, again, other, missing, malformed):
                self.assertIs(response["authenticated"], False)
                self.assertIs(response["can_wake_chat"], False)
                self.assertNotIn("synthetic-chat", json.dumps(response))

    async def test_meta_cannot_be_used_as_trusted_principal(self):
        # A sender can supply arbitrary _meta in the local MCP test client.
        # Therefore a ChatGPT session hint must NEVER grant owner/project/role.
        try:
            from mcp import Client
            from mcp.server import MCPServer
            from mcp.server.mcpserver import Context
        except ImportError:
            self.skipTest("optional MCP SDK not installed")
        server = MCPServer("session-metadata-trust-gate")

        @server.tool()
        async def authorize(ctx: Context) -> dict:
            """Server identity is deliberately not derived from client _meta."""
            meta = ctx.request_context.meta
            claimed = meta.get("openai/session") if hasattr(meta, "get") else None
            return {"session_seen": type(claimed) is str,
                    "allowed": False, "role": None}

        async with Client(server) as client:
            request = await client.call_tool(
                "authorize", {}, meta={"openai/session": "forged-chat-id"})
            self.assertFalse(request.is_error)
            result = json.loads(request.content[0].text)
            self.assertEqual(result, {"session_seen": True,
                                      "allowed": False, "role": None})


if __name__ == "__main__":
    unittest.main()
