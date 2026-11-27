"""Event consumer tests with synthetic transport; no browser or provider calls."""
import asyncio
from contextlib import suppress
import json
import unittest

from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator
from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher
from ai_agent_engine.task_connector_http import TaskConnectorRouter
from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
from tests import test_task_capability_dispatch as fixtures
from tests import test_task_chain_delivery as chain_fixtures


class EventDeliveryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixtures.DispatchTests.setUp
    fixture = fixtures.DispatchTests.fixture
    _setup_chain = chain_fixtures.ChainDeliveryTests._setup_chain
    _port = chain_fixtures.ChainDeliveryTests._port

    def router(self, delivery=None):
        return TaskConnectorRouter(None, None, worker_token="b"*48,
            other_tokens=("a"*48,), recovery=self.recovery, delivery=delivery)

    def setup_delivery(self, mode, policy):
        chain, auth = self._setup_chain()
        self.store._task_chain = chain
        self.recovery = ExchangeRecovery(self.store, chain.principals)
        port = self._port(mode)
        dispatcher = CapabilityDispatcher(self.store, self.routes, port)
        async def send(approval, operation_id):
            dispatcher.dispatch(approval)
        return chain, auth, port, AsyncChainDeliveryCoordinator(
            chain, dispatcher, auth, policy, send)

    async def until(self, predicate):
        for _ in range(100):
            if predicate():
                return
            await asyncio.sleep(.025)
        self.fail("event consumer did not reach expected state")

    async def test_committed_result_wakes_authorized_delivery(self):
        chain, auth, port, delivery = self.setup_delivery(
            "wait", lambda a,p: True)
        router = self.router(delivery)
        consumer = asyncio.create_task(router._consume_internal())
        try:
            await self.until(lambda: port.calls == 1)
            self.assertEqual(chain.status(auth.chain_id)["phase"], "WAIT_PLANNING")
            request = port.request
            self.store.submit_result(request.approval.task_id, request.grant.token,
                kind="result", body=json.dumps({"type":"agent_task_proposal",
                "recipient_id":"gpt2","task":"sum 2 and 4"}))
            await self.until(lambda: port.calls == 2)
            self.assertEqual(chain.status(auth.chain_id)["phase"], "WAIT_EXECUTION")
            await asyncio.sleep(.3)
            self.assertEqual(port.calls, 2)
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer

    async def test_complete_disarms_delivery(self):
        chain, auth, port, delivery = self.setup_delivery(
            "result", lambda a,p: True)
        router = self.router(delivery)
        consumer = asyncio.create_task(router._consume_internal())
        try:
            await self.until(lambda: router._delivery is None)
            self.assertEqual(chain.status(auth.chain_id)["phase"], "COMPLETE")
            self.assertEqual(port.calls, 5)
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer

    async def test_missing_or_denied_policy_never_dispatches(self):
        chain, auth, port, delivery = self.setup_delivery(
            "wait", lambda a,p: False)
        self.assertIsNone(self.router()._delivery)
        router = self.router(delivery)
        consumer = asyncio.create_task(router._consume_internal())
        try:
            await self.until(lambda: router._delivery is None)
            self.assertEqual(port.calls, 0)
            self.assertEqual(chain.status(auth.chain_id)["phase"], "DISPATCH_PLANNING")
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer

    async def test_same_runtime_accepts_three_distinct_authorized_chains(self):
        # Real TaskChain/SQLite/dispatcher; only the external activation is synthetic.
        # The host supplies a fresh, independently authorized coordinator for each
        # admitted request, without provisioning a file or changing any grant.
        from ai_agent_engine.agent_message_bus import MessagePrincipal
        from ai_agent_engine.task_chain import TaskChain
        from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization
        from ai_agent_engine.task_capability_dispatch import ActivationReceipt
        from ai_agent_engine.chatgpt_web_send_only import SendStatus

        chain = TaskChain(self.store, {"gpt1": self.sender,
            "gpt2": MessagePrincipal("owner", "project", "gpt2", frozenset({"gpt1"}))})
        self.store._task_chain = chain
        self.recovery = ExchangeRecovery(self.store, chain.principals)
        router = self.router()
        offer = getattr(router, "offer_delivery", None)
        self.assertTrue(callable(offer), "reusable trusted-host admission is missing")
        results = []
        dispatch_ids = []
        parent = self

        class Port:
            def activate(self, req):
                task = req.approval.task_id
                dispatch_ids.append(task)
                body = json.loads(parent.store.read_task(task, req.grant.token)["body"])
                if body["type"] == "agent_task_planning":
                    result = {"type": "agent_task_proposal", "recipient_id": "gpt2",
                              "task": body["objective"].split("\n", 1)[0]}
                elif body["type"] == "approved_agent_task":
                    result = {"echo": body["task"]}
                    results.append(result["echo"])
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

        consumer = asyncio.create_task(router._consume_internal())
        try:
            chain_ids = set()
            for n, objective in enumerate(("Check alpha", "Check beta", "Check gamma")):
                state = chain.admit(request_id=f"repeatable-owner-{n}", planner_id="gpt1",
                                    executor_id="gpt2", objective=objective, max_cycles=1)
                cid = state["chain_id"]
                with self.store._transaction():
                    record = chain._record(cid)
                    spec = chain._decode(record)
                auth = ChainDeliveryAuthorization("owner", "project", cid, record[1],
                    "gpt1", "gpt2", 1, 1, spec["expires_at"])
                # A fixture-only independent policy; never used by a live browser.
                def policy(current, approval):
                    return current == auth
                delivery = AsyncChainDeliveryCoordinator(chain, dispatcher, auth, policy, send)
                self.assertTrue(offer(delivery))
                self.assertFalse(offer(delivery))
                await self.until(lambda: router._delivery is None)
                self.assertEqual(chain.status(cid)["phase"], "COMPLETE")
                self.assertFalse(offer(delivery))
                chain_ids.add(cid)
            self.assertEqual(len(chain_ids), 3)
            self.assertEqual(results, ["Check alpha", "Check beta", "Check gamma"])
            self.assertEqual(len(dispatch_ids), 9)
            self.assertEqual(len(set(dispatch_ids)), 9)
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer

    async def test_reusable_admission_keeps_independent_policy_required(self):
        chain, auth, port, delivery = self.setup_delivery("wait", lambda a,p: False)
        router = self.router()
        offer = getattr(router, "offer_delivery", None)
        self.assertTrue(callable(offer), "reusable trusted-host admission is missing")
        with self.assertRaises(ValueError):
            offer(object())
        self.assertTrue(offer(delivery))
        consumer = asyncio.create_task(router._consume_internal())
        try:
            await self.until(lambda: router._delivery is None)
            self.assertEqual(port.calls, 0)
            self.assertEqual(chain.status(auth.chain_id)["phase"], "DISPATCH_PLANNING")
        finally:
            consumer.cancel()
            with suppress(asyncio.CancelledError):
                await consumer
