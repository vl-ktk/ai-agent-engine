"""Composition acceptance with an independently provisioned fixture approval."""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_browser_runtime as runtime_fixtures
from tests import test_task_chain_delivery as chain_fixtures

if runtime_fixtures.LINUX:
    from ai_agent_engine.agent_message_bus import MessagePrincipal
    from ai_agent_engine.host_delivery_binding import HostDeliveryBinding
    from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, DispatchApproval
    from ai_agent_engine.task_chain import TaskChain
    from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization


@unittest.skipUnless(runtime_fixtures.LINUX, "POSIX private host approval")
class HostDeliveryBindingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime, self.context = runtime_fixtures.fixture(self.root)
        self.routes, self.store, _ = runtime_fixtures.RuntimeTests.rotation_fixture(self)
        self.chain = TaskChain(self.store, {
            a: MessagePrincipal("owner", "project", a, frozenset({b}))
            for a, b in (("gpt1", "gpt2"), ("gpt2", "gpt1"))
        })
        self.store._task_chain = self.chain
        state = self.chain.admit(request_id="host-binding-fixture",
            planner_id="gpt1", executor_id="gpt2", objective="Sum 2 and 4, then mean.",
            max_cycles=2)
        with self.store._transaction():
            record = self.chain._record(state["chain_id"])
            spec = self.chain._decode(record)
        self.auth = ChainDeliveryAuthorization("owner", "project", state["chain_id"],
            record[1], "gpt1", "gpt2", 1, 1, spec["expires_at"])
        self.path = self.root / "approved.json"
        self.binding = HostDeliveryBinding(self.runtime, self.store, self.path)

    def start(self, key="request_0001"):
        return self.runtime.start(key, "Fixture", "Existing scoped test only")

    async def asyncTearDown(self):
        await self.runtime.aclose()

    def approve(self, **overrides):
        doc = dict(authorization=asdict(self.auth),
            browser_task_id=self.runtime.status()["task_id"],
            chatgpt_project_id="g-p-fixture")
        doc.update(overrides)
        self.path.write_text(json.dumps(doc), encoding="utf-8")
        self.path.chmod(0o600)

    async def test_no_private_approval_no_coordinator(self):
        self.assertIsNone(self.binding.take())
        self.approve(browser_task_id="other")
        self.assertIsNone(self.binding.take())
        self.approve()
        self.path.chmod(0o644)
        self.assertIsNone(self.binding.take())

    async def test_exact_approval_composes_existing_runtime_once(self):
        self.approve()
        port = chain_fixtures.ChainDeliveryTests._port(self)
        dispatcher = CapabilityDispatcher(self.store, self.routes, port)
        async def dispatch(task_id, recipient_id, revision, operation_id, *, allowed_agents):
            self.assertEqual(allowed_agents, frozenset({"gpt1", "gpt2"}))
            return dispatcher.dispatch(DispatchApproval(task_id, recipient_id, revision))
        with patch.object(self.runtime, "dispatch_capability_task",
                          new=AsyncMock(side_effect=dispatch)) as send:
            runner = self.binding.take()
            self.assertIsNotNone(runner)
            self.assertIsNone(self.binding.take())
            state = await runner.run_ready_async()
            self.assertEqual((state["phase"], state["completed_cycles"]), ("COMPLETE", 2))
            self.assertEqual(send.await_count, 5)
            self.assertIsNone(self.binding.take())

    async def test_approval_revocation_stops_before_transport(self):
        self.approve()
        runner = self.binding.take()
        self.assertIsNotNone(runner)
        self.path.unlink()
        with patch.object(self.runtime, "dispatch_capability_task",
                          new=AsyncMock()) as send:
            state = await runner.run_ready_async()
            self.assertEqual(state["reason"], "CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
            send.assert_not_awaited()
        self.approve()
        self.assertIsNone(self.binding.take())
