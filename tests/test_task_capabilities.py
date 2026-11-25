"""Offline durable task delegation; no ChatGPT account or network."""
import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path
from threading import RLock
from concurrent.futures import ThreadPoolExecutor
import unittest

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "tasks.db"
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.addCleanup(self.db.close)
        self.lock = RLock()
        self.now = 1000.0
        self.bus = AgentMessageBus(self.db,self.lock,owner_id="owner",project_id="project",clock=lambda:self.now)
        self.store = TaskCapabilityStore(self.bus,clock=lambda:self.now)
        self.agents = frozenset("agent-"+str(i) for i in range(128))
        self.sender = MessagePrincipal("owner","project","lead",self.agents)
        self.a = self.task("agent-0",0)
        self.b = self.task("agent-1",1)

    def task(self, agent, index, kind="task"):
        return self.bus.post(self.sender,recipient_id=agent,kind=kind,
            body="synthetic task "+str(index),request_id="request-"+str(index),ttl_seconds=120)["message_id"]

    def issue(self, task=None, agent="agent-0", gen=0, ttl=60):
        return self.store.issue(task or self.a,agent_id=agent,expected_generation=gen,ttl_seconds=ttl)

    def test_two_tasks_isolated(self):
        a,b=self.issue(),self.issue(self.b,"agent-1")
        self.assertEqual(self.store.read_task(self.a,a.token)["agent_id"],"agent-0")
        self.assertEqual(self.store.read_task(self.b,b.token)["body"],"synthetic task 1")
        for task,token in ((self.a,b.token),(self.b,a.token)):
            with self.assertRaisesRegex(CapabilityDenied,"CAPABILITY_DENIED"):
                self.store.read_task(task,token)
            with self.assertRaises(CapabilityDenied):
                self.store.submit_result(task,token,kind="result",body="wrong")

    def test_wrong_agent_and_non_task_denied(self):
        with self.assertRaisesRegex(CapabilityDenied,"ASSIGNMENT_DENIED"):
            self.issue(agent="agent-1")
        notice=self.task("agent-0",5,"notice")
        with self.assertRaises(CapabilityDenied):
            self.issue(notice)

    def test_token_not_persisted(self):
        cap=self.issue()
        self.assertNotIn(cap.token,repr(cap))
        self.assertNotIn(cap.token,repr(self.db.execute("SELECT * FROM ae_task_capabilities").fetchall()))
        self.assertNotIn(cap.token.encode(),self.path.read_bytes())

    def test_expiry_and_parent_bound(self):
        cap=self.issue(ttl=300)
        self.assertEqual(cap.expires_at,1120)
        self.now=1120
        with self.assertRaises(CapabilityDenied):
            self.store.read_task(self.a,cap.token)
        with self.assertRaises(CapabilityDenied):
            self.issue(gen=1)

    def test_renewal_and_cas(self):
        a=self.issue()
        b=self.issue(gen=1)
        with self.assertRaises(CapabilityDenied):
            self.store.read_task(self.a,a.token)
        self.assertEqual(self.store.read_task(self.a,b.token)["task_id"],self.a)
        with self.assertRaisesRegex(CapabilityDenied,"GENERATION_CONFLICT"):
            self.store.revoke(self.a,expected_generation=1)
        with self.assertRaises(CapabilityDenied):
            self.issue(gen=1)

    def test_revocation(self):
        a=self.issue()
        self.store.revoke(self.a,expected_generation=1)
        with self.assertRaises(CapabilityDenied):
            self.store.read_task(self.a,a.token)
        with self.assertRaises(CapabilityDenied):
            self.store.submit_result(self.a,a.token,kind="result",body="no")

    def test_terminal_result_and_replay(self):
        a=self.issue()
        self.assertEqual(self.store.submit_result(self.a,a.token,kind="result",body="done")["status"],"RECORDED")
        self.assertEqual(self.store.submit_result(self.a,a.token,kind="result",body="done")["status"],"ALREADY_RECORDED")
        self.assertEqual(self.store.collect_result(self.a)["body"],"done")
        self.assertIsNone(self.store.collect_result(self.b))
        with self.assertRaisesRegex(CapabilityDenied,"RESULT_CONFLICT"):
            self.store.submit_result(self.a,a.token,kind="error",body="changed")
        with self.assertRaises(CapabilityDenied):
            self.issue(gen=1)

    def test_project_and_owner_denied(self):
        a=self.issue()
        for owner,project in (("owner","other"),("other","project")):
            bus=AgentMessageBus(self.db,self.lock,owner_id=owner,project_id=project)
            store=TaskCapabilityStore(bus,clock=lambda:self.now)
            with self.assertRaises(CapabilityDenied):
                store.read_task(self.a,a.token)
            self.assertIsNone(store.collect_result(self.a))

    def test_reopen_persists(self):
        cap=self.issue()
        self.store.submit_result(self.a,cap.token,kind="result",body="persisted")
        with closing(sqlite3.connect(self.path)) as other:
            store=TaskCapabilityStore(AgentMessageBus(other,RLock(),owner_id="owner",project_id="project"),
                                      clock=lambda:self.now)
            self.assertEqual(store.collect_result(self.a)["body"],"persisted")
            self.assertEqual(store.submit_result(self.a,cap.token,kind="result",body="persisted")["status"],"ALREADY_RECORDED")

    def test_concurrent_result_single_winner(self):
        cap=self.issue()
        def run(body):
            try:
                return self.store.submit_result(self.a,cap.token,kind="result",body=body)["status"]
            except CapabilityDenied as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(run,["one","two"])),["RECORDED","RESULT_CONFLICT"])

    def test_128_independent_assignments(self):
        caps=[]
        for i in range(128):
            agent="agent-"+str(i)
            task=self.task(agent,100+i)
            caps.append(self.issue(task,agent))
        self.assertEqual(len({c.token for c in caps}),128)
        for i,c in enumerate(caps):
            self.assertEqual(self.store.read_task(c.task_id,c.token)["agent_id"],c.agent_id)
            with self.assertRaises(CapabilityDenied):
                self.store.read_task(c.task_id,caps[(i+1)%128].token)

    def test_memory_db_refused(self):
        with sqlite3.connect(":memory:") as db:
            with self.assertRaisesRegex(CapabilityDenied,"DURABLE_WRITER_REQUIRED"):
                TaskCapabilityStore(AgentMessageBus(db,RLock(),owner_id="owner",project_id="project"))

    def test_invalid_grants_and_results(self):
        for ttl in (0,3601,True):
            with self.assertRaises(CapabilityDenied):
                self.issue(ttl=ttl)
        a=self.issue()
        for token in ("",None,"x"*43):
            with self.assertRaises(CapabilityDenied):
                self.store.read_task(self.a,token)
        for kind,body in (("notice","bad"),("result",""),("result","x"*8193)):
            with self.assertRaises(CapabilityDenied):
                self.store.submit_result(self.a,a.token,kind=kind,body=body)
