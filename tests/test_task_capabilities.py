"""Offline durable task delegation; no ChatGPT account or network."""
import sqlite3
import json
from contextlib import closing
import tempfile
from pathlib import Path
from threading import RLock
from concurrent.futures import ThreadPoolExecutor
import unittest

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal, MailboxError
from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
from ai_agent_engine.task_correlated_return import reserve_correlated_return, result_digest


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
        if kind!="task":
            return self.bus.post(self.sender,recipient_id=agent,kind=kind,
                body="synthetic task "+str(index),request_id="request-"+str(index),ttl_seconds=120)["message_id"]
        return self.store.assign(self.sender,recipient_id=agent,
            body="synthetic task "+str(index),request_id="request-"+str(index),ttl_seconds=120)["task_id"]

    def issue(self, task=None, agent="agent-0", gen=0, ttl=60):
        return self.store.issue(task or self.a,agent_id=agent,expected_generation=gen,ttl_seconds=ttl)

    def test_reserved_task_never_enters_legacy_queue(self):
        recipient=MessagePrincipal("owner","project","agent-0",frozenset({"lead"}))
        cap=self.issue()
        self.assertEqual(self.bus.inbox(recipient),[])
        self.assertIsNone(self.db.execute("SELECT message_id FROM ae_agent_messages WHERE message_id=?",(self.a,)).fetchone())
        with self.assertRaises(MailboxError):
            self.bus.ack(recipient,message_id=self.a)
        with self.assertRaises(MailboxError):
            self.bus.post(recipient,recipient_id="lead",kind="result",body="legacy",
                          request_id="legacy-reply",in_reply_to=self.a)
        self.store.submit_result(self.a,cap.token,kind="result",body="done")
        self.assertEqual(self.bus.inbox(recipient),[])
        legacy=self.bus.post(self.sender,recipient_id="agent-0",kind="task",body="legacy",
                             request_id="legacy-task")["message_id"]
        with self.assertRaisesRegex(CapabilityDenied,"ASSIGNMENT_DENIED"):
            self.issue(legacy)
        self.assertEqual(self.bus.inbox(recipient)[0]["message_id"],legacy)

    def test_historical_legacy_result_preserved(self):
        # Fixture of a result written by the previously deployed store.
        legacy=self.bus.post(self.sender,recipient_id="agent-0",kind="task",body="legacy",
                             request_id="old-legacy-task")["message_id"]
        from hashlib import sha256
        token="x"*43
        with self.db:
            self.db.execute("""INSERT INTO ae_task_capabilities
                (owner_id,project_id,task_id,agent_id,correlation_id,generation,token_hash,
                 expires_at,result_kind,result_body,completed_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                ("owner","project",legacy,"agent-0",legacy,1,sha256(token.encode()).digest(),
                 1060,"result","42",1000))
        with closing(sqlite3.connect(self.path)) as other:
            store=TaskCapabilityStore(AgentMessageBus(other,RLock(),owner_id="owner",
                project_id="project"),clock=lambda:self.now)
            self.assertEqual(store.collect_result(legacy)["body"],"42")
            with self.assertRaisesRegex(CapabilityDenied,"CAPABILITY_DENIED"):
                store.read_task(legacy,token)
            with self.assertRaisesRegex(CapabilityDenied,"ASSIGNMENT_DENIED"):
                store.issue(legacy,agent_id="agent-0",expected_generation=1)

    def test_upgrade_refuses_active_legacy_grant_until_expiry(self):
        from hashlib import sha256
        legacy=self.bus.post(self.sender,recipient_id="agent-0",kind="task",
            body="unfinished",request_id="active-legacy-task",ttl_seconds=120)["message_id"]
        with self.db:
            self.db.execute("""INSERT INTO ae_task_capabilities
                (owner_id,project_id,task_id,agent_id,correlation_id,generation,token_hash,expires_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                ("owner","project",legacy,"agent-0",legacy,1,sha256(b"x"*43).digest(),1060))
        before=self.db.execute("SELECT * FROM ae_task_capabilities").fetchall()
        with self.assertRaisesRegex(CapabilityDenied,"LEGACY_GRANTS_ACTIVE"):
            TaskCapabilityStore(self.bus,clock=lambda:self.now)
        self.assertEqual(self.db.execute("SELECT * FROM ae_task_capabilities").fetchall(),before)
        self.assertFalse(self.db.in_transaction)
        self.now=1060
        store=TaskCapabilityStore(self.bus,clock=lambda:self.now)
        self.assertIsNone(store.collect_result(legacy))
        self.assertEqual(self.db.execute("SELECT * FROM ae_task_capabilities").fetchall(),before)
        new=store.issue(self.a,agent_id="agent-0",expected_generation=0,ttl_seconds=30)
        self.assertEqual(store.read_task(self.a,new.token)["agent_id"],"agent-0")

    def test_assignment_idempotency(self):
        again=self.store.assign(self.sender,recipient_id="agent-0",body="synthetic task 0",
                                request_id="request-0",ttl_seconds=120)
        self.assertEqual(again,{"task_id":self.a,"status":"ALREADY_RECORDED"})
        with self.assertRaisesRegex(CapabilityDenied,"IDEMPOTENCY_CONFLICT"):
            self.store.assign(self.sender,recipient_id="agent-0",body="changed",
                              request_id="request-0",ttl_seconds=120)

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

    def test_correlated_return_uses_durable_result_and_replays_same_child(self):
        cap=self.issue()
        self.store.submit_result(self.a,cap.token,kind="result",body="42")
        principal=MessagePrincipal("owner","project","agent-0",frozenset({"lead"}))
        approval=result_digest(self.store.collect_result(self.a))
        args=dict(parent_task_id=self.a,expected_recipient_id="lead",
                  approved_result_digest=approval,ttl_seconds=120)
        child=reserve_correlated_return(self.store,principal,**args)
        self.assertEqual(child["in_reply_to"],self.a)
        self.assertEqual(child["status"],"ASSIGNED")
        self.assertNotEqual(child["task_id"],self.a)
        grant=self.store.issue(child["task_id"],agent_id="lead",expected_generation=0)
        body=json.loads(self.store.read_task(child["task_id"],grant.token)["body"])
        self.assertEqual((body["in_reply_to"],body["from_agent"],body["result_body"]),
                         (self.a,"agent-0","42"))
        self.assertNotIn(cap.token,json.dumps(body))
        self.store.submit_result(child["task_id"],grant.token,kind="result",body="received "+self.a)
        with closing(sqlite3.connect(self.path)) as db:
            store=TaskCapabilityStore(AgentMessageBus(db,RLock(),owner_id="owner",project_id="project"),
                                      clock=lambda:self.now)
            replay=reserve_correlated_return(store,principal,**args)
            self.assertEqual(replay["task_id"],child["task_id"])
            self.assertEqual(replay["status"],"ALREADY_RECORDED")
            self.assertEqual(store.collect_result(child["task_id"])["body"],"received "+self.a)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ae_task_assignments").fetchone()[0],3)
        self.assertEqual(self.bus.inbox(self.sender),[])

    def test_correlated_return_rejects_pending_wrong_scope_peer_and_digest(self):
        principal=MessagePrincipal("owner","project","agent-0",frozenset({"lead"}))
        args=dict(parent_task_id=self.a,expected_recipient_id="lead",
                  approved_result_digest="0"*64)
        with self.assertRaisesRegex(CapabilityDenied,"RETURN_RESULT_PENDING"):
            reserve_correlated_return(self.store,principal,**args)
        cap=self.issue()
        self.store.submit_result(self.a,cap.token,kind="result",body="42")
        with self.assertRaisesRegex(CapabilityDenied,"RETURN_APPROVAL_CHANGED"):
            reserve_correlated_return(self.store,principal,**args)
        args["approved_result_digest"]=result_digest(self.store.collect_result(self.a))
        for wrong,code in (
            (MessagePrincipal("owner","other","agent-0",frozenset({"lead"})),"RETURN_APPROVAL_DENIED"),
            (MessagePrincipal("owner","project","agent-0",frozenset({"other"})),"RETURN_APPROVAL_DENIED"),
            (MessagePrincipal("owner","project","agent-1",frozenset({"lead"})),"RETURN_ROUTE_DENIED")):
            with self.assertRaisesRegex(CapabilityDenied,code):
                reserve_correlated_return(self.store,wrong,**args)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ae_task_assignments").fetchone()[0],2)

    def test_correlated_return_refuses_oversized_payload_without_truncating(self):
        cap=self.issue()
        self.store.submit_result(self.a,cap.token,kind="result",body="x"*8192)
        principal=MessagePrincipal("owner","project","agent-0",frozenset({"lead"}))
        with self.assertRaisesRegex(CapabilityDenied,"RETURN_BODY_TOO_LARGE"):
            reserve_correlated_return(self.store,principal,parent_task_id=self.a,
                expected_recipient_id="lead",
                approved_result_digest=result_digest(self.store.collect_result(self.a)))
        self.assertEqual(self.db.execute("SELECT count(*) FROM ae_task_assignments").fetchone()[0],2)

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
