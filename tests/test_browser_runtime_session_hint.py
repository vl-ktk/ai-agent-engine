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

    async def test_host_bound_mailboxes_share_writer_and_reject_other_role(self):
        first = create_owner_runtime_mcp(self.runtime, bound_agent_id="gpt1")
        second = create_owner_runtime_mcp(self.runtime, bound_agent_id="gpt2")
        async with Client(first) as sender, Client(second) as recipient:
            tools = await recipient.list_tools()
            self.assertEqual(len(tools.tools), 27)
            schemas = {t.name: t.input_schema.get("properties", {}) for t in tools.tools}
            self.assertIn("correlation_id", schemas["message_ack"])
            self.assertIn("message_id", schemas["message_receive"])
            self.assertNotIn("bound_agent_id", schemas["message_send"])
            posted = await sender.call_tool("message_send", dict(
                agent_id="gpt1", recipient_id="gpt2", body="synthetic",
                request_id="bound-runtime-sdk-001", kind="task"))
            self.assertFalse(posted.is_error, str(posted))
            mid = json.loads(posted.content[0].text)["message_id"]
            incoming = await recipient.call_tool("message_receive", dict(
                agent_id="gpt2", message_id=mid))
            self.assertFalse(incoming.is_error, str(incoming))
            self.assertEqual(json.loads(incoming.content[0].text)["messages"][0]["message_id"], mid)
            wrong = await recipient.call_tool("message_receive", dict(agent_id="gpt1"),
                meta={"openai/session":"forged-gpt1-session"})
            self.assertTrue(wrong.is_error)
            self.assertIn("MESSAGE_ROLE_DENIED", str(wrong))
            missing = await recipient.call_tool("message_ack", dict(agent_id="gpt2",message_id=mid))
            self.assertTrue(missing.is_error)
            self.assertIn("CORRELATED_ACK_REQUIRED", str(missing))
            # No send intent was created: neither SDK call nor metadata is delivery proof.
            premature = await recipient.call_tool("message_ack",
                dict(agent_id="gpt2",message_id=mid,correlation_id=mid))
            self.assertTrue(premature.is_error)
            self.assertIn("SEND_INTENT_NOT_FOUND", str(premature))

    async def test_host_binding_does_not_depend_on_client_metadata(self):
        bound = create_owner_runtime_mcp(self.runtime, bound_agent_id="gpt2")
        async with Client(bound) as client:
            for meta in (None, {"openai/session":"pretend-gpt1"},
                         {"openai/session":5}, {"bound_agent_id":"gpt1"}):
                result = await client.call_tool("browser_task_status", {}, meta=meta)
                self.assertFalse(result.is_error, str(result))
                status = json.loads(result.content[0].text)
                self.assertEqual(status["mailbox_binding"],
                    dict(mode="HOST_BOUND",agent_id="gpt2",conversation_attested=False))
                self.assertFalse(status["session_hint"]["authenticated"])
                self.assertFalse(status["session_hint"]["can_wake_chat"])

    async def test_invalid_host_binding_rejected_before_server_creation(self):
        before = self.runtime.inbox._store._db().total_changes
        for agent in ("other", "", 5, True, ["gpt1"], {"agent":"gpt1"}):
            with self.assertRaisesRegex(ValueError, "TRUSTED_MAILBOX_BINDING_REQUIRED"):
                create_owner_runtime_mcp(self.runtime, bound_agent_id=agent)
        self.assertEqual(self.runtime.inbox._store._db().total_changes, before)

    async def test_configured_third_agent_uses_same_writer_and_scope(self):
        peers = {"lead": frozenset({"worker-2", "qa-3"}),
                 "worker-2": frozenset({"lead"}), "qa-3": frozenset({"lead"})}
        first = create_owner_runtime_mcp(self.runtime, bound_agent_id="lead", agent_peers=peers)
        third = create_owner_runtime_mcp(self.runtime, bound_agent_id="qa-3", agent_peers=peers)
        async with Client(first) as sender, Client(third) as recipient:
            posted = await sender.call_tool("message_send", dict(
                agent_id="lead", recipient_id="qa-3", body="synthetic third-agent task",
                request_id="multi-agent-sdk-001", kind="task"))
            self.assertFalse(posted.is_error, str(posted))
            mid = json.loads(posted.content[0].text)["message_id"]
            incoming = await recipient.call_tool("message_receive", dict(agent_id="qa-3", message_id=mid))
            self.assertFalse(incoming.is_error, str(incoming))
            self.assertEqual(json.loads(incoming.content[0].text)["messages"][0]["message_id"], mid)
            denied = await recipient.call_tool("message_receive", dict(agent_id="worker-2"))
            self.assertTrue(denied.is_error)
            self.assertIn("MESSAGE_ROLE_DENIED", str(denied))
            outside = await sender.call_tool("message_send", dict(
                agent_id="lead", recipient_id="outside", body="synthetic",
                request_id="multi-agent-sdk-002", kind="task"))
            self.assertTrue(outside.is_error)
            self.assertIn("RECIPIENT_DENIED", str(outside))
        with self.assertRaisesRegex(ValueError, "TRUSTED_MAILBOX_BINDING_REQUIRED"):
            create_owner_runtime_mcp(self.runtime, bound_agent_id="outside", agent_peers=peers)

    async def test_shared_session_hint_cannot_grant_correlated_agent_authority(self):
        # Even a real MCP client with a chosen conversation hint must not
        # elevate the shared owner transport to a bound agent callback.
        async with Client(self.server) as client:
            for meta in (None, {"openai/session": "synthetic-gpt2"},
                         {"openai/session": "synthetic-gpt1", "agent_id": "gpt2"},
                         {"openai/session": "synthetic-gpt2", "bound_agent_id": "gpt2"}):
                status = await client.call_tool("browser_task_status", {}, meta=meta)
                self.assertFalse(status.is_error)
                binding = json.loads(status.content[0].text)["mailbox_binding"]
                self.assertEqual(binding, dict(mode="SHARED_OWNER", agent_id=None,
                                               conversation_attested=False))
                before = self.runtime.inbox._store._db().total_changes
                ack = await client.call_tool("message_ack", dict(
                    agent_id="gpt2", message_id="msg_" + "a" * 32,
                    correlation_id="msg_" + "a" * 32), meta=meta)
                result = await client.call_tool("message_send", dict(
                    agent_id="gpt2", recipient_id="gpt1", body="synthetic",
                    request_id="shared-forged-result-001", kind="result",
                    in_reply_to="msg_" + "a" * 32,
                    correlation_id="msg_" + "a" * 32), meta=meta)
                for denied in (ack, result):
                    self.assertTrue(denied.is_error)
                    self.assertIn("BOUND_AGENT_REQUIRED", str(denied))
                self.assertEqual(self.runtime.inbox._store._db().total_changes, before)

    async def test_default_connector_is_explicitly_shared(self):
        async with Client(self.server) as client:
            result = await client.call_tool("browser_task_status", {})
            self.assertFalse(result.is_error)
            self.assertEqual(json.loads(result.content[0].text)["mailbox_binding"],
                dict(mode="SHARED_OWNER", agent_id=None, conversation_attested=False))


if __name__ == "__main__":
    unittest.main()
