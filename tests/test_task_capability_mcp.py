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


@unittest.skipUnless(Client is not None, "optional MCP SDK v2")
class RepeatableOwnerAdmissionTests(unittest.IsolatedAsyncioTestCase):
    # Real SDK, durable SQLite, dispatcher and event consumer. External
    # activation is a disposable local port, not a provider/browser session.
    from tests.test_task_capability_dispatch import DispatchTests
    setUp = DispatchTests.setUp
    fixture = DispatchTests.fixture

    async def test_owner_admission_launches_three_chains_on_authorized_fixture(self):
        import asyncio
        from contextlib import suppress
        from mcp.server import MCPServer
        from ai_agent_engine.task_capability_owner_mcp import register_task_owner_tools
        from ai_agent_engine.task_connector_http import TaskConnectorRouter
        from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator, ChainDeliveryAuthorization
        from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, ActivationReceipt
        from ai_agent_engine.chatgpt_web_send_only import SendStatus

        principals = {"gpt1": self.sender, "gpt2": MessagePrincipal(
            "owner", "project", "gpt2", frozenset({"gpt1"}))}
        parent = self
        sent = []
        results = []
        policy = {"allowed": True}

        class Port:
            def activate(self, req):
                task = req.approval.task_id
                sent.append(task)
                body = json.loads(parent.store.read_task(task, req.grant.token)["body"])
                if body["type"] == "agent_task_planning":
                    result = {"type": "agent_task_proposal", "recipient_id": "gpt2",
                              "task": body["objective"].splitlines()[0]}
                elif body["type"] == "approved_agent_task":
                    result = {"echo": body["task"]}
                    results.append(body["task"])
                else:
                    parent.assertEqual(json.loads(body["result_body"]),
                                       {"echo": body["objective"]})
                    result = {"type": "chain_review", "in_reply_to": body["in_reply_to"],
                              "decision": "finish", "review": "Verified", "next_task": ""}
                parent.store.submit_result(task, req.grant.token, kind="result",
                                           body=json.dumps(result))
                return ActivationReceipt(req.attempt_id, SendStatus.SUBMITTED)

        dispatcher = CapabilityDispatcher(self.store, self.routes, Port())
        async def send(approval, operation_id):
            dispatcher.dispatch(approval)

        def launch_admitted(chain_id):
            # Trusted fixture composition supplies its own independent policy.
            # No permission data or callable is accepted from MCP arguments.
            if not policy["allowed"]:
                return False
            chain = self.store._task_chain
            with self.store._transaction():
                record = chain._record(chain_id)
                spec = chain._decode(record)
            auth = ChainDeliveryAuthorization("owner", "project", chain_id, record[1],
                "gpt1", "gpt2", 1, 1, spec["expires_at"])
            coordinator = AsyncChainDeliveryCoordinator(chain, dispatcher, auth,
                lambda current, approval: policy["allowed"] and current == auth, send)
            return router.offer_delivery(coordinator)

        server = MCPServer("Disposable owner")
        register_task_owner_tools(server, self.store, principals,
                                  launch_admitted=launch_admitted)
        router = TaskConnectorRouter(None, None, worker_token="b"*48,
            other_tokens=("a"*48,), recovery=self.store._exchange_recovery)
        consumer = asyncio.create_task(router._consume_internal())
        try:
            async with Client(server) as owner, Client(create_task_capability_mcp(self.store)) as worker:
                ids = set()
                for i, objective in enumerate(("Verify one", "Verify two", "Verify three")):
                    args = {"request_id": f"owner-launch-{i}", "planner_id": "gpt1",
                            "executor_id": "gpt2", "objective": objective, "max_cycles": 1}
                    self.assertTrue((await worker.call_tool("task_chain_admit", args)).is_error)
                    admitted = await owner.call_tool("task_chain_admit", args)
                    self.assertFalse(admitted.is_error, str(admitted))
                    state = json.loads(admitted.content[0].text)
                    self.assertEqual(state["delivery_admission"], "OFFERED")
                    cid = state["chain_id"]
                    ids.add(cid)
                    for _ in range(100):
                        status = await owner.call_tool("task_chain_status", {"chain_id": cid})
                        self.assertFalse(status.is_error)
                        if json.loads(status.content[0].text)["phase"] == "COMPLETE":
                            break
                        await asyncio.sleep(.025)
                    else:
                        self.fail("admitted chain did not complete")
                    replay = await owner.call_tool("task_chain_admit", args)
                    self.assertFalse(replay.is_error)
                    self.assertEqual(json.loads(replay.content[0].text)["chain_id"], cid)
                    self.assertEqual(json.loads(replay.content[0].text)["delivery_admission"], "NOT_OFFERED")
                self.assertEqual(len(ids), 3)
                self.assertEqual(results, ["Verify one", "Verify two", "Verify three"])
                self.assertEqual(len(sent), 9)
                self.assertEqual(len(set(sent)), 9)
                policy["allowed"] = False
                blocked = await owner.call_tool("task_chain_admit", dict(args,
                    request_id="owner-launch-blocked", objective="Do not dispatch"))
                self.assertFalse(blocked.is_error)
                denied = json.loads(blocked.content[0].text)
                self.assertEqual(denied["delivery_admission"], "NOT_OFFERED")
                self.assertEqual(denied["phase"], "DISPATCH_PLANNING")
                await asyncio.sleep(.3)
                self.assertEqual(len(sent), 9)
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer

    async def test_owner_admission_recovers_chain_id_after_launch_exception(self):
        from mcp.server import MCPServer
        from ai_agent_engine.task_capability_owner_mcp import register_task_owner_tools

        principals = {"gpt1": self.sender, "gpt2": MessagePrincipal(
            "owner", "project", "gpt2", frozenset({"gpt1"}))}
        attempts = []

        def failed_launch(chain_id):
            attempts.append(chain_id)
            raise RuntimeError("private transport diagnostic")

        server = MCPServer("Disposable owner")
        register_task_owner_tools(server, self.store, principals,
                                  launch_admitted=failed_launch)
        async with Client(server) as owner:
            response = await owner.call_tool("task_chain_admit", {
                "request_id": "owner-launch-exception", "planner_id": "gpt1",
                "executor_id": "gpt2", "objective": "Recover existing admission",
                "max_cycles": 1})
            self.assertFalse(response.is_error, str(response))
            state = json.loads(response.content[0].text)
            self.assertEqual(state["delivery_admission"], "UNKNOWN")
            self.assertNotIn("private transport diagnostic", str(response))
            self.assertEqual(attempts, [state["chain_id"]])
            status = await owner.call_tool("task_chain_status",
                                          {"chain_id": state["chain_id"]})
            self.assertFalse(status.is_error, str(status))
            saved = json.loads(status.content[0].text)
            self.assertEqual(saved["chain_id"], state["chain_id"])
            self.assertEqual(saved["phase"], "DISPATCH_PLANNING")
            self.assertEqual(saved["next_task_id"], state["next_task_id"])
            self.assertEqual(attempts, [state["chain_id"]])

            # A lost/uncertain offer is not a reason to invoke the external
            # host hook a second time, even after owner server reconstruction.
        restarted = MCPServer("Reconstructed disposable owner")
        register_task_owner_tools(restarted, self.store, principals,
                                  launch_admitted=failed_launch)
        async with Client(restarted) as owner:
            replay = await owner.call_tool("task_chain_admit", {
                "request_id": "owner-launch-exception", "planner_id": "gpt1",
                "executor_id": "gpt2", "objective": "Recover existing admission",
                "max_cycles": 1})
            self.assertFalse(replay.is_error, str(replay))
            restored = json.loads(replay.content[0].text)
            self.assertEqual(restored["chain_id"], state["chain_id"])
            self.assertEqual(restored["delivery_admission"], "UNKNOWN")
            self.assertEqual(attempts, [state["chain_id"]])

