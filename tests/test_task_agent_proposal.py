"""Synthetic acceptance of agent-originated proposals; no live chat/network."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import RLock

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.task_agent_proposal import reserve_agent_proposal
from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
from ai_agent_engine.task_correlated_return import result_digest


class AgentProposalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "proposal.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.store = self.open_store(self.db)
        self.lead = MessagePrincipal("owner", "project", "lead",
                                     frozenset({"gpt1"}))
        self.planner = MessagePrincipal("owner", "project", "gpt1",
                                        frozenset({"gpt2"}))
        self.parent = self.store.assign(self.lead, recipient_id="gpt1",
            body=json.dumps({"type": "agent_task_planning", "recipient_id": "gpt2",
                             "objective": "Design a small arithmetic exercise"}),
            request_id="proposal-test-parent")["task_id"]
        self.cap = self.store.issue(self.parent, agent_id="gpt1", expected_generation=0)

    def open_store(self, db):
        clock = lambda: 1000.0
        return TaskCapabilityStore(AgentMessageBus(db, RLock(),
            owner_id="owner", project_id="project", clock=clock), clock=clock)

    def submit(self, body=None, kind="result"):
        if body is None:
            body = json.dumps({"type": "agent_task_proposal", "recipient_id": "gpt2",
                               "task": "Calculate 29 * 17."})
        self.store.submit_result(self.parent, self.cap.token, kind=kind, body=body)
        return result_digest(self.store.collect_result(self.parent))

    def reserve(self, digest, store=None, principal=None, recipient="gpt2"):
        return reserve_agent_proposal(store or self.store, principal or self.planner,
            parent_task_id=self.parent, expected_recipient_id=recipient,
            approved_result_digest=digest)

    def test_agent_authored_payload_persists_and_replays_across_restart(self):
        digest = self.submit()
        first = self.reserve(digest)
        self.assertEqual(first["in_reply_to"], self.parent)
        self.assertEqual(first["recipient_id"], "gpt2")
        self.assertNotEqual(first["task_id"], self.parent)
        child = self.store.issue(first["task_id"], agent_id="gpt2", expected_generation=0)
        raw = self.store.read_task(first["task_id"], child.token)
        self.assertEqual(json.loads(raw["body"]), {"type": "approved_agent_task",
            "in_reply_to": self.parent, "from_agent": "gpt1", "task": "Calculate 29 * 17."})
        self.store.submit_result(first["task_id"], child.token, kind="result", body="493")
        with closing(sqlite3.connect(self.path)) as db:
            store = self.open_store(db)
            again = self.reserve(digest, store=store)
            self.assertEqual(again["task_id"], first["task_id"])
            self.assertEqual(again["status"], "ALREADY_RECORDED")
            self.assertEqual(store.collect_result(first["task_id"])["body"], "493")

    def test_pending_wrong_digest_or_peer_cannot_reserve(self):
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_PENDING"):
            self.reserve("a" * 64)
        digest = self.submit()
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_APPROVAL_CHANGED"):
            self.reserve("a" * 64)
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_APPROVAL_DENIED"):
            self.reserve(digest, recipient="lead")
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_SOURCE_DENIED"):
            self.reserve(digest, principal=MessagePrincipal("owner","project","other",
                                                             frozenset({"gpt2"})))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0], 1)

    def test_self_declared_authority_and_duplicate_keys_are_rejected(self):
        digest = self.submit('{"type":"agent_task_proposal","recipient_id":"gpt2",'
                             '"task":"test","agent_id":"owner"}')
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_FORMAT_DENIED"):
            self.reserve(digest)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ae_task_assignments").fetchone()[0], 1)

    def test_duplicate_recipient_rejected(self):
        digest = self.submit('{"type":"agent_task_proposal","recipient_id":"lead",'
                             '"recipient_id":"gpt2","task":"test"}')
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_FORMAT_DENIED"):
            self.reserve(digest)

    def test_error_result_cannot_be_promoted(self):
        digest = self.submit(kind="error")
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_RESULT_DENIED"):
            self.reserve(digest)

    def test_source_task_did_not_authorize_proposal(self):
        parent = self.store.assign(self.lead, recipient_id="gpt1", body="plain task",
                                   request_id="ordinary-parent-task")["task_id"]
        cap = self.store.issue(parent, agent_id="gpt1", expected_generation=0)
        self.store.submit_result(parent, cap.token, kind="result",
            body='{"type":"agent_task_proposal","recipient_id":"gpt2","task":"test"}')
        with self.assertRaisesRegex(CapabilityDenied, "PROPOSAL_SOURCE_DENIED"):
            reserve_agent_proposal(self.store, self.planner, parent_task_id=parent,
                expected_recipient_id="gpt2",
                approved_result_digest=result_digest(self.store.collect_result(parent)))
