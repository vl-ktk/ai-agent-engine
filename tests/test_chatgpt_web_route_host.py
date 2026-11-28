"""WEB-18 in-process owner host route capture: offline Linux fixtures only."""
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

LINUX = sys.platform.startswith("linux")
if LINUX:
    from ai_agent_engine.browser_runtime import OwnerBrowserRuntime
    from ai_agent_engine.browser_operator import BrowserPolicy
    from ai_agent_engine.chatgpt_web_route_host import (
        bind_existing_owner_project_chat, bind_private_owner_project_chat,
        rotate_existing_owner_project_chat, rotate_private_owner_project_chat,
    )
    from ai_agent_engine.chatgpt_web_route_capture import (
        BrowserRouteCaptureHold, PinnedProjectChat,
    )
    from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold
    from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
    from ai_agent_engine.task_capabilities import TaskCapabilityStore
    from ai_agent_engine.task_api import OwnerScope, TaskInbox
    from ai_agent_engine.task_assignment import WorkspaceRoot
    from ai_agent_engine.task_storage import SQLiteTaskStore
    from tests.test_chatgpt_web_route_capture import FakeBrowser, FakePage

PROJECT = "g-p-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
SLUG = PROJECT + "-synthetic"
PROJECT_URL = "https://chatgpt.com/g/" + SLUG + "/project"


