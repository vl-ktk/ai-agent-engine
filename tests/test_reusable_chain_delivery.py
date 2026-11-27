"""Offline checks of the reusable owner-admitted chain delivery host.

No browser, no provider, no chat and no server is touched here. The runtime,
the SQLite writer, the durable chain and the live route registry are real; the
chat selection and the external transport are replaced by local doubles.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.browser_operator import BrowserPolicy
from ai_agent_engine.browser_runtime import OwnerBrowserRuntime
from ai_agent_engine.chatgpt_web_routes import (
    BrowserChatObservation, ChatGPTProjectRouteRegistry,
)
from ai_agent_engine.reusable_chain_delivery import ReusableChainDeliveryHost
from ai_agent_engine.task_api import OwnerScope, TaskInbox
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_capabilities import TaskCapabilityStore
from ai_agent_engine.task_chain import TaskChain
from ai_agent_engine.task_connector_http import TaskConnectorRouter
from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
from ai_agent_engine.task_storage import SQLiteTaskStore


class ReusableChainDeliveryTests(unittest.IsolatedAsyncioTestCase):
    """The host offers owner-admitted chains to the existing delivery loop."""

    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("db", "tasks", "leases"):
            (self.root / name).mkdir(mode=0o700, exist_ok=True)
        for name in ("tasks", "leases"):
            (self.root / name / "web18").mkdir(mode=0o700, exist_ok=True)
        inbox = TaskInbox(store=SQLiteTaskStore(self.root / "db" / "tasks.sqlite"),
                          workspace_root=WorkspaceRoot(self.root / "tasks"))
        self.runtime = OwnerBrowserRuntime(
            inbox, OwnerScope("owner", frozenset({"project"})),
            project_id="project", worker_id="browser-worker",
            policy=BrowserPolicy(("chatgpt.com",), allowed_url_prefixes=()),
            browser_lock_root=WorkspaceRoot(self.root / "leases"),
            browser_lock_name="web18", grant_seconds=3600)
        self.addAsyncCleanup(self.runtime.aclose)
        db = self.runtime.inbox._store._db()
        lock = self.runtime.inbox._lock
        self.store = TaskCapabilityStore(AgentMessageBus(
            db, lock, owner_id="owner", project_id="project"))
        self.routes = ChatGPTProjectRouteRegistry(
            db, lock, owner_id="owner", project_id="project",
            chatgpt_project_id="g-p-fixture",
            allowed_agents=frozenset({"gpt1", "gpt2"}))
        for number, agent in enumerate(("gpt1", "gpt2"), 1):
            conversation = str(UUID(int=number))
            self.routes.bind_initial(agent_id=agent, observation=BrowserChatObservation(
                "owner", "project", agent, "g-p-fixture", conversation,
                "https://chatgpt.com/g/g-p-fixture/c/" + conversation, True))
        self.principals = {
            "gpt1": MessagePrincipal("owner", "project", "gpt1", frozenset({"gpt2"})),
            "gpt2": MessagePrincipal("owner", "project", "gpt2", frozenset({"gpt1"})),
        }
        self.chain = TaskChain(self.store, self.principals)
        self.store._task_chain = self.chain
        self.store._exchange_recovery = ExchangeRecovery(self.store, self.principals)
        self.router = TaskConnectorRouter(
            None, None, worker_token="b" * 48, other_tokens=("a" * 48,),
            recovery=self.store._exchange_recovery)
        self.opened = []

        async def open_chat(agent_id, operation_id, *, allowed_agents):
            self.opened.append((agent_id, operation_id, frozenset(allowed_agents)))

        self.host = ReusableChainDeliveryHost(
            self.runtime, self.store, open_chat=open_chat)
        self.host.attach_router(self.router)

    def start_task(self, request_id="owner-chain-task"):
        self.runtime.start(request_id, "Reusable chain delivery",
                           "Keep both registered project chats available and submit "
                           "every assigned task result through task_submit.")

    def admit(self, request_id, objective="Deliver the order"):
        return self.chain.admit(request_id=request_id, planner_id="gpt1",
                                executor_id="gpt2", objective=objective,
                                max_cycles=1)["chain_id"]

    async def test_foreign_store_is_refused(self):
        other = TaskCapabilityStore(AgentMessageBus(
            self.runtime.inbox._store._db(), self.runtime.inbox._lock,
            owner_id="owner", project_id="other-project"))
        with self.assertRaisesRegex(ValueError, "REUSABLE_CHAIN_DELIVERY_HOST_REQUIRED"):
            ReusableChainDeliveryHost(self.runtime, other)

    async def test_no_chain_is_offered_without_a_running_owner_task(self):
        # The host never creates or extends a browser grant on its own.
        chain_id = self.admit("order-without-task")
        self.assertFalse(await self.host.launch(chain_id))
        self.assertEqual(self.opened, [])
        self.assertIsNone(self.router._delivery)
        self.assertEqual(self.runtime.status()["status"], "IDLE")
        with self.runtime.inbox._lock:
            sessions = self.runtime.inbox._store._db().execute(
                "SELECT count(*) FROM web18_sessions").fetchone()[0]
        self.assertEqual(sessions, 0)

    async def test_offered_chain_carries_the_live_scope_and_expiry(self):
        self.start_task()
        chain_id = self.admit("order-one")
        self.assertTrue(await self.host.launch(chain_id))
        delivery = self.router._delivery
        self.assertIsNotNone(delivery)
        self.assertIs(delivery.chain, self.chain)
        authorization = delivery.authorization
        self.assertEqual(authorization.chain_id, chain_id)
        self.assertEqual(authorization.owner_id, "owner")
        self.assertEqual(authorization.project_id, "project")
        self.assertEqual(authorization.planner_id, "gpt1")
        self.assertEqual(authorization.executor_id, "gpt2")
        self.assertEqual(authorization.planner_route_revision, 1)
        self.assertEqual(authorization.executor_route_revision, 1)
        self.assertLessEqual(authorization.expires_at,
                             self.runtime.status()["expires_at"])
        self.assertEqual([call[0] for call in self.opened], ["gpt1", "gpt2"])
        self.assertTrue(all(call[1].startswith("chain_open_") for call in self.opened))
        self.assertEqual(self.opened[0][2], frozenset({"gpt1", "gpt2"}))

    async def test_second_order_waits_for_the_first_chain_to_finish(self):
        self.start_task()
        first = self.admit("order-first")
        second = self.admit("order-second")
        self.assertTrue(await self.host.launch(first))
        self.assertFalse(await self.host.launch(second))
        self.assertEqual(self.router._delivery.authorization.chain_id, first)
        # The finished chain releases the loop for the next order.
        self.router._delivery = None
        self.assertTrue(await self.host.launch(second))
        self.assertEqual(self.router._delivery.authorization.chain_id, second)
        self.assertNotEqual(first, second)

    async def test_expired_chain_is_never_offered(self):
        self.start_task()
        chain_id = self.admit("order-expired")
        with self.store._transaction():
            record = self.chain._record(chain_id)
            spec = json.loads(record[0])
            spec["expires_at"] = 1000.0
            data = json.dumps(spec, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), allow_nan=False)
            self.store._db.execute(
                "UPDATE ae_task_chains SET spec_json=?,spec_sha256=? WHERE chain_id=?",
                (data, sha256(data.encode()).hexdigest(), chain_id))
        self.assertEqual(self.chain.status(chain_id)["phase"], "HOLD")
        self.assertFalse(await self.host.launch(chain_id))
        self.assertIsNone(self.router._delivery)
        self.assertEqual(self.opened, [])

    async def test_missing_route_blocks_the_offer(self):
        self.start_task()
        chain_id = self.admit("order-without-route")
        with self.store._lock:
            self.store._db.execute(
                "DELETE FROM ae_chatgpt_routes WHERE agent_id='gpt2'")
        self.assertFalse(await self.host.launch(chain_id))
        self.assertIsNone(self.router._delivery)
        self.assertEqual(self.opened, [])

    async def test_unknown_chain_is_refused(self):
        self.start_task()
        self.assertFalse(await self.host.launch("chain_" + "0" * 32))
        self.assertFalse(await self.host.launch("not-a-chain"))
        self.assertIsNone(self.router._delivery)

    async def test_router_without_a_chain_binding_is_required(self):
        # The file-bound approval path and the reusable host are exclusive.
        from ai_agent_engine.host_delivery_binding import HostDeliveryBinding
        self.start_task()
        chain_id = self.admit("order-exclusive")
        binding = HostDeliveryBinding(self.runtime, self.store,
                                      Path(self.root / "approval.json"))
        router = TaskConnectorRouter(
            None, None, worker_token="b" * 48, other_tokens=("a" * 48,),
            recovery=self.store._exchange_recovery, delivery_binding=binding)
        host = ReusableChainDeliveryHost(self.runtime, self.store,
                                         open_chat=self.opened.append)
        host.attach_router(router)
        self.assertFalse(await host.launch(chain_id))
        self.assertIsNone(router._delivery)

    async def test_owner_mcp_admission_offers_the_chain_through_the_host(self):
        # One ordinary owner MCP call admits and offers the chain. A repeated
        # admission of the same order never offers or sends a second time.
        try:
            from mcp import Client
            from mcp.server import MCPServer
        except ImportError:
            self.skipTest("optional MCP SDK v2")
        from ai_agent_engine.task_capability_owner_mcp import register_task_owner_tools
        server = MCPServer("Disposable owner")
        register_task_owner_tools(server, self.store, self.principals,
                                  launch_admitted=self.host.launch)
        self.start_task()
        arguments = {"request_id": "owner-mcp-order", "planner_id": "gpt1",
                     "executor_id": "gpt2", "objective": "Deliver through the owner MCP",
                     "max_cycles": 1}
        async with Client(server) as owner:
            response = await owner.call_tool("task_chain_admit", arguments)
            self.assertFalse(response.is_error, str(response))
            state = json.loads(response.content[0].text)
            self.assertEqual(state["delivery_admission"], "OFFERED")
            delivery = self.router._delivery
            self.assertIsNotNone(delivery)
            self.assertEqual(delivery.authorization.chain_id, state["chain_id"])
            self.assertEqual(len(self.opened), 2)
            replay = await owner.call_tool("task_chain_admit", arguments)
            self.assertFalse(replay.is_error, str(replay))
            repeated = json.loads(replay.content[0].text)
            self.assertEqual(repeated["chain_id"], state["chain_id"])
            self.assertEqual(repeated["delivery_admission"], "OFFERED")
            self.assertIs(self.router._delivery, delivery)
            self.assertEqual(len(self.opened), 2)


if __name__ == "__main__":
    unittest.main()
