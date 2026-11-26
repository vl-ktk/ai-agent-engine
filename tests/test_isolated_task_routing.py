"""Offline routing of isolated assignments, no browser, grants sent or network."""
from pathlib import Path
import sqlite3
import tempfile
from threading import RLock
import unittest
from uuid import UUID

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.chatgpt_web_routes import BrowserChatObservation, ChatGPTProjectRouteRegistry
from ai_agent_engine.chatgpt_web_send_routing import TaskRouteResolver, SendRoutingHold
from ai_agent_engine.task_capabilities import TaskCapabilityStore


class TaskRouteTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=sqlite3.connect(Path(tmp.name)/"tasks.sqlite")
        self.addCleanup(self.db.close)
        self.lock=RLock()
        self.now=1000.0
        self.bus=AgentMessageBus(self.db,self.lock,owner_id="owner",project_id="project",clock=lambda:self.now)
        self.store=TaskCapabilityStore(self.bus,clock=lambda:self.now)
        self.routes=ChatGPTProjectRouteRegistry(self.db,self.lock,owner_id="owner",project_id="project",
            chatgpt_project_id="g-p-fixture",allowed_agents=frozenset({"gpt1","gpt2","unbound"}),
            clock=lambda:self.now)
        for i,agent in enumerate(("gpt1","gpt2"),1):
            self.routes.bind_initial(agent_id=agent,observation=self.observation(agent,i))
        self.principal=MessagePrincipal("owner","project","kernel",frozenset({"gpt1","gpt2","unbound"}))
        self.resolver=TaskRouteResolver(self.bus,self.store,self.routes)

    def observation(self, agent, i):
        cid=str(UUID(int=i))
        return BrowserChatObservation("owner","project",agent,"g-p-fixture",cid,
                                      "https://chatgpt.com/c/"+cid,True)

    def assign(self, agent="gpt1", key="request-001"):
        return self.store.assign(self.principal,recipient_id=agent,body="synthetic private task",
                                 request_id=key,ttl_seconds=120)["task_id"]

    def test_kernel_assigns_to_distinct_registered_routes(self):
        a=self.assign()
        b=self.assign("gpt2","request-002")
        before=self.db.total_changes
        x,y=map(self.resolver.resolve,(a,b))
        self.assertEqual((x.sender_id,x.recipient_id,y.recipient_id),("kernel","gpt1","gpt2"))
        self.assertNotEqual(x.conversation_id,y.conversation_id)
        self.assertEqual(x.grant_generation,0)
        self.assertNotIn(x.direct_url,repr(x))
        self.assertNotIn("synthetic private task",repr(x))
        self.assertEqual(self.resolver.revalidate(x),x)
        self.assertEqual(before,self.db.total_changes)

    def test_legacy_message_not_deliverable(self):
        a=self.bus.post(self.principal,recipient_id="gpt1",kind="task",body="legacy",
                        request_id="legacy-request")["message_id"]
        with self.assertRaisesRegex(SendRoutingHold,"TASK_NOT_DELIVERABLE"):
            self.resolver.resolve(a)

    def test_unbound_destination_refused(self):
        with self.assertRaisesRegex(SendRoutingHold,"AGENT_ROUTE_UNAVAILABLE"):
            self.resolver.resolve(self.assign("unbound"))

    def test_expired_assignment_refused(self):
        a=self.assign()
        self.now+=120
        with self.assertRaisesRegex(SendRoutingHold,"TASK_NOT_DELIVERABLE"):
            self.resolver.resolve(a)

    def test_route_rotation_invalidates_snapshot(self):
        a=self.resolver.resolve(self.assign())
        self.routes.rotate(agent_id="gpt1",observation=self.observation("gpt1",3),
            expected_conversation_id=a.conversation_id,expected_revision=a.route_revision,
            rotation_key="rotate-task-1")
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            self.resolver.revalidate(a)

    def test_grant_changes_and_completion_invalidate_snapshot(self):
        a=self.assign()
        initial=self.resolver.resolve(a)
        g=self.store.issue(a,agent_id="gpt1",expected_generation=0,ttl_seconds=30)
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            self.resolver.revalidate(initial)
        issued=self.resolver.resolve(a)
        self.assertEqual(issued.grant_generation,1)
        self.assertNotIn(g.token,repr(issued))
        self.store.revoke(a,expected_generation=1)
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            self.resolver.revalidate(issued)
        g=self.store.issue(a,agent_id="gpt1",expected_generation=1,ttl_seconds=30)
        self.store.submit_result(a,g.token,kind="result",body="done")
        with self.assertRaisesRegex(SendRoutingHold,"TASK_NOT_DELIVERABLE"):
            self.resolver.resolve(a)

    def test_foreign_store_not_accepted(self):
        foreign=AgentMessageBus(self.db,self.lock,owner_id="owner",project_id="foreign")
        store=TaskCapabilityStore(foreign)
        with self.assertRaisesRegex(SendRoutingHold,"TRUSTED_SINGLE_WRITER_REQUIRED"):
            TaskRouteResolver(self.bus,store,self.routes)


    def test_body_change_invalidates_snapshot_even_if_stored_digest_unchanged(self):
        task=self.assign()
        before=self.resolver.resolve(task)
        with self.db:
            self.db.execute("UPDATE ae_task_assignments SET body=? WHERE task_id=?",
                            ("different synthetic body",task))
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            self.resolver.revalidate(before)

    def test_live_grant_preflight_requires_current_unexpired_grant(self):
        task=self.assign()
        initial=self.resolver.resolve(task)
        with self.assertRaisesRegex(SendRoutingHold,"LIVE_GRANT_REQUIRED"):
            self.resolver.revalidate_live_grant(initial)
        self.store.issue(task,agent_id="gpt1",expected_generation=0,ttl_seconds=30)
        issued=self.resolver.resolve(task)
        self.assertTrue(issued.grant_active)
        self.assertEqual(self.resolver.revalidate_live_grant(issued),issued)
        self.now+=30
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            self.resolver.revalidate_live_grant(issued)
        with self.assertRaisesRegex(SendRoutingHold,"LIVE_GRANT_REQUIRED"):
            self.resolver.revalidate_live_grant(self.resolver.resolve(task))

    def test_revoked_grant_refused_by_preflight(self):
        task=self.assign()
        self.store.issue(task,agent_id="gpt1",expected_generation=0)
        self.store.revoke(task,expected_generation=1)
        with self.assertRaisesRegex(SendRoutingHold,"LIVE_GRANT_REQUIRED"):
            self.resolver.revalidate_live_grant(self.resolver.resolve(task))


    def handoff_fixture(self):
        from ai_agent_engine.chatgpt_web_task_handoff import TaskHandoffHost
        task=self.assign()
        grant=self.store.issue(task,agent_id="gpt1",expected_generation=0,ttl_seconds=60)
        return TaskHandoffHost(self.resolver), self.resolver.resolve(task), grant

    def test_private_handoff_returns_only_technical_receipt(self):
        from ai_agent_engine.chatgpt_web_send_only import SendReceipt, SendStatus
        host,route,grant=self.handoff_fixture()
        def fixture(request):
            self.assertEqual(host.entry(route.task_id).status,"UNKNOWN_SEND")
            self.assertEqual(request.grant,grant)
            self.assertNotIn(grant.token,repr(request))
            self.assertNotIn(route.direct_url,repr(request))
            self.assertFalse(hasattr(request,"body"))
            self.assertEqual(self.store.read_task(route.task_id,grant.token)["body"],
                             "synthetic private task")
            return SendReceipt(request.pin,SendStatus.SUBMITTED)
        receipt=host.handoff_once(route,grant,attempt_sha256="a"*64,port=fixture)
        self.assertEqual(receipt.status,"SUBMITTED")
        self.assertIsNone(self.store.collect_result(route.task_id))
        self.assertNotIn(grant.token,str(self.db.execute("SELECT * FROM ae_task_handoffs").fetchall()))
        self.store.submit_result(route.task_id,grant.token,kind="result",body="done")
        self.assertEqual(self.store.collect_result(route.task_id)["body"],"done")

    def test_uncertain_handoff_is_not_retried(self):
        from ai_agent_engine.chatgpt_web_task_handoff import TaskHandoffHold, TaskHandoffHost
        host,route,grant=self.handoff_fixture()
        calls=[]
        def fixture(request):
            calls.append(1)
            raise RuntimeError("private synthetic failure")
        self.assertEqual(host.handoff_once(route,grant,attempt_sha256="a"*64,
                                           port=fixture).status,"UNKNOWN_SEND")
        reopened=TaskHandoffHost(self.resolver)
        with self.assertRaisesRegex(TaskHandoffHold,"ATTEMPT_ALREADY_FENCED"):
            reopened.handoff_once(route,grant,attempt_sha256="b"*64,port=fixture)
        self.assertEqual(calls,[1])

    def test_unverified_handoff_receipt_is_uncertain(self):
        host,route,grant=self.handoff_fixture()
        self.assertEqual(host.handoff_once(route,grant,attempt_sha256="a"*64,
                                           port=lambda request: "not a receipt").status,"UNKNOWN_SEND")

    def test_wrong_grant_never_reaches_port(self):
        from dataclasses import replace
        from ai_agent_engine.task_capabilities import CapabilityDenied
        host,route,grant=self.handoff_fixture()
        calls=[]
        with self.assertRaisesRegex(CapabilityDenied,"CAPABILITY_DENIED"):
            host.handoff_once(route,replace(grant,token="z"*43),attempt_sha256="a"*64,
                              port=lambda request: calls.append(1))
        self.assertEqual(calls,[])
        self.assertIsNone(host.entry(route.task_id))

    def test_revoked_grant_never_reaches_port(self):
        host,route,grant=self.handoff_fixture()
        self.store.revoke(route.task_id,expected_generation=1)
        calls=[]
        with self.assertRaisesRegex(SendRoutingHold,"ROUTE_OR_TASK_CHANGED"):
            host.handoff_once(route,grant,attempt_sha256="a"*64,
                              port=lambda request: calls.append(1))
        self.assertEqual(calls,[])
        self.assertIsNone(host.entry(route.task_id))