@unittest.skipUnless(LINUX, "existing host uses Linux directory flock")
class HostRouteBindingTests(unittest.IsolatedAsyncioTestCase):
    def make_runtime(self, *, allowed=True):
        inbox = TaskInbox(
            store=SQLiteTaskStore(self.root / "db" / "tasks.sqlite"),
            workspace_root=WorkspaceRoot(self.root / "tasks"),
        )
        prefix = "https://chatgpt.com/g/" + SLUG if allowed else "https://chatgpt.com/g/g-p-other"
        return OwnerBrowserRuntime(
            inbox, OwnerScope("ownerA", frozenset(("engine",))),
            project_id="engine", worker_id="browser-worker",
            policy=BrowserPolicy(
                ("chatgpt.com",), allowed_url_prefixes=(prefix,)
            ),
            browser_lock_root=WorkspaceRoot(self.root / "leases"),
            browser_lock_name="web18",
        )

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for dirname in ("db", "tasks", "leases"):
            (self.root / dirname).mkdir(mode=0o700)
        (self.root / "tasks" / "web18").mkdir(mode=0o700)
        (self.root / "leases" / "web18").mkdir(mode=0o700)
        self.runtime = self.make_runtime()
        self.pin = PinnedProjectChat(
            "ownerA", "engine", "gpt1", PROJECT,
            "https://chatgpt.com/g/" + SLUG + "/c/" + str(uuid4())
        )
        self.project = FakePage(PROJECT_URL)
        self.chat = FakePage(self.pin.direct_url)
        self.browser = FakeBrowser([self.project, self.chat])
        self.connect_calls = 0

    async def asyncTearDown(self):
        await self.runtime.aclose()
        self.tmp.cleanup()

    @contextmanager
    def connect(self, endpoint):
        self.assertEqual(endpoint, "http://127.0.0.1:9222")
        self.connect_calls += 1
        yield self.browser

    def active(self):
        routes = ChatGPTProjectRouteRegistry(
            self.runtime.inbox._store._db(), self.runtime.inbox._lock,
            owner_id="ownerA", project_id="engine",
            chatgpt_project_id=PROJECT,
            allowed_agents=frozenset(("gpt1", "gpt2")),
        )
        return routes.active(agent_id="gpt1")

    async def test_bind_once_and_survive_writer_restart(self):
        result = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        self.assertEqual(result.revision, 1)
        self.assertEqual(result.conversation_id, self.pin.direct_url.rsplit("/", 1)[-1])
        self.assertEqual(self.active(), result)
        self.assertEqual(bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect), result)
        await self.runtime.aclose()
        self.runtime = self.make_runtime()
        self.assertEqual(self.active(), result)
        self.assertEqual(self.connect_calls, 2)

    async def test_ambiguous_or_login_ui_does_not_bind(self):
        for page in (FakePage(self.pin.direct_url, login=True),
                     FakePage(self.pin.direct_url, editor=False)):
            self.browser.contexts[0].pages = [self.project, page]
            with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                        "PROJECT_CHAT_EDITOR_UNVERIFIED"):
                bind_existing_owner_project_chat(
                    self.runtime, self.pin, connect=self.connect)
            with self.assertRaisesRegex(ChatRouteHold, "ROUTE_NOT_BOUND"):
                self.active()

    async def test_wrong_owner_and_agent_rejected_before_cdp(self):
        for pin in (replace(self.pin, owner_id="other"),
                    replace(self.pin, project_id="other"),
                    replace(self.pin, agent_id="foreign")):
            with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                        "UNTRUSTED_PROJECT_PIN"):
                bind_existing_owner_project_chat(
                    self.runtime, pin, connect=self.connect)
        self.assertEqual(self.connect_calls, 0)

    async def test_legacy_url_policy_does_not_block_owner_chat_binding(self):
        await self.runtime.aclose()
        self.runtime = self.make_runtime(allowed=False)
        route = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        self.assertEqual(route, self.active())
        self.assertEqual(self.connect_calls, 1)

    async def test_active_task_blocks_implicit_route_binding(self):
        self.runtime.start("request_route_123", "Owner task", "Read only")
        with self.assertRaisesRegex(BrowserRouteCaptureHold, "BROWSER_TASK_ACTIVE"):
            bind_existing_owner_project_chat(
                self.runtime, self.pin, connect=self.connect)
        self.assertEqual(self.connect_calls, 0)

    async def test_exclusive_browser_lease_is_respected(self):
        lease = self.runtime.lock_root.acquire("web18")
        try:
            with self.assertRaisesRegex(BrowserRouteCaptureHold, "BROWSER_BUSY"):
                bind_existing_owner_project_chat(
                    self.runtime, self.pin, connect=self.connect)
            self.assertEqual(self.connect_calls, 0)
        finally:
            lease.close()

    async def test_wrong_chat_is_not_silently_rebound(self):
        original = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        other = replace(self.pin, direct_url=self.pin.direct_url.rsplit("/", 1)[0] +
                        "/" + str(uuid4()))
        self.browser.contexts[0].pages = [self.project, FakePage(other.direct_url)]
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_ALREADY_BOUND"):
            bind_existing_owner_project_chat(
                self.runtime, other, connect=self.connect)
        self.assertEqual(self.active(), original)

    async def test_private_pin_file_scoped_to_owner_runtime(self):
        path = self.root / "owner-route.json"
        path.write_text(json.dumps({
            "agent_id": "gpt1",
            "chatgpt_project_id": PROJECT,
            "direct_url": self.pin.direct_url,
        }), encoding="utf-8")
        path.chmod(0o600)
        result = bind_private_owner_project_chat(
            self.runtime, path, connect=self.connect)
        self.assertEqual(result.agent_id, "gpt1")
        self.assertEqual(self.active(), result)
        self.assertEqual(self.connect_calls, 1)

    async def test_invalid_or_public_pin_file_is_a_hold(self):
        path = self.root / "owner-route.json"
        path.write_text(json.dumps({
            "agent_id": "gpt1", "chatgpt_project_id": PROJECT,
            "direct_url": self.pin.direct_url, "owner_id": "foreign"
        }), encoding="utf-8")
        path.chmod(0o600)
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PRIVATE_ROUTE_PIN_INVALID"):
            bind_private_owner_project_chat(
                self.runtime, path, connect=self.connect)
        path.chmod(0o644)
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PRIVATE_ROUTE_PIN_INVALID"):
            bind_private_owner_project_chat(
                self.runtime, path, connect=self.connect)
        self.assertEqual(self.connect_calls, 0)

    async def test_connection_failure_sanitized_and_no_binding(self):
        @contextmanager
        def broken(_endpoint):
            raise ConnectionError("sensitive URL should not be exposed")
            yield
        with self.assertRaisesRegex(BrowserRouteCaptureHold, "ROUTE_BIND_UNAVAILABLE"):
            bind_existing_owner_project_chat(
                self.runtime, self.pin, connect=broken)
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_NOT_BOUND"):
            self.active()


    def capabilities(self):
        return TaskCapabilityStore(AgentMessageBus(
            self.runtime.inbox._store._db(), self.runtime.inbox._lock,
            owner_id="ownerA", project_id="engine",
        ))

    def successor(self):
        original = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        pin = replace(self.pin, direct_url=self.pin.direct_url.rsplit("/", 1)[0]
                      + "/" + str(uuid4()))
        self.browser.contexts[0].pages = [self.project, self.chat,
                                         FakePage(pin.direct_url)]
        return original, pin

    def rotate(self, original, pin, key="owner_rotation_01"):
        return rotate_existing_owner_project_chat(
            self.runtime, pin, expected_conversation_id=original.conversation_id,
            expected_revision=original.revision, rotation_key=key,
            connect=self.connect,
        )

    async def test_successor_cas_preserves_old_route_and_restart(self):
        original, pin = self.successor()
        self.capabilities()
        changed = self.rotate(original, pin)
        self.assertEqual(changed.revision, 2)
        self.assertEqual(changed.agent_id, original.agent_id)
        self.assertEqual(changed.predecessor_id, original.conversation_id)
        self.assertEqual(changed.direct_url, pin.direct_url)
        self.assertEqual(self.rotate(original, pin), changed)
        await self.runtime.aclose()
        self.runtime = self.make_runtime()
        self.assertEqual(self.active(), changed)
        routes = ChatGPTProjectRouteRegistry(
            self.runtime.inbox._store._db(), self.runtime.inbox._lock,
            owner_id="ownerA", project_id="engine",
            chatgpt_project_id=PROJECT, allowed_agents=frozenset({"gpt1", "gpt2"}),
        )
        self.assertEqual(routes.history(agent_id="gpt1"), (original, changed))

    async def test_missing_worker_state_holds(self):
        original, pin = self.successor()
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "WORKER_GRANT_STATE_UNAVAILABLE"):
            self.rotate(original, pin)
        self.assertEqual(self.active(), original)

    async def test_live_grant_holds_until_owner_revokes(self):
        original, pin = self.successor()
        store = self.capabilities()
        assigned = store.assign(
            MessagePrincipal("ownerA", "engine", "gpt2", frozenset({"gpt1"})),
            recipient_id="gpt1", body="control task",
            request_id="owner_assignment_01",
        )
        grant = store.issue(assigned["task_id"], agent_id="gpt1",
                            expected_generation=0)
        with self.assertRaisesRegex(BrowserRouteCaptureHold, "WORKER_GRANT_ACTIVE"):
            self.rotate(original, pin)
        self.assertEqual(self.active(), original)
        self.assertEqual(store.read_task(grant.task_id, grant.token)["body"],
                         "control task")
        store.revoke(grant.task_id, expected_generation=grant.generation)
        self.assertEqual(self.rotate(original, pin).revision, 2)

    async def test_completed_and_other_agent_grants_do_not_block(self):
        original, pin = self.successor()
        store = self.capabilities()
        for sender, recipient in (("gpt2", "gpt1"), ("gpt1", "gpt2")):
            assigned = store.assign(
                MessagePrincipal("ownerA", "engine", sender, frozenset({recipient})),
                recipient_id=recipient, body="control task",
                request_id="owner_assignment_" + recipient,
            )
            grant = store.issue(assigned["task_id"], agent_id=recipient,
                                expected_generation=0)
            if recipient == "gpt1":
                store.submit_result(grant.task_id, grant.token,
                                    kind="result", body="done")
                completed = grant.task_id
            else:
                other = grant
        self.assertEqual(self.rotate(original, pin).revision, 2)
        self.assertEqual(store.collect_result(completed)["body"], "done")
        self.assertEqual(store.read_task(other.task_id, other.token)["agent_id"], "gpt2")

    async def test_stale_revision_or_unverified_successor_holds(self):
        original, pin = self.successor()
        self.capabilities()
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_REVISION_CHANGED"):
            self.rotate(replace(original, revision=2), pin)
        self.browser.contexts[0].pages.append(FakePage(pin.direct_url))
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PROJECT_CHAT_EDITOR_UNVERIFIED"):
            self.rotate(original, pin)
        self.assertEqual(self.active(), original)

    async def test_different_chatgpt_project_holds(self):
        original, pin = self.successor()
        self.capabilities()
        project = "g-p-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        foreign = replace(pin, chatgpt_project_id=project,
                          direct_url="https://chatgpt.com/g/" + project + "/c/" + str(uuid4()))
        self.browser.contexts[0].pages = [
            FakePage("https://chatgpt.com/g/" + project + "/project"),
            FakePage(foreign.direct_url),
        ]
        with self.assertRaisesRegex(BrowserRouteCaptureHold, "UNTRUSTED_PROJECT_PIN"):
            self.rotate(original, foreign)
        self.assertEqual(self.active(), original)

    async def test_private_successor_pin_and_permissions(self):
        original, pin = self.successor()
        self.capabilities()
        path = self.root / "successor.json"
        path.write_text(json.dumps({
            "agent_id": pin.agent_id,
            "chatgpt_project_id": pin.chatgpt_project_id,
            "direct_url": pin.direct_url,
            "expected_conversation_id": original.conversation_id,
            "expected_revision": original.revision,
            "rotation_key": "owner_rotation_01",
        }), encoding="utf-8")
        path.chmod(0o644)
        with self.assertRaisesRegex(BrowserRouteCaptureHold, "PRIVATE_ROUTE_PIN_INVALID"):
            rotate_private_owner_project_chat(self.runtime, path, connect=self.connect)
        self.assertEqual(self.active(), original)
        path.chmod(0o600)
        self.assertEqual(rotate_private_owner_project_chat(
            self.runtime, path, connect=self.connect).revision, 2)


    def checkpoint_fixture(self, contexts):
        from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost
        from ai_agent_engine.chatgpt_web_send_recovery import SendRecovery
        from ai_agent_engine.chatgpt_web_send_checkpoint import SendCheckpointStore
        db, lock = self.runtime.inbox._store._db(), self.runtime.inbox._lock
        bus = AgentMessageBus(db, lock, owner_id="ownerA", project_id="engine")
        routes = ChatGPTProjectRouteRegistry(db, lock, owner_id="ownerA",
            project_id="engine", chatgpt_project_id=PROJECT,
            allowed_agents=frozenset({"gpt1","gpt2"}))
        principals = {a:MessagePrincipal("ownerA","engine",a,frozenset({"gpt1","gpt2"}-{a}))
                      for a in ("gpt1","gpt2")}
        checkpoints = SendCheckpointStore(SendRecovery(
            SendOnlyHost(bus,routes,principals,lambda _: None)))
        principal = principals["gpt1"]
        cp = checkpoints.capture(principal,instructions="Continue the approved task",
            source_sha256="a"*64,summary="Synthetic handoff",task_context=contexts)
        return checkpoints, principal, cp

    async def test_checkpoint_bound_rotation_preserves_unfinished_task(self):
        original, pin = self.successor()
        caps = self.capabilities()
        sender = MessagePrincipal("ownerA","engine","gpt2",frozenset({"gpt1"}))
        mid = caps.assign(sender,recipient_id="gpt1",body="synthetic",
                          request_id="owner_checkpoint_task_01")["task_id"]
        checkpoints, principal, cp = self.checkpoint_fixture({mid:"Continue pending task"})
        result = rotate_existing_owner_project_chat(self.runtime,pin,
            expected_conversation_id=original.conversation_id,
            expected_revision=original.revision,rotation_key="checkpoint_bound_01",
            connect=self.connect,checkpoints=checkpoints,principal=principal,
            checkpoint_id=cp.checkpoint_id,source_sha256="a"*64)
        self.assertEqual((result.agent_id,result.revision,result.predecessor_id),
                         ("gpt1",2,original.conversation_id))
        grant = caps.issue(mid,agent_id="gpt1",expected_generation=0)
        self.assertEqual(caps.read_task(mid,grant.token)["task_id"],mid)
        caps.submit_result(mid,grant.token,kind="result",body="continued")
        self.assertEqual(caps.collect_result(mid)["correlation_id"],mid)
        self.assertEqual(caps.collect_result(mid)["body"],"continued")
        self.assertEqual(json.loads(checkpoints.load(principal,cp.checkpoint_id).bootstrap)
                         ["tasks"][0]["task_id"],mid)

    async def test_checkpoint_bound_rotation_rejects_changed_task_set(self):
        original, pin = self.successor()
        caps = self.capabilities()
        checkpoints, principal, cp = self.checkpoint_fixture({})
        sender = MessagePrincipal("ownerA","engine","gpt2",frozenset({"gpt1"}))
        caps.assign(sender,recipient_id="gpt1",body="new synthetic task",
                    request_id="owner_checkpoint_task_02")
        with self.assertRaisesRegex(BrowserRouteCaptureHold,"CHECKPOINT_STALE"):
            rotate_existing_owner_project_chat(self.runtime,pin,
                expected_conversation_id=original.conversation_id,
                expected_revision=original.revision,rotation_key="checkpoint_bound_02",
                connect=self.connect,checkpoints=checkpoints,principal=principal,
                checkpoint_id=cp.checkpoint_id,source_sha256="a"*64)
        self.assertEqual(self.active(),original)

    async def test_checkpoint_bound_rotation_rejects_wrong_source(self):
        original, pin = self.successor()
        self.capabilities()
        checkpoints, principal, cp = self.checkpoint_fixture({})
        with self.assertRaisesRegex(BrowserRouteCaptureHold,"CHECKPOINT_STALE"):
            rotate_existing_owner_project_chat(self.runtime,pin,
                expected_conversation_id=original.conversation_id,
                expected_revision=original.revision,rotation_key="checkpoint_bound_03",
                connect=self.connect,checkpoints=checkpoints,principal=principal,
                checkpoint_id=cp.checkpoint_id,source_sha256="b"*64)
        self.assertEqual(self.active(),original)


if __name__ == "__main__":
    unittest.main()
