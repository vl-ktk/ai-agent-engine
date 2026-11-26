"""Capability dispatch acceptance with an explicitly synthetic activation port."""
from contextlib import closing
from pathlib import Path
import sqlite3
import json
from threading import RLock
import tempfile
import unittest
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.task_capabilities import TaskCapabilityStore
from ai_agent_engine.task_correlated_return import reserve_correlated_return, result_digest
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry, BrowserChatObservation
from ai_agent_engine.chatgpt_web_send_only import SendStatus
from ai_agent_engine.task_capability_dispatch import (
    CapabilityDispatcher, DispatchApproval, DispatchHold, ActivationReceipt,
)


class SyntheticPort:
    def __init__(self, store, *, mode="result"):
        self.store = store
        self.mode = mode
        self.calls = 0
        self.fenced = False

    def activate(self, request):
        self.calls += 1
        task = request.approval.task_id
        self.fenced = self.store._db.execute(
            "SELECT status FROM ae_capability_dispatch WHERE task_id=?", (task,)
        ).fetchone() == ("UNKNOWN_SEND",)
        if self.mode == "crash":
            raise KeyboardInterrupt()
        if self.mode == "unknown":
            raise RuntimeError("synthetic transport failure")
        if self.mode == "not_sent":
            return ActivationReceipt(request.attempt_id, SendStatus.NOT_SENT)
        if self.mode == "wrong_receipt":
            return ActivationReceipt("wrong", SendStatus.SUBMITTED)
        read = self.store.read_task(task, request.grant.token)
        self.store.submit_result(task, request.grant.token, kind="result",
                                 body=read["body"]+" completed")
        return ActivationReceipt(request.attempt_id, SendStatus.SUBMITTED)


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/"tasks.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.lock = RLock()
        self.now = 1000.0
        self.store, self.routes = self.fixture(self.db,self.lock)
        for n, agent in enumerate(("gpt1","gpt2"),1):
            cid = str(UUID(int=n))
            url = "https://chatgpt.com/g/g-p-fixture/c/"+cid
            self.routes.bind_initial(agent_id=agent,observation=BrowserChatObservation(
                "owner","project",agent,"g-p-fixture",cid,url,True))
        self.sender = MessagePrincipal("owner","project","gpt1",frozenset({"gpt2"}))
        self.task = self.store.assign(self.sender,recipient_id="gpt2",
            body="synthetic",request_id="dispatch-case-01")["task_id"]
        self.approval = DispatchApproval(self.task,"gpt2",1)

    def fixture(self, db, lock):
        bus = AgentMessageBus(db,lock,owner_id="owner",project_id="project",
                              clock=lambda:self.now)
        return (TaskCapabilityStore(bus,clock=lambda:self.now),
                ChatGPTProjectRouteRegistry(db,lock,owner_id="owner",project_id="project",
                    chatgpt_project_id="g-p-fixture",allowed_agents=frozenset({"gpt1","gpt2"})))

    def test_complete_without_legacy_queue_or_duplicate_send(self):
        port = SyntheticPort(self.store)
        d = CapabilityDispatcher(self.store,self.routes,port)
        self.assertEqual(d.dispatch(self.approval).status,"RESULT_RECORDED")
        self.assertTrue(port.fenced)
        self.assertEqual(self.store.collect_result(self.task)["body"],"synthetic completed")
        self.assertEqual(d.dispatch(self.approval).status,"RESULT_RECORDED")
        self.assertEqual(port.calls,1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ae_agent_messages").fetchone()[0],0)
        self.assertNotIn("token",str(self.db.execute("PRAGMA table_info(ae_capability_dispatch)").fetchall()))

    def test_correlated_round_trip_survives_restart_without_duplicate_delivery(self):
        # This exercises the existing dispatcher in both directions, not a
        # real chat or autonomous activation. Each dispatch is explicit.
        outbound = SyntheticPort(self.store)
        d = CapabilityDispatcher(self.store, self.routes, outbound)
        self.assertEqual(d.dispatch(self.approval).status, "RESULT_RECORDED")
        receipt = self.store.collect_result(self.task)
        reverse = MessagePrincipal("owner", "project", "gpt2", frozenset({"gpt1"}))
        args = dict(parent_task_id=self.task, expected_recipient_id="gpt1",
                    approved_result_digest=result_digest(receipt))
        child = reserve_correlated_return(self.store, reverse, **args)
        self.assertNotEqual(child["task_id"], self.task)
        self.assertEqual(child["in_reply_to"], self.task)
        # Reopen before returning to simulate a host restart after reservation.
        with closing(sqlite3.connect(self.path)) as db:
            store, routes = self.fixture(db, RLock())
            replay = reserve_correlated_return(store, reverse, **args)
            self.assertEqual(replay["task_id"], child["task_id"])
            port = SyntheticPort(store)
            dispatcher = CapabilityDispatcher(store, routes, port)
            approval = DispatchApproval(child["task_id"], "gpt1", 1)
            self.assertEqual(dispatcher.dispatch(approval).status, "RESULT_RECORDED")
            self.assertTrue(port.fenced)
            returned = store.collect_result(child["task_id"])
            self.assertEqual(returned["agent_id"], "gpt1")
            self.assertEqual(returned["correlation_id"], child["task_id"])
            self.assertTrue(returned["body"].endswith(" completed"))
            data = json.loads(returned["body"].removesuffix(" completed"))
            self.assertEqual(data["in_reply_to"], self.task)
            self.assertEqual(data["from_agent"], "gpt2")
            self.assertEqual(data["result_body"], receipt["body"])
            self.assertEqual(store.collect_result(self.task), receipt)
            self.assertEqual(dispatcher.dispatch(approval).status, "RESULT_RECORDED")
            self.assertEqual(reserve_correlated_return(store, reverse, **args)["task_id"],
                             child["task_id"])
            self.assertEqual(port.calls, 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_agent_messages").fetchone()[0], 0)
        self.assertEqual(outbound.calls, 1)

    def test_crash_restart_keeps_unknown_fence_and_grant(self):
        port = SyntheticPort(self.store,mode="crash")
        d = CapabilityDispatcher(self.store,self.routes,port)
        with self.assertRaises(KeyboardInterrupt):
            d.dispatch(self.approval)
        with closing(sqlite3.connect(self.path)) as db:
            store,routes = self.fixture(db,RLock())
            other = SyntheticPort(store)
            recovered = CapabilityDispatcher(store,routes,other)
            self.assertEqual(recovered.dispatch(self.approval).status,"UNKNOWN_SEND")
            self.assertEqual(other.calls,0)
            self.assertEqual(recovered.state(self.task).generation,1)

    def test_unknown_or_not_sent_never_implicitly_retried(self):
        for n,mode in enumerate(("unknown","not_sent","wrong_receipt")):
            task = self.store.assign(self.sender,recipient_id="gpt2",
                body="synthetic",request_id="dispatch-mode-"+str(n))["task_id"]
            approval = DispatchApproval(task,"gpt2",1)
            p = SyntheticPort(self.store,mode=mode)
            d = CapabilityDispatcher(self.store,self.routes,p)
            expected = "NOT_SENT" if mode=="not_sent" else "UNKNOWN_SEND"
            self.assertEqual(d.dispatch(approval).status,expected)
            self.assertEqual(d.dispatch(approval).status,expected)
            self.assertEqual(p.calls,1)

    def test_reject_wrong_recipient_revision_and_preexisting_grant(self):
        port = SyntheticPort(self.store)
        d = CapabilityDispatcher(self.store,self.routes,port)
        for approval,code in ((DispatchApproval(self.task,"gpt1",1),"ASSIGNMENT_DENIED"),
                              (DispatchApproval(self.task,"gpt2",2),"ROUTE_REVISION_CHANGED")):
            with self.assertRaisesRegex(DispatchHold,code):
                d.dispatch(approval)
        self.assertIsNone(self.store._row(self.task))
        self.store.issue(self.task,agent_id="gpt2",expected_generation=0)
        with self.assertRaisesRegex(DispatchHold,"GRANT_ALREADY_ISSUED"):
            d.dispatch(self.approval)
        self.assertEqual(port.calls,0)

    def test_expired_assignment_has_no_effect(self):
        p = SyntheticPort(self.store)
        d = CapabilityDispatcher(self.store,self.routes,p)
        self.now += 1000
        with self.assertRaisesRegex(DispatchHold,"ASSIGNMENT_DENIED"):
            d.dispatch(self.approval)
        self.assertIsNone(self.store._row(self.task))
        self.assertEqual(p.calls,0)

    def test_exchange_snapshot_recovers_each_step_without_sending(self):
        from ai_agent_engine.task_exchange_state import (
            inspect_agent_exchange, advance_owner_exchange)
        from ai_agent_engine.task_capabilities import CapabilityDenied

        reverse = MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        root = self.store.assign(reverse, recipient_id="gpt1",
            body=json.dumps({"type":"agent_task_planning","recipient_id":"gpt2",
                             "objective":"create a test"}),request_id="exchange-root-01")["task_id"]

        class ProposalPort:
            def __init__(self, store):
                self.store, self.calls = store, 0
            def activate(self, request):
                self.calls += 1
                task = request.approval.task_id
                body = json.loads(self.store.read_task(task,request.grant.token)["body"])
                if body["type"] == "agent_task_planning":
                    result = json.dumps({"type":"agent_task_proposal","recipient_id":"gpt2",
                                         "task":"Calculate 7*8"})
                elif body["type"] == "approved_agent_task":
                    result = "56"
                else:
                    result = "ACK: "+body["in_reply_to"]
                self.store.submit_result(task,request.grant.token,kind="result",body=result)
                return ActivationReceipt(request.attempt_id,SendStatus.SUBMITTED)

        port = ProposalPort(self.store)
        d = CapabilityDispatcher(self.store,self.routes,port)
        def inspect():
            return inspect_agent_exchange(d,root)
        from ai_agent_engine.task_exchange_state import inspect_owner_exchange
        principals={"gpt1":self.sender,"gpt2":reverse}
        self.assertEqual(inspect().phase,"DISPATCH_PLANNING")
        self.assertEqual(inspect_owner_exchange(self.store,principals,root),inspect())
        self.assertEqual(port.calls,0)
        d.dispatch(DispatchApproval(root,"gpt1",1))
        snapshot = inspect()
        self.assertEqual(snapshot.phase,"APPROVE_PROPOSAL")
        self.assertEqual(snapshot.result_digest,result_digest(self.store.collect_result(root)))
        def advance(phase, digest):
            return advance_owner_exchange(self.store,principals,root,
                expected_phase=phase,approved_result_digest=digest)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_APPROVAL_CHANGED"):
            advance("APPROVE_PROPOSAL","0"*64)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_STEP_CHANGED"):
            advance("APPROVE_RETURN",snapshot.result_digest)
        next_state=advance("APPROVE_PROPOSAL",snapshot.result_digest)
        execution=next_state.execution_task_id
        self.assertEqual(next_state.phase,"DISPATCH_EXECUTION")
        self.assertEqual(next_state.next_task_id,execution)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_STEP_CHANGED"):
            advance("APPROVE_PROPOSAL",snapshot.result_digest)
        self.assertEqual(port.calls,1)
        self.assertEqual(inspect().phase,"DISPATCH_EXECUTION")
        d.dispatch(DispatchApproval(execution,"gpt2",1))
        snapshot = inspect()
        self.assertEqual(snapshot.phase,"APPROVE_RETURN")
        self.assertEqual(snapshot.execution_task_id,execution)
        next_state=advance("APPROVE_RETURN",snapshot.result_digest)
        returned=next_state.return_task_id
        self.assertEqual(next_state.phase,"DISPATCH_RETURN")
        self.assertEqual(next_state.next_task_id,returned)
        self.assertEqual(port.calls,2)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_STEP_CHANGED"):
            advance("APPROVE_RETURN",snapshot.result_digest)
        self.assertEqual(inspect().phase,"DISPATCH_RETURN")
        d.dispatch(DispatchApproval(returned,"gpt1",1))
        self.assertEqual(inspect().phase,"COMPLETE")
        self.assertEqual(port.calls,3)
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            other=ProposalPort(store)
            recovered=CapabilityDispatcher(store,routes,other)
            final=inspect_agent_exchange(recovered,root)
            self.assertEqual((final.phase,final.execution_task_id,final.return_task_id),
                             ("COMPLETE",execution,returned))
            self.assertEqual(other.calls,0)
            self.assertEqual(inspect_owner_exchange(store,principals,root),final)
            with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_STEP_CHANGED"):
                advance_owner_exchange(store,principals,root,expected_phase="APPROVE_RETURN",
                    approved_result_digest=snapshot.result_digest)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],4)
            with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_SOURCE_DENIED"):
                inspect_owner_exchange(store,{"gpt1":self.sender},root)

    def test_exchange_snapshot_holds_unknown_send_and_manual_grant(self):
        from ai_agent_engine.task_exchange_state import inspect_agent_exchange
        reverse=MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        body=json.dumps({"type":"agent_task_planning","recipient_id":"gpt2","objective":"test"})
        root=self.store.assign(reverse,recipient_id="gpt1",body=body,
                               request_id="exchange-unknown-01")["task_id"]
        p=SyntheticPort(self.store,mode="unknown")
        d=CapabilityDispatcher(self.store,self.routes,p)
        d.dispatch(DispatchApproval(root,"gpt1",1))
        for _ in range(2):
            snapshot=inspect_agent_exchange(d,root)
            self.assertEqual((snapshot.phase,snapshot.reason),("HOLD","UNKNOWN_SEND"))
        self.assertEqual(p.calls,1)
        root=self.store.assign(reverse,recipient_id="gpt1",body=body,
                               request_id="exchange-manual-01")["task_id"]
        self.store.issue(root,agent_id="gpt1",expected_generation=0)
        self.assertEqual(inspect_agent_exchange(d,root).reason,"UNTRACKED_GRANT")


    def coordinator_fixture(self, port_mode="complete", approved="Calculate 7*8"):
        from hashlib import sha256
        from ai_agent_engine.task_exchange_coordinator import (
            ExchangeAuthorization, ExchangeCoordinator)
        reverse=MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        principals={"gpt1":self.sender,"gpt2":reverse}
        body=json.dumps({"type":"agent_task_planning","recipient_id":"gpt2",
                         "objective":"Formulate the approved arithmetic task"})
        root=self.store.assign(reverse,recipient_id="gpt1",body=body,
                               request_id="coordinator-root-01")["task_id"]
        authorization=ExchangeAuthorization("owner","project",root,
            sha256(body.encode()).hexdigest(),"gpt1","gpt2",1,1,
            approved,self.now+800)

        class Port:
            def __init__(self,store):
                self.store,self.calls,self.pending=store,0,None
            def activate(self,request):
                self.calls+=1
                if port_mode=="unknown":
                    return ActivationReceipt(request.attempt_id,SendStatus.UNKNOWN_SEND)
                task=request.approval.task_id
                data=json.loads(self.store.read_task(task,request.grant.token)["body"])
                if data["type"]=="agent_task_planning":
                    result=json.dumps({"type":"agent_task_proposal","recipient_id":"gpt2",
                                      "task":"Calculate 7*8"})
                elif data["type"]=="approved_agent_task":
                    result="56"
                else:
                    result="ACK: "+data["in_reply_to"]
                if port_mode=="async":
                    self.pending=(task,request.grant.token,result)
                else:
                    self.store.submit_result(task,request.grant.token,kind="result",body=result)
                return ActivationReceipt(request.attempt_id,SendStatus.SUBMITTED)
            def complete(self):
                task,token,result=self.pending
                self.store.submit_result(task,token,kind="result",body=result)
                self.pending=None
        port=Port(self.store)
        d=CapabilityDispatcher(self.store,self.routes,port)
        return ExchangeCoordinator(d,principals,authorization),port,Port

    def test_coordinator_runs_approved_exchange_and_recovers_without_repeat(self):
        from ai_agent_engine.task_exchange_coordinator import ExchangeCoordinator
        c,p,Port=self.coordinator_fixture()
        final=c.run_ready()
        self.assertEqual(final.phase,"COMPLETE")
        self.assertEqual(p.calls,3)
        self.assertEqual(c.run_ready(),final)
        self.assertEqual(p.calls,3)
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            port=Port(store)
            recovered=ExchangeCoordinator(CapabilityDispatcher(store,routes,port),
                                          c.principals,c.authorization)
            self.assertEqual(recovered.run_ready(),final)
            self.assertEqual(port.calls,0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],4)

    def test_coordinator_yields_until_each_real_result(self):
        c,p,_=self.coordinator_fixture(port_mode="async")
        for index,phase in enumerate(("WAIT_PLANNING","WAIT_EXECUTION","WAIT_RETURN"),1):
            self.assertEqual(c.run_ready().phase,phase)
            self.assertEqual(p.calls,index)
            self.assertEqual(c.run_ready().phase,phase)
            self.assertEqual(p.calls,index)
            p.complete()
        self.assertEqual(c.run_ready().phase,"COMPLETE")
        self.assertEqual(p.calls,3)

    def test_coordinator_holds_unknown_and_unapproved_proposal(self):
        c,p,_=self.coordinator_fixture(port_mode="unknown")
        self.assertEqual(c.run_ready().reason,"UNKNOWN_SEND")
        self.assertEqual(c.run_ready().reason,"UNKNOWN_SEND")
        self.assertEqual(p.calls,1)

    def test_coordinator_rejects_proposal_outside_approved_content(self):
        c,p,_=self.coordinator_fixture(approved="Calculate 8*9")
        state=c.run_ready()
        self.assertEqual((state.phase,state.reason),("HOLD","PROPOSAL_OUTSIDE_APPROVED_TASK"))
        self.assertIsNone(state.execution_task_id)
        self.assertEqual(p.calls,1)
        self.assertEqual(c.run_ready(),state)

    def test_coordinator_binds_scope_root_expiry_and_route(self):
        from dataclasses import replace
        from ai_agent_engine.task_exchange_coordinator import ExchangeCoordinator
        from ai_agent_engine.task_capabilities import CapabilityDenied
        c,p,_=self.coordinator_fixture()
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_AUTHORIZATION_DENIED"):
            ExchangeCoordinator(c.dispatcher,c.principals,replace(c.authorization,project_id="other"))
        wrong=ExchangeCoordinator(c.dispatcher,c.principals,
                                   replace(c.authorization,planning_body_sha256="0"*64))
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_AUTHORIZATION_CHANGED"):
            wrong.run_ready()
        expired=ExchangeCoordinator(c.dispatcher,c.principals,
                                     replace(c.authorization,expires_at=self.now))
        self.assertEqual(expired.run_ready().reason,"EXCHANGE_AUTHORIZATION_EXPIRED")
        stale=ExchangeCoordinator(c.dispatcher,c.principals,
                                   replace(c.authorization,planner_route_revision=2))
        self.assertEqual(stale.run_ready().reason,"ROUTE_REVISION_CHANGED")
        self.assertEqual(p.calls,0)


    def test_recovery_admits_once_and_resumes_after_reopen(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_capabilities import CapabilityDenied
        from dataclasses import replace
        c,p,Port=self.coordinator_fixture(port_mode="async")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_AUTHORIZATION_MISSING"):
            recovery.resume(root)
        self.assertEqual(recovery.admit(c.authorization)["status"],"RECORDED")
        self.assertEqual(recovery.admit(c.authorization)["status"],"ALREADY_RECORDED")
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_AUTHORIZATION_CONFLICT"):
            recovery.admit(replace(c.authorization,approved_task="Changed"))
        self.assertEqual(recovery.resume(root).phase,"WAIT_PLANNING")
        p.complete()
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            port=Port(store)
            restored=ExchangeRecovery(CapabilityDispatcher(store,routes,port),c.principals)
            state=restored.on_result(root,root)
            self.assertEqual(state.phase,"WAIT_EXECUTION")
            self.assertEqual(port.calls,1)
            self.assertEqual(restored.on_result(root,root),state)
            self.assertEqual(port.calls,1)
            port.complete()
            state=restored.on_result(root,state.execution_task_id)
            self.assertEqual(state.phase,"WAIT_RETURN")
            self.assertEqual(port.calls,2)
            port.complete()
            state=restored.on_result(root,state.return_task_id)
            self.assertEqual(state.phase,"COMPLETE")
            self.assertEqual(restored.resume(root),state)
            self.assertEqual(port.calls,2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],4)
        self.assertEqual(p.calls,1)

    def test_recovery_rejects_unrelated_and_uncommitted_events(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_capabilities import CapabilityDenied
        c,p,_=self.coordinator_fixture(port_mode="async")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        recovery.resume(root)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_EVENT_NOT_COMMITTED"):
            recovery.on_result(root,root)
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_EVENT_UNRELATED"):
            recovery.on_result(root,self.task)
        self.assertEqual(p.calls,1)

    def test_recovery_does_not_renew_expired_or_corrupt_authorization(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_capabilities import CapabilityDenied
        c,p,_=self.coordinator_fixture()
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        self.now+=801
        self.assertEqual(recovery.resume(root).reason,"EXCHANGE_AUTHORIZATION_EXPIRED")
        with self.store._transaction():
            self.db.execute("UPDATE ae_exchange_authorizations SET authorization_sha256=?",
                            ("0"*64,))
        with self.assertRaisesRegex(CapabilityDenied,"EXCHANGE_AUTHORIZATION_CORRUPT"):
            recovery.resume(root)
        self.assertEqual(p.calls,0)


    def test_result_signal_and_durable_event_drain_across_reopen(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        c,p,Port=self.coordinator_fixture(port_mode="async")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        self.assertEqual(recovery.resume(root).phase,"WAIT_PLANNING")
        self.assertFalse(self.store.result_ready.is_set())
        self.assertIsNone(recovery.consume_next_result(root))
        p.complete()
        self.assertTrue(self.store.result_ready.is_set())
        self.assertEqual(recovery.pending_results(root),(root,))
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            port=Port(store)
            restored=ExchangeRecovery(CapabilityDispatcher(store,routes,port),c.principals)
            # In-memory signal is gone, committed result is not.
            self.assertFalse(store.result_ready.is_set())
            self.assertEqual(restored.pending_results(root),(root,))
            state=restored.consume_next_result(root)
            self.assertEqual(state.phase,"WAIT_EXECUTION")
            self.assertEqual(port.calls,1)
            self.assertIsNone(restored.consume_next_result(root))
            port.complete()
            self.assertTrue(store.result_ready.is_set())
            store.result_ready.clear()
            self.assertEqual(restored.pending_results(root),(state.execution_task_id,))
            state=restored.consume_next_result(root)
            self.assertEqual(state.phase,"WAIT_RETURN")
            port.complete()
            self.assertEqual(restored.pending_results(root),(state.return_task_id,))
            state=restored.consume_next_result(root)
            self.assertEqual(state.phase,"COMPLETE")
            self.assertIsNone(restored.consume_next_result(root))
            self.assertEqual(port.calls,2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_exchange_result_consumed").fetchone()[0],3)
        self.assertEqual(p.calls,1)

    def test_event_replay_after_progress_before_ack_has_no_duplicate(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        c,p,_=self.coordinator_fixture(port_mode="async")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        recovery.resume(root)
        p.complete()
        # Simulate crash after advancing, before event-consumed marker.
        state=recovery.on_result(root,root)
        self.assertEqual(state.phase,"WAIT_EXECUTION")
        self.assertEqual(p.calls,2)
        self.assertEqual(recovery.pending_results(root),(root,))
        self.assertEqual(recovery.consume_next_result(root),state)
        self.assertEqual(p.calls,2)
        self.assertIsNone(recovery.consume_next_result(root))


    def test_host_runtime_drains_complete_exchange_and_event_markers(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_exchange_host import ExchangeHostRuntime
        c,p,_=self.coordinator_fixture()
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        host=ExchangeHostRuntime(recovery)
        result=host.run(root)
        self.assertEqual((result.disposition,result.state.phase),("FINISHED","COMPLETE"))
        self.assertEqual(p.calls,3)
        self.assertEqual(recovery.pending_results(root),())
        self.assertEqual(host.run(root),result)
        self.assertEqual(p.calls,3)

    def test_host_runtime_wait_and_resume_on_committed_receipts(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_exchange_host import ExchangeHostRuntime
        c,p,_=self.coordinator_fixture(port_mode="async")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        host=ExchangeHostRuntime(recovery)
        for index,phase in enumerate(("WAIT_PLANNING","WAIT_EXECUTION","WAIT_RETURN"),1):
            result=host.run(root,wait_seconds=0.001)
            self.assertEqual((result.disposition,result.state.phase),("WAITING",phase))
            self.assertEqual(p.calls,index)
            p.complete()
        result=host.run(root)
        self.assertEqual((result.disposition,result.state.phase),("FINISHED","COMPLETE"))
        self.assertEqual(p.calls,3)
        self.assertEqual(recovery.pending_results(root),())

    def test_host_runtime_holds_unknown_and_rejects_invalid_wait(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        from ai_agent_engine.task_exchange_host import ExchangeHostRuntime
        from ai_agent_engine.task_capabilities import CapabilityDenied
        c,p,_=self.coordinator_fixture(port_mode="unknown")
        recovery=ExchangeRecovery(c.dispatcher,c.principals)
        root=c.authorization.planning_task_id
        recovery.admit(c.authorization)
        host=ExchangeHostRuntime(recovery)
        for bad in (-1,61,float("nan"),True):
            with self.assertRaisesRegex(CapabilityDenied,"INVALID_EXCHANGE_WAIT"):
                host.run(root,wait_seconds=bad)
        self.assertEqual(p.calls,0)
        result=host.run(root)
        self.assertEqual((result.disposition,result.state.reason),("HELD","UNKNOWN_SEND"))
        self.assertEqual(host.run(root),result)
        self.assertEqual(p.calls,1)


    def test_internal_service_reserves_on_receipt_but_never_dispatches(self):
        from ai_agent_engine.task_exchange_recovery import ExchangeRecovery
        c,p,_=self.coordinator_fixture(port_mode="async")
        internal=ExchangeRecovery(self.store,c.principals)
        root=c.authorization.planning_task_id
        internal.admit(c.authorization)
        self.assertEqual(internal.reconcile_internal()[root],"DISPATCH_PLANNING")
        self.assertEqual(p.calls,0)
        c.dispatcher.dispatch(DispatchApproval(root,"gpt1",1))
        p.complete()
        self.assertEqual(internal.reconcile_internal()[root],"DISPATCH_EXECUTION")
        state=internal.resume(root)
        self.assertEqual(p.calls,1)
        self.assertEqual(internal.reconcile_internal()[root],"DISPATCH_EXECUTION")
        self.assertEqual(internal.resume(root),state)
        c.dispatcher.dispatch(DispatchApproval(state.execution_task_id,"gpt2",1))
        p.complete()
        self.assertEqual(internal.reconcile_internal()[root],"DISPATCH_RETURN")
        state=internal.resume(root)
        self.assertEqual(p.calls,2)
        c.dispatcher.dispatch(DispatchApproval(state.return_task_id,"gpt1",1))
        p.complete()
        self.assertEqual(internal.reconcile_internal()[root],"COMPLETE")
        self.assertEqual(internal.pending_results(root),())
        self.assertEqual(p.calls,3)


    def test_dependent_chain_two_cycles_without_manual_reservation(self):
        from ai_agent_engine.task_chain import TaskChain
        reverse=MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        principals={"gpt1":self.sender,"gpt2":reverse}
        chain=TaskChain(self.store,principals)
        args=dict(request_id="chain-live-fixture",planner_id="gpt1",executor_id="gpt2",
                  objective="Calculate sum and then mean of 2 and 4.",max_cycles=2)
        current=chain.admit(**args)
        chain_id=current["chain_id"]
        class Port:
            def activate(port,request):
                body=json.loads(self.store.read_task(request.approval.task_id,request.grant.token)["body"])
                if body["type"]=="agent_task_planning":
                    answer={"type":"agent_task_proposal","recipient_id":"gpt2","task":"sum 2 and 4"}
                elif body["type"]=="approved_agent_task":
                    answer={"sum":6,"count":2} if body["task"]=="sum 2 and 4" else {"mean":3}
                else:
                    first=body["cycle"]==1
                    self.assertEqual(json.loads(body["result_body"]),
                                     {"sum":6,"count":2} if first else {"mean":3})
                    answer={"type":"chain_review","in_reply_to":body["in_reply_to"],
                            "decision":"continue" if first else "finish",
                            "review":"Verified correct", "next_task":"mean of confirmed sum 6 count 2" if first else ""}
                self.store.submit_result(request.approval.task_id,request.grant.token,
                                         kind="result",body=json.dumps(answer))
                return ActivationReceipt(request.attempt_id,SendStatus.SUBMITTED)
        dispatcher=CapabilityDispatcher(self.store,self.routes,Port())
        seen=set()
        for expected in ("DISPATCH_PLANNING","DISPATCH_EXECUTION","DISPATCH_REVIEW",
                         "DISPATCH_EXECUTION","DISPATCH_REVIEW"):
            self.assertEqual(current["phase"],expected)
            task=current["next_task_id"]
            self.assertNotIn(task,seen)
            seen.add(task)
            dispatcher.dispatch(DispatchApproval(task,current["recipient_id"],1))
            current=chain.reconcile_internal()[chain_id]
        self.assertEqual((current["phase"],current["completed_cycles"]),("COMPLETE",2))
        self.assertEqual(chain.admit(**args),current)
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            recovered=TaskChain(store,principals)
            self.assertEqual(recovered.reconcile_internal()[chain_id],current)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],6)

    def test_chain_admission_conflict_and_untracked_receipt(self):
        from ai_agent_engine.task_chain import TaskChain
        from ai_agent_engine.task_capabilities import CapabilityDenied
        principals={"gpt1":self.sender,"gpt2":MessagePrincipal(
            "owner","project","gpt2",frozenset({"gpt1"}))}
        chain=TaskChain(self.store,principals)
        args=dict(request_id="chain-fixture-conflict",planner_id="gpt1",executor_id="gpt2",
                  objective="Test",max_cycles=2)
        current=chain.admit(**args)
        with self.assertRaisesRegex(CapabilityDenied,"CHAIN_ADMISSION_CONFLICT"):
            chain.admit(**dict(args,objective="Different"))
        grant=self.store.issue(current["next_task_id"],agent_id="gpt1",expected_generation=0)
        self.store.submit_result(grant.task_id,grant.token,kind="result",body="untracked")
        held=chain.reconcile_internal()[current["chain_id"]]
        self.assertEqual((held["phase"],held["reason"]),("HOLD","UNTRACKED_RECEIPT"))


    def test_chain_rework_and_wrong_correlation_do_not_create_unrelated_task(self):
        from ai_agent_engine.task_chain import TaskChain
        from ai_agent_engine.task_capabilities import CapabilityDenied
        principals={"gpt1":self.sender,"gpt2":MessagePrincipal(
            "owner","project","gpt2",frozenset({"gpt1"}))}
        chain=TaskChain(self.store,principals)
        current=chain.admit(request_id="chain-rework",planner_id="gpt1",executor_id="gpt2",
                            objective="Compute and check 2+4.",max_cycles=3)
        chain_id=current["chain_id"]
        class Port:
            def activate(port,request):
                data=json.loads(self.store.read_task(request.approval.task_id,request.grant.token)["body"])
                if data["type"]=="agent_task_planning":
                    answer={"type":"agent_task_proposal","recipient_id":"gpt2","task":"2+4"}
                elif data["type"]=="approved_agent_task":
                    answer={"sum":5 if data["task"]=="2+4" else 6}
                else:
                    first=data["cycle"]==1
                    answer={"type":"chain_review","in_reply_to":data["in_reply_to"] if first else self.task,
                            "decision":"continue" if first else "finish",
                            "review":"Wrong sum, correct it" if first else "Verified",
                            "next_task":"Correct 2+4 using actual arithmetic" if first else ""}
                self.store.submit_result(request.approval.task_id,request.grant.token,
                                         kind="result",body=json.dumps(answer))
                return ActivationReceipt(request.attempt_id,SendStatus.SUBMITTED)
        dispatcher=CapabilityDispatcher(self.store,self.routes,Port())
        for expected in ("DISPATCH_PLANNING","DISPATCH_EXECUTION","DISPATCH_REVIEW",
                         "DISPATCH_EXECUTION","DISPATCH_REVIEW"):
            self.assertEqual(current["phase"],expected)
            dispatcher.dispatch(DispatchApproval(current["next_task_id"],current["recipient_id"],1))
            current=chain.reconcile_internal()[chain_id]
        self.assertEqual((current["phase"],current["reason"]),("HOLD","CHAIN_REVIEW_INVALID"))
        with self.assertRaisesRegex(CapabilityDenied,"CHAIN_REVIEW_INVALID"):
            chain.status(chain_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],6)

    def test_chain_recovery_between_cycles_uses_existing_review_receipt(self):
        from ai_agent_engine.task_chain import TaskChain
        principals={"gpt1":self.sender,"gpt2":MessagePrincipal(
            "owner","project","gpt2",frozenset({"gpt1"}))}
        chain=TaskChain(self.store,principals)
        current=chain.admit(request_id="chain-reopen",planner_id="gpt1",executor_id="gpt2",
                            objective="Two calculations",max_cycles=2)
        chain_id=current["chain_id"]
        class Port:
            def activate(port,request):
                data=json.loads(self.store.read_task(request.approval.task_id,request.grant.token)["body"])
                if data["type"]=="agent_task_planning":
                    answer={"type":"agent_task_proposal","recipient_id":"gpt2","task":"First calculation"}
                elif data["type"]=="approved_agent_task":
                    answer={"value":10}
                else:
                    answer={"type":"chain_review","in_reply_to":data["in_reply_to"],
                            "decision":"continue","review":"First correct","next_task":"Use value 10"}
                self.store.submit_result(request.approval.task_id,request.grant.token,
                                         kind="result",body=json.dumps(answer))
                return ActivationReceipt(request.attempt_id,SendStatus.SUBMITTED)
        dispatcher=CapabilityDispatcher(self.store,self.routes,Port())
        for expected in ("DISPATCH_PLANNING","DISPATCH_EXECUTION","DISPATCH_REVIEW"):
            self.assertEqual(current["phase"],expected)
            dispatcher.dispatch(DispatchApproval(current["next_task_id"],current["recipient_id"],1))
            if expected!="DISPATCH_REVIEW":
                current=chain.reconcile_internal()[chain_id]
        self.assertEqual(chain.status(chain_id)["phase"],"READY_EXECUTION")
        with closing(sqlite3.connect(self.path)) as db:
            store,routes=self.fixture(db,RLock())
            recovered=TaskChain(store,principals)
            after=recovered.reconcile_internal()[chain_id]
            self.assertEqual((after["phase"],after["cycle"]),("DISPATCH_EXECUTION",2))
            self.assertEqual(recovered.reconcile_internal()[chain_id],after)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0],5)
