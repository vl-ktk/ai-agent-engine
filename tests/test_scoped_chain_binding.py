"""Scoped runtime binding tests; no live provider or permission changes."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch, AsyncMock

from tests import test_browser_runtime as runtime_fixtures
from tests import test_task_chain_delivery as chain_fixtures

if runtime_fixtures.LINUX:
    from ai_agent_engine.agent_message_bus import MessagePrincipal
    from ai_agent_engine.task_capabilities import CapabilityDenied
    from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher
    from ai_agent_engine.task_chain import TaskChain
    from ai_agent_engine.task_chain_delivery import (
        ChainDeliveryAuthorization, bind_scoped_browser_chain,
    )


@unittest.skipUnless(runtime_fixtures.LINUX, "POSIX runtime fixture")
class ScopedChainBindingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime, self.context = runtime_fixtures.fixture(Path(self.temp.name))
        self.routes, self.store, _ = runtime_fixtures.RuntimeTests.rotation_fixture(self)
        self.chain = TaskChain(self.store, {
            a: MessagePrincipal("owner", "project", a, frozenset({b}))
            for a, b in (("gpt1", "gpt2"), ("gpt2", "gpt1"))
        })
        state = self.chain.admit(request_id="scoped-binding-fixture",
            planner_id="gpt1", executor_id="gpt2", objective="Sum 2 and 4, then mean.",
            max_cycles=2)
        with self.store._transaction():
            record = self.chain._record(state["chain_id"])
            spec = self.chain._decode(record)
        self.auth = ChainDeliveryAuthorization("owner", "project", state["chain_id"],
            record[1], "gpt1", "gpt2", 1, 1, spec["expires_at"])
        self.browser_task_id = self.runtime.status()["task_id"]
        self.port = chain_fixtures.ChainDeliveryTests._port(self)
        self.dispatcher = CapabilityDispatcher(self.store, self.routes, self.port)

    def start(self, key="request_0001"):
        return self.runtime.start(key, "Browser task", "Approved fixture only")

    async def asyncTearDown(self):
        await self.runtime.aclose()

    def bind(self, authorize, **overrides):
        args = dict(runtime=self.runtime, browser_task_id=self.browser_task_id,
                    authorize=authorize)
        args.update(overrides)
        return bind_scoped_browser_chain(self.chain, self.dispatcher, self.auth, **args)

    async def test_direct_runtime_entry_with_independent_exact_policy(self):
        approvals = []
        def authorize(auth, approval):
            approvals.append(approval)
            return auth == self.auth
        async def dispatch(task_id, recipient_id, revision, operation_id, *, allowed_agents):
            self.assertEqual(allowed_agents, frozenset({"gpt1", "gpt2"}))
            approval = approvals[-1]
            self.assertEqual((task_id, recipient_id, revision),
                             (approval.task_id, approval.recipient_id, approval.route_revision))
            return self.dispatcher.dispatch(approval)
        with patch.object(self.runtime, "dispatch_capability_task",
                          new=AsyncMock(side_effect=dispatch)) as send:
            runner = self.bind(authorize)
            state = await runner.run_until_wait_deadline(wait_seconds=0)
            self.assertEqual((state["phase"], state["completed_cycles"]), ("COMPLETE", 2))
            self.assertEqual(send.await_count, 5)
            self.assertEqual(len(set(a.task_id for a in approvals)), 5)
            self.assertEqual(await runner.run_ready_async(), state)
            self.assertEqual(send.await_count, 5)

    async def test_denial_and_wrong_task_do_not_call_runtime(self):
        with patch.object(self.runtime, "dispatch_capability_task",
                          new=AsyncMock()) as send:
            with self.assertRaisesRegex(CapabilityDenied, "CHAIN_BROWSER_TASK_HOLD"):
                self.bind(lambda a, p: True, browser_task_id="other")
            runner = self.bind(lambda a, p: False)
            state = await runner.run_ready_async()
            self.assertEqual(state["reason"], "CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
            send.assert_not_awaited()

    async def test_existing_task_must_still_be_active_after_host_decision(self):
        def policy(auth, approval):
            self.runtime._busy = True
            return True
        with patch.object(self.runtime, "dispatch_capability_task",
                          new=AsyncMock()) as send:
            runner = self.bind(policy)
            try:
                state = await runner.run_ready_async()
                self.assertEqual(state["reason"], "CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
                send.assert_not_awaited()
            finally:
                self.runtime._busy = False
