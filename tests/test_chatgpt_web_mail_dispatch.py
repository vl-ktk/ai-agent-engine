"""WEB-18: synthetic same-writer GPT mailbox -> pinned chat send intent tests."""
from __future__ import annotations

from hashlib import sha256
import sqlite3
from threading import RLock
import unittest
from uuid import uuid4

from ai_agent_engine.agent_message_bus import (
    AgentMessageBus, MessagePrincipal,
)
from ai_agent_engine.chatgpt_web_routes import (
    BrowserChatObservation, ChatGPTProjectRouteRegistry,
)
from ai_agent_engine.chatgpt_web_mail_dispatch import (
    ChatGPTProjectMailDispatch, Web18MailDispatchHold,
)


OWNER, PROJECT = "ownerA", "engine"
CHATGPT_PROJECT = "g-p-6afb16c6a7e4819188b93bda33bccf59"
SLUG = CHATGPT_PROJECT + "-ai-agent-engine"
URL_BASE = "https://chatgpt.com/g/" + SLUG + "/c/"
PROMPT = "Private synthetic message, never put this in a receipt"


class SingleWriterMailDispatchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.lock = RLock()
        self.bus = AgentMessageBus(self.db, self.lock,
                                   owner_id=OWNER, project_id=PROJECT,
                                   clock=lambda: 2000.0)
        self.routes = ChatGPTProjectRouteRegistry(
            self.db, self.lock, owner_id=OWNER, project_id=PROJECT,
            chatgpt_project_id=CHATGPT_PROJECT,
            allowed_agents=frozenset(("gpt1", "gpt2")),
            clock=lambda: 2000.0)
        self.sender = MessagePrincipal(OWNER, PROJECT, "gpt1",
                                       frozenset({"gpt2"}))
        self.recipient = MessagePrincipal(OWNER, PROJECT, "gpt2",
                                          frozenset({"gpt1"}))
        self.dispatcher = ChatGPTProjectMailDispatch(
            self.bus, self.routes, clock=lambda: 2000.0)

    def tearDown(self):
        self.db.close()

    def bind(self, agent="gpt2", chat_id=None):
        chat_id = chat_id or str(uuid4())
        url = URL_BASE + chat_id
        return self.routes.bind_initial(
            agent_id=agent,
            observation=BrowserChatObservation(
                OWNER, PROJECT, agent, CHATGPT_PROJECT, chat_id,
                url, True),
        )

    def post(self, *, kind="task", body=PROMPT):
        return self.bus.post(
            self.sender, recipient_id="gpt2", kind=kind,
            body=body, request_id="req_" + uuid4().hex,
            ttl_seconds=3600,
        )["message_id"]

    def test_missing_gpt2_route_holds_without_write(self):
        # This models the current Netcup state: only gpt1 has a route.
        self.bind(agent="gpt1")
        mid = self.post()
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "DESTINATION_CHAT_NOT_REGISTERED",
        ):
            self.dispatcher.prepare(mid)
        self.assertIsNone(self.dispatcher.receipt(mid))
        self.assertEqual(self.bus.receipt(self.sender, message_id=mid)
                         ["status"], "PENDING")

    def test_one_prepare_unknown_candidate_then_sticky_hold(self):
        route = self.bind()
        mid = self.post()
        ticket = self.dispatcher.prepare(mid)
        self.assertEqual(ticket.direct_url, route.direct_url)
        self.assertEqual(ticket.body, PROMPT)
        self.assertEqual(ticket.route_revision, 1)
        self.assertNotIn(PROMPT, repr(ticket))
        self.assertNotIn(route.direct_url, repr(ticket))
        self.assertNotIn(PROMPT, repr(self.dispatcher.receipt(mid)))
        self.assertEqual(self.dispatcher.receipt(mid).state, "PREPARED")
        attempt = sha256(b"unique-attempt").hexdigest()
        receipt = self.dispatcher.mark_send_unknown(
            ticket, attempt_sha256=attempt)
        self.assertEqual(receipt.state, "UNKNOWN_SEND")
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "SEND_ALREADY_ATTEMPTED",
        ):
            self.dispatcher.mark_send_unknown(ticket, attempt_sha256=attempt)
        candidate = self.dispatcher.record_candidate(
            mid, attempt_sha256=attempt,
            candidate_sha256=sha256(b"candidate").hexdigest())
        self.assertEqual(candidate.state, "CANDIDATE")
        self.assertEqual(self.bus.receipt(self.sender, message_id=mid)
                         ["status"], "PENDING")
        self.assertFalse(self.bus.receipt(self.sender, message_id=mid)
                         ["provider_ack"])
        self.assertEqual(self.dispatcher.hold(mid).state, "HOLD")
        with self.assertRaises(Web18MailDispatchHold):
            self.dispatcher.prepare(mid)

    def test_restart_like_second_instance_refuses_duplicate_and_parallel(self):
        self.bind()
        first_id = self.post()
        self.dispatcher.prepare(first_id)
        second = ChatGPTProjectMailDispatch(
            self.bus, self.routes, clock=lambda: 2000.0)
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "EXISTING_OR_UNCERTAIN_DELIVERY",
        ):
            second.prepare(first_id)
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "EXISTING_OR_UNCERTAIN_DELIVERY",
        ):
            second.prepare(self.post(body="another request"))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM ae_web18_mail_dispatch").fetchone()[0], 1)

    def test_route_revision_change_before_send_is_hold(self):
        old = self.bind()
        mid = self.post()
        ticket = self.dispatcher.prepare(mid)
        new_id = str(uuid4())
        self.routes.rotate(
            agent_id="gpt2",
            observation=BrowserChatObservation(
                OWNER, PROJECT, "gpt2", CHATGPT_PROJECT,
                new_id, URL_BASE + new_id, True),
            expected_conversation_id=old.conversation_id,
            expected_revision=1,
            rotation_key="rotation_new_cas_0001",
        )
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "DESTINATION_ROUTE_CHANGED",
        ):
            self.dispatcher.mark_send_unknown(
                ticket, attempt_sha256=sha256(b"attempt").hexdigest())
        self.assertEqual(self.dispatcher.receipt(mid).state, "PREPARED")

    def test_ack_or_expiry_between_prepare_and_send_is_hold(self):
        self.bind()
        mid = self.post()
        ticket = self.dispatcher.prepare(mid)
        self.bus.ack(self.recipient, message_id=mid)
        with self.assertRaisesRegex(
            Web18MailDispatchHold, "MESSAGE_CHANGED_BEFORE_SEND",
        ):
            self.dispatcher.mark_send_unknown(
                ticket, attempt_sha256=sha256(b"attempt").hexdigest())
        self.assertEqual(self.dispatcher.receipt(mid).state, "PREPARED")

    def test_wrong_direction_and_untrusted_connection_refused(self):
        self.bind()
        reply = self.bus.post(
            self.recipient, recipient_id="gpt1", kind="result",
            body="wrong-way", request_id="wrong-way-001",
            ttl_seconds=3600)["message_id"]
        with self.assertRaisesRegex(Web18MailDispatchHold,
                                    "MESSAGE_NOT_DELIVERABLE"):
            self.dispatcher.prepare(reply)
        other = sqlite3.connect(":memory:")
        try:
            second = ChatGPTProjectRouteRegistry(
                other, RLock(), owner_id=OWNER, project_id=PROJECT,
                chatgpt_project_id=CHATGPT_PROJECT,
                allowed_agents=frozenset(("gpt1", "gpt2")))
            with self.assertRaisesRegex(Web18MailDispatchHold,
                                        "TRUSTED_SINGLE_WRITER_REQUIRED"):
                ChatGPTProjectMailDispatch(self.bus, second)
        finally:
            other.close()

    def test_no_implicit_response_ack_or_browser_side_effect(self):
        self.bind()
        mid = self.post()
        ticket = self.dispatcher.prepare(mid)
        self.assertEqual(self.bus.inbox(self.recipient)[0]["message_id"], mid)
        self.assertEqual(self.dispatcher.receipt(mid).state, "PREPARED")
        with self.assertRaisesRegex(Web18MailDispatchHold,
                                    "INVALID_SEND_INTENT"):
            self.dispatcher.mark_send_unknown(
                ticket, attempt_sha256="invalid")
        self.assertEqual(self.dispatcher.receipt(mid).state, "PREPARED")
        self.assertEqual(self.bus.receipt(self.sender, message_id=mid)
                         ["status"], "PENDING")


if __name__ == "__main__":
    unittest.main()
