"""Offline 8.x mailbox relay: scope, dedupe, crash recovery, no model side effects."""
import concurrent.futures
from pathlib import Path
import sys
import tempfile
import threading
import unittest

LINUX = sys.platform.startswith("linux")
if LINUX:
    from ai_agent_engine.agent_message_bus import (
        AgentMessageBus, MailboxError, MessagePrincipal)
    from ai_agent_engine.task_api import TaskInbox
    from ai_agent_engine.task_assignment import WorkspaceRoot
    from ai_agent_engine.task_storage import SQLiteTaskStore, StorageUnavailable


@unittest.skipUnless(LINUX, "Linux single-writer task store uses POSIX flock")
class MessageBusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ae-agent-mail-")
        self.root = Path(self.tmp.name)
        (self.root / "db").mkdir(mode=0o700)
        (self.root / "workspace").mkdir(mode=0o700)
        self.dbpath = self.root / "db" / "tasks.sqlite"
        self.clock = [1000.]
        self.open_bus()
        self.gpt1 = MessagePrincipal("owner", "project", "gpt1",
                                     frozenset({"gpt2"}))
        self.gpt2 = MessagePrincipal("owner", "project", "gpt2",
                                     frozenset({"gpt1"}))

    def open_bus(self):
        self.task_inbox = TaskInbox(
            store=SQLiteTaskStore(self.dbpath),
            workspace_root=WorkspaceRoot(self.root / "workspace"))
        self.bus = AgentMessageBus(
            self.task_inbox._store._db(), self.task_inbox._lock,
            owner_id="owner", project_id="project",
            clock=lambda: self.clock[0])

    def tearDown(self):
        self.task_inbox.close()
        self.tmp.cleanup()

    def restart(self):
        self.task_inbox.close()
        self.open_bus()

    def send(self, body="Hello GPT2", request_id="request_000001"):
        return self.bus.post(
            self.gpt1, recipient_id="gpt2", kind="question",
            body=body, request_id=request_id)

    def test_two_chat_round_trip_and_explicit_ack(self):
        first=self.send()
        self.assertEqual(first["status"],"QUEUED")
        self.assertEqual(self.bus.inbox(self.gpt1),[])
        incoming=self.bus.inbox(self.gpt2)
        self.assertEqual(len(incoming),1)
        self.assertEqual(incoming[0]["body"],"Hello GPT2")
        self.assertEqual(incoming[0]["delivery"],"AT_LEAST_ONCE_UNACKED")
        self.assertEqual(len(self.bus.inbox(self.gpt2)),1)
        reply=self.bus.post(
            self.gpt2, recipient_id="gpt1", kind="result",
            body="Hello GPT1, received", request_id="request_000002",
            in_reply_to=first["message_id"])
        returned=self.bus.inbox(self.gpt1)
        self.assertEqual(returned[0]["message_id"],reply["message_id"])
        self.assertEqual(returned[0]["correlation_id"],first["message_id"])
        self.assertEqual(returned[0]["in_reply_to"],first["message_id"])
        self.assertEqual(self.bus.ack(self.gpt2,message_id=first["message_id"])["status"],"ACKED")
        self.assertEqual(self.bus.ack(self.gpt2,message_id=first["message_id"])["status"],"ALREADY_ACKED")
        self.assertEqual(self.bus.receipt(self.gpt1,message_id=first["message_id"])["status"],"ACKED")
        self.assertEqual(self.bus.inbox(self.gpt2),[])
        self.assertEqual(self.bus.ack(self.gpt1,message_id=reply["message_id"])["status"],"ACKED")
        self.assertEqual(self.bus.inbox(self.gpt1),[])

    def test_crash_restart_persists_unacked_and_dedupe(self):
        first=self.send()
        self.restart()
        self.assertEqual(self.bus.inbox(self.gpt2)[0]["message_id"],first["message_id"])
        replay=self.send()
        self.assertEqual(replay["status"],"ALREADY_RECORDED")
        self.assertEqual(replay["message_id"],first["message_id"])
        self.assertEqual(len(self.bus.inbox(self.gpt2)),1)
        self.bus.ack(self.gpt2,message_id=first["message_id"])
        self.restart()
        self.assertEqual(self.bus.inbox(self.gpt2),[])
        self.assertEqual(self.bus.receipt(self.gpt1,message_id=first["message_id"])["status"],"ACKED")

    def test_reuse_id_different_payload_denied(self):
        self.send()
        with self.assertRaisesRegex(MailboxError,"IDEMPOTENCY_CONFLICT"):
            self.send(body="other")
        self.assertEqual(len(self.bus.inbox(self.gpt2)),1)

    def test_scope_and_recipient_restrictions(self):
        foreign=MessagePrincipal("foreign", "project", "gpt1",
                                 frozenset({"gpt2"}))
        other_project=MessagePrincipal("owner", "other", "gpt1",
                                       frozenset({"gpt2"}))
        for principal in (foreign,other_project):
            with self.assertRaisesRegex(MailboxError,"SCOPE_DENIED"):
                self.bus.inbox(principal)
            with self.assertRaisesRegex(MailboxError,"SCOPE_DENIED"):
                self.bus.post(principal,recipient_id="gpt2",
                              kind="question",body="Hi",request_id="request_0022")
        with self.assertRaisesRegex(MailboxError,"RECIPIENT_DENIED"):
            self.bus.post(self.gpt1,recipient_id="other",
                          kind="question",body="Hi",request_id="request_0033")
        first=self.send()
        with self.assertRaisesRegex(MailboxError,"MESSAGE_NOT_FOUND"):
            self.bus.ack(self.gpt1,message_id=first["message_id"])
        with self.assertRaisesRegex(MailboxError,"MESSAGE_NOT_FOUND"):
            self.bus.receipt(self.gpt2,message_id=first["message_id"])
        with self.assertRaisesRegex(MailboxError,"REPLY_SCOPE_DENIED"):
            self.bus.post(self.gpt1,recipient_id="gpt2",kind="notice",
                          body="fake reply",request_id="request_0044",
                          in_reply_to=first["message_id"])

    def test_identity_cannot_be_confused_with_chat_rotation(self):
        first=self.send()
        # Agent identity is stable and deliberately has no conversation_id field.
        self.assertEqual(self.bus.inbox(self.gpt2)[0]["message_id"],first["message_id"])
        self.restart()
        second=MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        self.assertEqual(self.bus.inbox(second)[0]["message_id"],first["message_id"])

    def test_expired_unacked_never_reexecuted(self):
        first=self.send()
        self.clock[0] += 3600
        self.assertEqual(self.bus.inbox(self.gpt2),[])
        with self.assertRaisesRegex(MailboxError,"MESSAGE_EXPIRED"):
            self.bus.ack(self.gpt2,message_id=first["message_id"])
        self.assertEqual(self.bus.receipt(self.gpt1,message_id=first["message_id"])["status"],"EXPIRED")
        self.assertEqual(self.send()["status"],"ALREADY_RECORDED")

    def test_exact_types_control_chars_limits(self):
        for bad in ("", " ", "\u0000", "x"*8193):
            with self.assertRaisesRegex(MailboxError,"INVALID_MESSAGE_BODY"):
                self.send(body=bad)
        for bad_ttl in (True, 0, 59, 86401):
            with self.assertRaisesRegex(MailboxError,"INVALID_TTL"):
                self.bus.post(self.gpt1,recipient_id="gpt2",kind="notice",
                              body="test",request_id="req_000111",
                              ttl_seconds=bad_ttl)
        with self.assertRaisesRegex(MailboxError,"INVALID_MESSAGE_KIND"):
            self.bus.post(self.gpt1,recipient_id="gpt2",kind="execute",
                          body="test",request_id="req_000112")
        with self.assertRaisesRegex(MailboxError,"INVALID_LIMIT"):
            self.bus.inbox(self.gpt2,limit=51)

    def test_bounded_inbox_and_ack_frees_slot(self):
        ids=[]
        for i in range(256):
            ids.append(self.send(body="one",request_id=f"request_{i:08d}")["message_id"])
        self.assertEqual(len(self.bus.inbox(self.gpt2,limit=50)),50)
        with self.assertRaisesRegex(MailboxError,"RECIPIENT_QUEUE_FULL"):
            self.send(request_id="request_overfull")
        self.bus.ack(self.gpt2,message_id=ids[0])
        self.assertEqual(self.send(request_id="request_after_ack")["status"],"QUEUED")

    def test_multithread_same_request_id_one_insert(self):
        def one(_):
            return self.send(request_id="request_multi001")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes=list(pool.map(one,range(30)))
        self.assertEqual(len({x["message_id"] for x in outcomes}),1)
        self.assertEqual(sum(x["status"]=="QUEUED" for x in outcomes),1)
        self.assertEqual(len(self.bus.inbox(self.gpt2)),1)

    def test_uses_single_task_inbox_writer(self):
        self.send()
        with self.assertRaises(StorageUnavailable):
            SQLiteTaskStore(self.dbpath)
        self.assertEqual(list((self.root/"db").iterdir()),[self.dbpath])
        self.assertTrue(self.task_inbox.durable)


if __name__=="__main__":
    unittest.main()
