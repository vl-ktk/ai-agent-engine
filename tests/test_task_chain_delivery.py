"""Synthetic transport acceptance only: no provider, browser or live service."""
from dataclasses import replace
import json
from contextlib import closing
import sqlite3
from threading import RLock

from ai_agent_engine.agent_message_bus import MessagePrincipal
from ai_agent_engine.task_capabilities import CapabilityDenied
from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher, ActivationReceipt
from ai_agent_engine.chatgpt_web_send_only import SendStatus
from ai_agent_engine.task_chain import TaskChain
from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization, ChainDeliveryCoordinator
import unittest
from tests import test_task_capability_dispatch as fixtures


class ChainDeliveryTests(unittest.TestCase):
    setUp = fixtures.DispatchTests.setUp
    fixture = fixtures.DispatchTests.fixture
    def _setup_chain(self):
        principals = {"gpt1": self.sender, "gpt2": MessagePrincipal(
            "owner", "project", "gpt2", frozenset({"gpt1"}))}
        chain = TaskChain(self.store, principals)
        state = chain.admit(request_id="chain-delivery-fixture", planner_id="gpt1",
                            executor_id="gpt2", objective="Sum 2 and 4, then mean.",
                            max_cycles=2)
        with self.store._transaction():
            spec, digest = chain._record(state["chain_id"])
        auth = ChainDeliveryAuthorization("owner", "project", state["chain_id"],
                                           digest, "gpt1", "gpt2", 1, 1, self.now+800)
        return chain, auth

    def _port(self, mode="result"):
        parent = self
        class Port:
            calls = 0
            def activate(self, req):
                self.calls += 1
                if mode == "unknown":
                    raise RuntimeError("synthetic uncertain delivery")
                if mode == "wait":
                    self.request = req
                    return ActivationReceipt(req.attempt_id, SendStatus.SUBMITTED)
                data = json.loads(parent.store.read_task(req.approval.task_id, req.grant.token)["body"])
                if data["type"] == "agent_task_planning":
                    answer = {"type":"agent_task_proposal","recipient_id":"gpt2","task":"sum 2 and 4"}
                elif data["type"] == "approved_agent_task":
                    answer = {"sum":6,"count":2} if data["task"]=="sum 2 and 4" else {"mean":3}
                else:
                    first = data["cycle"] == 1
                    parent.assertEqual(json.loads(data["result_body"]),
                                       {"sum":6,"count":2} if first else {"mean":3})
                    answer = {"type":"chain_review","in_reply_to":data["in_reply_to"],
                              "decision":"continue" if first else "finish",
                              "review":"Verified", "next_task":"mean from sum 6 count 2" if first else ""}
                parent.store.submit_result(req.approval.task_id, req.grant.token,
                                          kind="result",body=json.dumps(answer))
                return ActivationReceipt(req.attempt_id, SendStatus.SUBMITTED)
        return Port()

    def test_chain_delivery_runs_two_cycles_without_per_step_host_calls(self):
        chain, auth = self._setup_chain()
        port = self._port()
        d = CapabilityDispatcher(self.store, self.routes, port)
        approved = []
        def policy(a, approval):
            approved.append(approval.task_id)
            return a == auth
        c = ChainDeliveryCoordinator(chain, d, auth, policy)
        state = c.run_ready()
        self.assertEqual((state["phase"],state["completed_cycles"]),("COMPLETE",2))
        self.assertEqual(len(set(approved)),5)
        self.assertEqual(port.calls,5)
        self.assertEqual(c.run_ready(),state)
        self.assertEqual(port.calls,5)

    def test_chain_delivery_requires_transport_policy_and_pinned_admission(self):
        chain, auth = self._setup_chain()
        port = self._port()
        d = CapabilityDispatcher(self.store, self.routes, port)
        c = ChainDeliveryCoordinator(chain, d, auth, lambda a,p: False)
        state = c.run_ready()
        self.assertEqual(state["reason"],"CHAIN_DELIVERY_TRANSPORT_NOT_AUTHORIZED")
        self.assertEqual(port.calls,0)
        self.assertIsNone(self.store._row(state["next_task_id"]))
        with self.assertRaisesRegex(CapabilityDenied,"CHAIN_DELIVERY_AUTHORIZATION_CHANGED"):
            ChainDeliveryCoordinator(chain,d,replace(auth,spec_sha256="0"*64),
                                     lambda a,p: True).run_ready()
        c = ChainDeliveryCoordinator(chain,d,replace(auth,planner_route_revision=2),
                                     lambda a,p: True)
        self.assertEqual(c.run_ready()["reason"],"CHAIN_DELIVERY_ROUTE_CHANGED")
        self.assertEqual(port.calls,0)
        self.now += 801
        c = ChainDeliveryCoordinator(chain,d,auth,lambda a,p: True)
        self.assertEqual(c.run_ready()["reason"],"CHAIN_DELIVERY_AUTHORIZATION_EXPIRED")
        self.assertEqual(port.calls,0)

    def test_chain_delivery_unknown_not_resent_on_reopen(self):
        chain, auth = self._setup_chain()
        port = self._port("unknown")
        c = ChainDeliveryCoordinator(chain,CapabilityDispatcher(self.store,self.routes,port),
                                     auth,lambda a,p: True)
        state = c.run_ready()
        self.assertEqual((state["phase"],state["reason"]),("HOLD","UNKNOWN_SEND"))
        self.assertEqual(port.calls,1)
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            recovered=TaskChain(store,chain.principals)
            other=self._port()
            c=ChainDeliveryCoordinator(recovered,CapabilityDispatcher(store,routes,other),
                                       auth,lambda a,p: True)
            self.assertEqual(c.run_ready(),state)
            self.assertEqual(other.calls,0)

    def test_chain_delivery_wait_does_not_duplicate_send(self):
        chain, auth = self._setup_chain()
        port = self._port("wait")
        c = ChainDeliveryCoordinator(chain,CapabilityDispatcher(self.store,self.routes,port),
                                     auth,lambda a,p: True)
        state = c.run_ready()
        self.assertEqual(state["phase"],"WAIT_PLANNING")
        self.assertEqual(c.run_ready(),state)
        self.assertEqual(port.calls,1)


    def test_async_chain_uses_existing_journal_and_waits_for_actual_receipt(self):
        import asyncio
        from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator
        chain, auth = self._setup_chain()
        port = self._port()
        d = CapabilityDispatcher(self.store,self.routes,port)
        calls = []
        async def send(approval,operation_id):
            calls.append(operation_id)
            d.dispatch(approval)
        c = AsyncChainDeliveryCoordinator(chain,d,auth,lambda a,p: True,send)
        state = asyncio.run(c.run_until_wait_deadline(wait_seconds=0))
        self.assertEqual((state["phase"],state["completed_cycles"]),("COMPLETE",2))
        self.assertEqual(len(set(calls)),5)
        self.assertEqual(port.calls,5)
        self.assertEqual(asyncio.run(c.run_ready_async()),state)
        self.assertEqual(len(calls),5)

    def test_async_chain_lost_callback_before_journal_is_not_retried(self):
        import asyncio
        from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator
        chain,auth=self._setup_chain()
        port=self._port()
        d=CapabilityDispatcher(self.store,self.routes,port)
        calls=[]
        async def lost(approval,operation_id):
            calls.append(operation_id)
            raise RuntimeError("uncertain host callback")
        c=AsyncChainDeliveryCoordinator(chain,d,auth,lambda a,p: True,lost)
        state=asyncio.run(c.run_ready_async())
        self.assertEqual((state["phase"],state["reason"]),
                         ("HOLD","CHAIN_DELIVERY_OUTCOME_UNCERTAIN"))
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            recovered=TaskChain(store,chain.principals)
            other=self._port()
            c=AsyncChainDeliveryCoordinator(recovered,CapabilityDispatcher(store,routes,other),
                                            auth,lambda a,p: True,lost)
            self.assertEqual(asyncio.run(c.run_ready_async()),state)
        self.assertEqual(len(calls),1)
        self.assertEqual(port.calls,0)

    def test_async_chain_yields_at_wait_and_does_not_redispatch(self):
        import asyncio
        from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator
        chain,auth=self._setup_chain()
        port=self._port("wait")
        d=CapabilityDispatcher(self.store,self.routes,port)
        async def send(approval,operation_id):
            d.dispatch(approval)
        c=AsyncChainDeliveryCoordinator(chain,d,auth,lambda a,p: True,send)
        state=asyncio.run(c.run_until_wait_deadline(wait_seconds=0))
        self.assertEqual(state["phase"],"WAIT_PLANNING")
        self.assertEqual(asyncio.run(c.run_ready_async()),state)
        self.assertEqual(port.calls,1)
        self.store.submit_result(port.request.approval.task_id,port.request.grant.token,
            kind="result",body=json.dumps({"type":"agent_task_proposal",
            "recipient_id":"gpt2","task":"sum 2 and 4"}))
        state=asyncio.run(c.run_ready_async())
        self.assertEqual(state["phase"],"WAIT_EXECUTION")
        self.assertEqual(port.calls,2)
