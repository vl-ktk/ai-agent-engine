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

    async def test_rotation_is_verified_idempotent_and_survives_restart(self):
        original = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        other = replace(self.pin, direct_url=self.pin.direct_url.rsplit('/', 1)[0]
                        + '/' + str(uuid4()))
        self.browser.contexts[0].pages = [self.project, FakePage(other.direct_url)]
        args = dict(expected_conversation_id=original.conversation_id,
                    expected_revision=original.revision, rotation_key='rotate_test_001',
                    connect=self.connect)
        result = rotate_existing_owner_project_chat(self.runtime, other, **args)
        self.assertEqual(result.revision, 2)
        self.assertEqual(result.predecessor_id, original.conversation_id)
        self.assertEqual(rotate_existing_owner_project_chat(self.runtime, other, **args), result)
        await self.runtime.aclose()
        self.runtime = self.make_runtime()
        self.assertEqual(self.active(), result)

    async def test_rotation_rejects_stale_or_unverified_chat(self):
        original = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        other = replace(self.pin, direct_url=self.pin.direct_url.rsplit('/', 1)[0]
                        + '/' + str(uuid4()))
        args = dict(expected_conversation_id=original.conversation_id,
                    expected_revision=original.revision, rotation_key='rotate_test_002',
                    connect=self.connect)
        with self.assertRaisesRegex(BrowserRouteCaptureHold, 'PROJECT_CHAT_EDITOR_UNVERIFIED'):
            rotate_existing_owner_project_chat(self.runtime, other, **args)
        self.browser.contexts[0].pages = [self.project, FakePage(other.direct_url)]
        args['expected_revision'] = 9
        with self.assertRaisesRegex(ChatRouteHold, 'ROUTE_REVISION_CHANGED'):
            rotate_existing_owner_project_chat(self.runtime, other, **args)
        self.assertEqual(self.active(), original)

    async def test_private_rotation_record_requires_private_file_and_cas(self):
        original = bind_existing_owner_project_chat(
            self.runtime, self.pin, connect=self.connect)
        other = replace(self.pin, direct_url=self.pin.direct_url.rsplit('/', 1)[0]
                        + '/' + str(uuid4()))
        self.browser.contexts[0].pages = [self.project, FakePage(other.direct_url)]
        path = self.root / 'rotation.json'
        record = {'agent_id': 'gpt1', 'chatgpt_project_id': PROJECT,
                  'direct_url': other.direct_url,
                  'expected_conversation_id': original.conversation_id,
                  'expected_revision': 1, 'rotation_key': 'rotate_private_001'}
        path.write_text(json.dumps(record), encoding='utf-8')
        path.chmod(0o644)
        with self.assertRaisesRegex(BrowserRouteCaptureHold, 'PRIVATE_ROTATION_PIN_INVALID'):
            rotate_private_owner_project_chat(self.runtime, path, connect=self.connect)
        self.assertEqual(self.active(), original)
        path.chmod(0o600)
        result = rotate_private_owner_project_chat(self.runtime, path, connect=self.connect)
        self.assertEqual(result.revision, 2)
        self.assertEqual(rotate_private_owner_project_chat(
            self.runtime, path, connect=self.connect), result)

    async def test_private_rotation_rejects_foreign_scope_fields(self):
        path = self.root / 'rotation.json'
        path.write_text(json.dumps({'owner_id': 'other'}), encoding='utf-8')
        path.chmod(0o600)
        with self.assertRaisesRegex(BrowserRouteCaptureHold, 'PRIVATE_ROTATION_PIN_INVALID'):
            rotate_private_owner_project_chat(self.runtime, path, connect=self.connect)
        self.assertEqual(self.connect_calls, 0)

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


if __name__ == "__main__":
    unittest.main()
