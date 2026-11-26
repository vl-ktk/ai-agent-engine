"""Real MCP SDK, two clients and one restricted tool surface. No network."""
import importlib.util
import json
import sqlite3
import tempfile
from pathlib import Path
from threading import RLock
import unittest

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.task_capabilities import TaskCapabilityStore
from ai_agent_engine.task_capability_mcp import create_task_capability_mcp

try:
    from mcp import Client
except ImportError:
    Client = None


@unittest.skipUnless(Client is not None, "optional MCP SDK v2")
class CapabilityMCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = sqlite3.connect(Path(temp.name)/"tasks.db",check_same_thread=False)
        self.addCleanup(db.close)
        bus = AgentMessageBus(db,RLock(),owner_id="owner",project_id="project")
        self.store = TaskCapabilityStore(bus)
        sender = MessagePrincipal("owner","project","lead",frozenset({"a","b"}))
        self.caps = []
        for agent in ("a","b"):
            task = self.store.assign(sender,recipient_id=agent,
                body="task for "+agent,request_id="request-"+agent)["task_id"]
            self.caps.append(self.store.issue(task,agent_id=agent,expected_generation=0))
        self.server = create_task_capability_mcp(self.store)

    @staticmethod
    def args(cap):
        return {"task_id":cap.task_id,"capability":cap.token}

    async def test_task_tools_probe_and_two_isolated_clients(self):
        a,b = self.caps
        async with Client(self.server) as first, Client(self.server) as second:
            for client in (first,second):
                tools = (await client.list_tools()).tools
                self.assertEqual({t.name for t in tools},{"task_read","task_submit","render_activation_probe","render_panel_lifecycle_probe","sample_panel_lifecycle"})
                self.assertNotIn("agent_id",str([t.input_schema for t in tools]))
            for client,cap in ((first,a),(second,b)):
                result = await client.call_tool("task_read",self.args(cap))
                self.assertFalse(result.is_error,str(result))
                self.assertEqual(json.loads(result.content[0].text)["body"],"task for "+cap.agent_id)
                wrong = await client.call_tool("task_read",{"task_id":b.task_id if cap==a else a.task_id,
                                                            "capability":cap.token})
                self.assertTrue(wrong.is_error)
                self.assertNotIn(cap.token,str(wrong))
                result = await client.call_tool("task_submit",dict(self.args(cap),kind="result",body="done "+cap.agent_id))
                self.assertFalse(result.is_error,str(result))
        self.assertEqual(self.store.collect_result(a.task_id)["body"],"done a")
        self.assertEqual(self.store.collect_result(b.task_id)["body"],"done b")

    async def test_probe_is_fixed_and_has_ui_resource(self):
        from ai_agent_engine.native_ui_activation_probe import URI, HTML, MESSAGE
        async with Client(self.server) as client:
            tool=next(t for t in (await client.list_tools()).tools
                      if t.name=="render_activation_probe")
            self.assertIn(URI,str(tool))
            self.assertFalse(tool.input_schema.get("properties"))
            result=await client.call_tool("render_activation_probe",{})
            self.assertFalse(result.is_error,str(result))
            self.assertIn("no message has been sent",str(result))
            resource=await client.read_resource(URI)
            self.assertIn(MESSAGE,str(resource))
            self.assertIn("ui/message",HTML)
            self.assertIn("event.isTrusted",HTML)
            self.assertIn("send:true",HTML)
            self.assertNotIn("fetch(",HTML)

    async def test_lifecycle_probe_records_only_bounded_samples(self):
        from ai_agent_engine.native_ui_lifecycle_probe import URI, HTML, MARKER
        async with Client(self.server) as client:
            tools = {t.name:t for t in (await client.list_tools()).tools}
            self.assertIn(URI,str(tools["render_panel_lifecycle_probe"]))
            sample = tools["sample_panel_lifecycle"]
            self.assertIn("visibility",str(sample))
            self.assertIn("app",str(sample))
            self.assertEqual(set(sample.input_schema.get("properties",{})),{"run_id","sequence","visibility"})
            result = await client.call_tool("sample_panel_lifecycle",{})
            self.assertFalse(result.is_error,str(result))
            value = json.loads(result.content[0].text)
            self.assertEqual(value["marker"],MARKER)
            self.assertIsInstance(value["server_unix_ms"],int)
            self.assertEqual(self.store.panel_lifecycle_journal.status()["runs"],[])
            args={"run_id":"a"*32,"sequence":1,"visibility":"visible"}
            self.assertFalse((await client.call_tool("sample_panel_lifecycle",args)).is_error)
            self.assertTrue((await client.call_tool("sample_panel_lifecycle",args)).is_error)
            self.assertTrue((await client.call_tool("panel_lifecycle_status",{})).is_error)
            self.assertEqual(self.store.panel_lifecycle_journal.status()["runs"][0]["samples"][0]["sequence"],1)
            self.assertIn("sample_panel_lifecycle",str(await client.read_resource(URI)))
            self.assertIn("event.isTrusted",HTML)
            self.assertIn("[0, 10000, 30000]",HTML)
            self.assertNotIn("ui/message",HTML)
            self.assertNotIn("fetch(",HTML)

    async def test_revocation_and_replay(self):
        a,b = self.caps
        async with Client(self.server) as client:
            self.store.revoke(a.task_id,expected_generation=a.generation)
            self.assertTrue((await client.call_tool("task_read",self.args(a))).is_error)
            values=dict(self.args(b),kind="result",body="once")
            first=await client.call_tool("task_submit",values)
            again=await client.call_tool("task_submit",values)
            self.assertEqual(json.loads(first.content[0].text)["status"],"RECORDED")
            self.assertEqual(json.loads(again.content[0].text)["status"],"ALREADY_RECORDED")
            self.assertTrue((await client.call_tool("task_submit",dict(values,body="changed"))).is_error)

    def test_untrusted_store_refused(self):
        with self.assertRaisesRegex(ValueError,"TRUSTED_TASK_CAPABILITY_STORE_REQUIRED"):
            create_task_capability_mcp(object())
