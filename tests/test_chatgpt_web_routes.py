"""WEB-18 URL-first ordinary ChatGPT Project routing with the real TaskInbox writer.

All URLs/Project evidence are synthetic. No ChatGPT account, Netcup or Send.
"""
import concurrent.futures
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

LINUX = sys.platform.startswith("linux")
if LINUX:
    from ai_agent_engine.chatgpt_web_routes import (
        BrowserChatObservation, ChatGPTProjectRouteRegistry, ChatRouteHold,
    )
    from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
    from ai_agent_engine.task_api import TaskInbox
    from ai_agent_engine.task_assignment import WorkspaceRoot
    from ai_agent_engine.task_storage import SQLiteTaskStore, StorageUnavailable


@unittest.skipUnless(LINUX, "Existing SQLiteTaskStore is POSIX-flock only")
class ChatRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ae-chat-routes-")
        root = Path(self.tmp.name)
        (root / "db").mkdir(mode=0o700)
        (root / "work").mkdir(mode=0o700)
        self.dbpath = root / "db" / "tasks.sqlite"
        self.work = root / "work"
        self.open()
        self.one = self.observed("gpt1")
        self.two = self.observed("gpt2")

    def open(self):
        self.inbox = TaskInbox(
            store=SQLiteTaskStore(self.dbpath),
            workspace_root=WorkspaceRoot(self.work))
        self.routes = ChatGPTProjectRouteRegistry(
            self.inbox._store._db(), self.inbox._lock,
            owner_id="ownerA", project_id="engine",
            chatgpt_project_id="g-p-example", allowed_agents=frozenset({"gpt1", "gpt2"}))

    def tearDown(self):
        self.inbox.close()
        self.tmp.cleanup()

    def restart(self):
        self.inbox.close()
        self.open()

    @staticmethod
    def observed(agent, conversation=None):
        conversation = conversation or str(uuid4())
        return BrowserChatObservation(
            "ownerA", "engine", agent, "g-p-example",
            conversation, "https://chatgpt.com/c/" + conversation, True)

    def test_bind_exact_direct_url_and_no_second_writer(self):
        route = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        self.assertEqual(route.direct_url, self.one.direct_url)
        self.assertEqual(route.revision, 1)
        self.assertEqual(route.chatgpt_project_id, "g-p-example")
        self.assertEqual(self.routes.active(agent_id="gpt1"), route)
        self.assertEqual(self.routes.history(agent_id="gpt1"), (route,))
        with self.assertRaises(StorageUnavailable):
            SQLiteTaskStore(self.dbpath)
        self.assertEqual(list(self.dbpath.parent.iterdir()), [self.dbpath])

    def test_rebind_exact_retry_but_no_silent_reassignment(self):
        bound = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        self.assertEqual(self.routes.bind_initial(agent_id="gpt1", observation=self.one), bound)
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_ALREADY_BOUND"):
            self.routes.bind_initial(agent_id="gpt1", observation=self.observed("gpt1"))
        self.assertEqual(len(self.routes.history(agent_id="gpt1")), 1)

    def test_cannot_reuse_another_agents_conversation(self):
        self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        alias = replace(self.one, agent_id="gpt2")
        with self.assertRaisesRegex(ChatRouteHold, "CONVERSATION_ALREADY_ASSIGNED"):
            self.routes.bind_initial(agent_id="gpt2", observation=alias)
        self.assertEqual(self.routes.history(agent_id="gpt2"), ())

    def test_project_scoped_direct_permalink_and_rotation_are_supported(self):
        chat_id = self.one.conversation_id
        direct = "https://chatgpt.com/g/g-p-example/c/" + chat_id
        owner = replace(self.one, direct_url=direct)
        old = self.routes.bind_initial(agent_id="gpt1", observation=owner)
        self.assertEqual(old.direct_url, direct)
        self.assertEqual(old.chatgpt_project_id, "g-p-example")
        next_chat = self.observed("gpt1")
        next_project_url = ("https://chatgpt.com/g/g-p-example-project-slug/c/"
                            + next_chat.conversation_id)
        next_chat = replace(next_chat, direct_url=next_project_url)
        newer = self.routes.rotate(
            agent_id="gpt1", observation=next_chat,
            expected_conversation_id=chat_id, expected_revision=1,
            rotation_key="rotation_project_00001")
        self.assertEqual(newer.direct_url, next_project_url)
        self.assertEqual(self.routes.history(agent_id="gpt1"), (old, newer))
        self.restart()
        self.assertEqual(self.routes.active(agent_id="gpt1"), newer)

    def test_project_permalink_cannot_claim_another_project_or_share(self):
        wrong = "https://chatgpt.com/g/g-p-foreign/c/" + self.one.conversation_id
        for candidate in (wrong, wrong + "?source=agent",
                          "https://chatgpt.com/g/g-p-example/c/"
                          + self.one.conversation_id + "/"):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(ChatRouteHold, "INVALID_CHAT_URL"):
                    self.routes.bind_initial(
                        agent_id="gpt1",
                        observation=replace(self.one, direct_url=candidate))

    def test_rotation_atomic_historical_and_restart_safe(self):
        old = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        new = self.observed("gpt1")
        latest = self.routes.rotate(
            agent_id="gpt1", observation=new,
            expected_conversation_id=old.conversation_id,
            expected_revision=1, rotation_key="rotation_20261123_00001")
        self.assertEqual(latest.revision, 2)
        self.assertEqual(latest.predecessor_id, old.conversation_id)
        self.assertEqual(latest.conversation_id, new.conversation_id)
        self.assertEqual(self.routes.active(agent_id="gpt1"), latest)
        self.assertEqual(self.routes.history(agent_id="gpt1"), (old, latest))
        self.restart()
        self.assertEqual(self.routes.active(agent_id="gpt1"), latest)
        self.assertEqual(self.routes.history(agent_id="gpt1"), (old, latest))
        self.assertEqual(
            self.routes.rotate(
                agent_id="gpt1", observation=new,
                expected_conversation_id=old.conversation_id,
                expected_revision=1, rotation_key="rotation_20261123_00001"),
            latest)

    def test_stale_compare_and_swap_never_overwrites_active_route(self):
        original = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        update = self.observed("gpt1")
        committed = self.routes.rotate(
            agent_id="gpt1", observation=update,
            expected_conversation_id=original.conversation_id,
            expected_revision=1, rotation_key="rotation_stable_111")
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_REVISION_CHANGED"):
            self.routes.rotate(
                agent_id="gpt1", observation=self.observed("gpt1"),
                expected_conversation_id=original.conversation_id,
                expected_revision=1, rotation_key="rotation_stale_222")
        with self.assertRaisesRegex(ChatRouteHold, "ROTATION_KEY_CONFLICT"):
            self.routes.rotate(
                agent_id="gpt1", observation=self.observed("gpt1"),
                expected_conversation_id=original.conversation_id,
                expected_revision=1, rotation_key="rotation_stable_111")
        self.assertEqual(self.routes.active(agent_id="gpt1"), committed)

    def test_same_chat_cannot_be_rotated_back_or_reused(self):
        original = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        with self.assertRaisesRegex(ChatRouteHold, "ROTATION_REQUIRES_NEW_CHAT"):
            self.routes.rotate(
                agent_id="gpt1", observation=self.one,
                expected_conversation_id=original.conversation_id,
                expected_revision=1, rotation_key="rotation_same_100")
        second = self.observed("gpt1")
        self.routes.rotate(agent_id="gpt1", observation=second,
                           expected_conversation_id=original.conversation_id,
                           expected_revision=1, rotation_key="rotation_second_101")
        with self.assertRaisesRegex(ChatRouteHold, "CONVERSATION_ALREADY_ASSIGNED"):
            self.routes.rotate(agent_id="gpt1", observation=self.one,
                               expected_conversation_id=second.conversation_id,
                               expected_revision=2, rotation_key="rotation_back_102")

    def test_scope_authority_and_project_proof_fail_closed(self):
        self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        variants = (
            replace(self.one, owner_id="foreign"),
            replace(self.one, project_id="other"),
            replace(self.one, agent_id="gpt2"),
            replace(self.one, chatgpt_project_id="g-p-other"),
            replace(self.one, project_membership_verified=False),
            replace(self.one, project_membership_verified=1),
        )
        for bad in variants:
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ChatRouteHold, "CHAT_PROJECT_UNVERIFIED"):
                    self.routes.bind_initial(agent_id="gpt1", observation=bad)
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_AGENT_DENIED"):
            self.routes.active(agent_id="foreign")
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_AGENT_DENIED"):
            self.routes.bind_initial(agent_id="foreign", observation=self.one)
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_NOT_BOUND"):
            self.routes.active(agent_id="gpt2")

    def test_reject_shared_preview_and_untrusted_host_query(self):
        bad_urls = [
            "https://chatgpt.com/share/" + self.one.conversation_id,
            "https://evil-chatgpt.com/c/" + self.one.conversation_id,
            "https://chatgpt.com.evil.tld/c/" + self.one.conversation_id,
            "http://chatgpt.com/c/" + self.one.conversation_id,
            "https://chatgpt.com:443/c/" + self.one.conversation_id,
            "https://user@chatgpt.com/c/" + self.one.conversation_id,
            "https://chatgpt.com/c/" + self.one.conversation_id + "?user=1",
            "https://chatgpt.com/c/" + self.one.conversation_id + "#fragment",
            "https://chatgpt.com/c/" + self.one.conversation_id + "/",
            "https://chatgpt.com/%63/" + self.one.conversation_id,
            "https://chatgpt.com/g/g-p-foreign/c/" + self.one.conversation_id,
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaisesRegex(ChatRouteHold, "INVALID_CHAT_URL"):
                    self.routes.bind_initial(
                        agent_id="gpt1", observation=replace(self.one, direct_url=url))
        self.assertEqual(self.routes.history(agent_id="gpt1"), ())

    def test_unsafe_or_mismatched_conversation_id(self):
        variants = ["../share/evil", "not-a-uuid", self.one.conversation_id.upper(),
                    self.one.conversation_id + "?", " c "]
        for bad in variants:
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ChatRouteHold, "INVALID_CONVERSATION_ID"):
                    self.routes.bind_initial(
                        agent_id="gpt1", observation=replace(
                            self.one, conversation_id=bad))
        self.assertEqual(self.routes.history(agent_id="gpt1"), ())

    def test_parallel_cas_only_one_rotation_can_win(self):
        first = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        candidates = [self.observed("gpt1") for _ in range(8)]
        def update(i):
            try:
                return self.routes.rotate(
                    agent_id="gpt1", observation=candidates[i],
                    expected_conversation_id=first.conversation_id,
                    expected_revision=1, rotation_key=f"rotation_race_{i:08d}")
            except ChatRouteHold:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(update, range(8)))
        self.assertEqual(sum(x is not None for x in results), 1)
        self.assertEqual(self.routes.active(agent_id="gpt1").revision, 2)
        self.assertEqual(len(self.routes.history(agent_id="gpt1")), 2)

    def test_separate_project_scope_and_no_cross_project_route_leak(self):
        own = self.routes.bind_initial(agent_id="gpt1", observation=self.one)
        other = ChatGPTProjectRouteRegistry(
            self.inbox._store._db(), self.inbox._lock,
            owner_id="ownerA", project_id="other-project",
            chatgpt_project_id="g-p-other", allowed_agents=frozenset({"gpt1"}))
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_NOT_BOUND"):
            other.active(agent_id="gpt1")
        self.assertEqual(self.routes.active(agent_id="gpt1"), own)
        foreign = ChatGPTProjectRouteRegistry(
            self.inbox._store._db(), self.inbox._lock,
            owner_id="another-owner", project_id="engine",
            chatgpt_project_id="g-p-example", allowed_agents=frozenset({"gpt1"}))
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_NOT_BOUND"):
            foreign.active(agent_id="gpt1")

    def test_message_bus_receipt_survives_route_rotation(self):
        bus = AgentMessageBus(self.inbox._store._db(), self.inbox._lock,
                              owner_id="ownerA", project_id="engine")
        gpt1 = MessagePrincipal("ownerA", "engine", "gpt1", frozenset({"gpt2"}))
        gpt2 = MessagePrincipal("ownerA", "engine", "gpt2", frozenset({"gpt1"}))
        message = bus.post(gpt1, recipient_id="gpt2", kind="task",
                           body="Synthetic task", request_id="routing_test_00001")
        self.routes.bind_initial(agent_id="gpt2", observation=self.two)
        self.routes.rotate(
            agent_id="gpt2", observation=self.observed("gpt2"),
            expected_conversation_id=self.two.conversation_id,
            expected_revision=1, rotation_key="rotation_mailbox_00001")
        self.assertEqual(bus.inbox(gpt2)[0]["message_id"], message["message_id"])
        self.assertEqual(bus.inbox(gpt2)[0]["body"], "Synthetic task")
        self.restart()
        newbus = AgentMessageBus(self.inbox._store._db(), self.inbox._lock,
                                 owner_id="ownerA", project_id="engine")
        self.assertEqual(newbus.inbox(gpt2)[0]["message_id"], message["message_id"])


if __name__ == "__main__":
    unittest.main()
