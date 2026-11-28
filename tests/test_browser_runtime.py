"""WEB-18 real SQLite runtime, crash fence and optional MCP protocol."""
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

LINUX = sys.platform.startswith("linux")
if LINUX:
    from ai_agent_engine.browser_runtime import (
        OwnerBrowserRuntime, OwnerBearerASGI, create_owner_runtime_mcp)
    from ai_agent_engine.browser_operator import BrowserHold, BrowserOperator, BrowserPolicy
    from ai_agent_engine.task_api import OwnerScope, TaskInbox
    from ai_agent_engine.task_assignment import WorkspaceRoot
    from ai_agent_engine.task_state import TaskState
    from ai_agent_engine.task_storage import SQLiteTaskStore, StorageUnavailable
    from tests.test_browser_operator import FakeContext, FakePage
try:
    from mcp import Client
except ImportError:
    Client = None


def fixture(root):
    for name in ("db", "tasks", "leases"):
        (root/name).mkdir(mode=0o700, exist_ok=True)
    for name in ("tasks", "leases"):
        (root/name/"web18").mkdir(mode=0o700, exist_ok=True)
    inbox = TaskInbox(store=SQLiteTaskStore(root/"db"/"tasks.sqlite"),
                      workspace_root=WorkspaceRoot(root/"tasks"))
    context = FakeContext(FakePage("https://example.com/project/original"))
    @contextmanager
    def connect(policy, **kwargs):
        yield BrowserOperator(context, policy, **kwargs)
    runtime = OwnerBrowserRuntime(
        inbox, OwnerScope("owner", frozenset({"project"})), project_id="project",
        worker_id="browser-worker",
        policy=BrowserPolicy(("example.com",), allowed_url_prefixes=(
            "https://example.com/project",)),
        browser_lock_root=WorkspaceRoot(root/"leases"), browser_lock_name="web18",
        connect=connect)
    return runtime, context


@unittest.skipUnless(LINUX, "Linux task runtime requires POSIX flock and private modes")
class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime, self.context = fixture(self.root)

    async def asyncTearDown(self):
        await self.runtime.aclose()
        self.temp.cleanup()

    def start(self, key="request_0001"):
        return self.runtime.start(key, "Browser task", "Inspect approved pages")

    async def test_open_registered_chat_uses_exact_stored_url(self):
        from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry, BrowserChatObservation
        from uuid import UUID
        routes=ChatGPTProjectRouteRegistry(self.runtime.inbox._store._db(),self.runtime.inbox._lock,
            owner_id="owner",project_id="project",chatgpt_project_id="g-p-fixture",
            allowed_agents=frozenset({"gpt1","gpt2"}))
        for i,agent in enumerate(("gpt1","gpt2"),1):
            cid=str(UUID(int=i))
            url="https://chatgpt.com/g/g-p-fixture/c/"+cid
            routes.bind_initial(agent_id=agent,observation=BrowserChatObservation(
                "owner","project",agent,"g-p-fixture",cid,url,True))
            self.context.pages.append(FakePage(url))
        self.start()
        target=routes.active(agent_id="gpt2")
        result=await self.runtime.open_registered_chat("gpt2","route_open_1",
            allowed_agents=frozenset({"gpt1","gpt2"}))
        self.assertEqual(json.loads(result)["status"],"SELECTED")
        self.assertEqual(len(self.context.pages),3)
        self.assertNotIn(target.direct_url,result)
        self.assertTrue(json.loads(await self.runtime.invoke("browser_tabs"))[2]["selected"])
        with self.assertRaisesRegex(BrowserHold,"REGISTERED_AGENT_DENIED"):
            await self.runtime.open_registered_chat("foreign","route_open_2",
                allowed_agents=frozenset({"gpt1","gpt2"}))


    def rotation_fixture(self):
        from ai_agent_engine.agent_message_bus import AgentMessageBus
        from ai_agent_engine.task_capabilities import TaskCapabilityStore
        from ai_agent_engine.chatgpt_web_routes import (
            ChatGPTProjectRouteRegistry, BrowserChatObservation,
        )
        from tests.test_chatgpt_web_route_capture import (
            FakePage as RoutePage, FakeLocator as RouteLocator,
        )
        from uuid import UUID

        class SuccessorPage(FakePage):
            def __init__(self, url):
                super().__init__(url)
                self.route_page = RoutePage(url)
                self.link_visible = True

            def locator(self, selector):
                if selector.startswith('a[href="'):
                    return RouteLocator([self.link_visible])
                if selector == "body":
                    return super().locator(selector)
                return self.route_page.locator(selector)

        db, lock = self.runtime.inbox._store._db(), self.runtime.inbox._lock
        routes = ChatGPTProjectRouteRegistry(
            db, lock, owner_id="owner", project_id="project",
            chatgpt_project_id="g-p-fixture",
            allowed_agents=frozenset({"gpt1", "gpt2"}),
        )
        store = TaskCapabilityStore(AgentMessageBus(
            db, lock, owner_id="owner", project_id="project"))
        prefix = "https://chatgpt.com/g/g-p-fixture/c/"
        for n, agent in enumerate(("gpt1", "gpt2"), 1):
            cid = str(UUID(int=n))
            url = prefix + cid
            routes.bind_initial(agent_id=agent, observation=BrowserChatObservation(
                "owner", "project", agent, "g-p-fixture", cid, url, True))
            self.context.pages.append(FakePage(url))
        successor = SuccessorPage(prefix + str(UUID(int=3)))
        self.context.pages.append(successor)
        self.start()
        return routes, store, successor

    async def rotate_fixture(self, url, revision=1, op="rotation_test_01",
                             agent="gpt1"):
        return json.loads(await self.runtime.rotate_registered_chat(
            agent, revision, url, op, allowed_agents=frozenset({"gpt1", "gpt2"})))

    async def test_owner_runtime_rotates_selected_exact_successor(self):
        routes, store, successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        other = routes.active(agent_id="gpt2")
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_successor_01")
        result = await self.rotate_fixture(successor.url)
        self.assertEqual(result, {"status": "ROTATED", "agent_id": "gpt1", "revision": 2})
        self.assertEqual(routes.history(agent_id="gpt1")[0], old)
        self.assertEqual(routes.active(agent_id="gpt1").predecessor_id, old.conversation_id)
        self.assertEqual(routes.active(agent_id="gpt1").direct_url, successor.url)
        self.assertEqual(routes.active(agent_id="gpt2"), other)
        self.assertEqual((await self.rotate_fixture(successor.url))["status"], "ALREADY_RECORDED")
        self.assertEqual(len(routes.history(agent_id="gpt1")), 2)
        self.assertIsNone(successor.last_navigation)

    async def test_owner_runtime_rotation_preserves_predecessor_draft(self):
        routes, _, successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        predecessor = next(p for p in self.context.pages if p.url == old.direct_url)
        # The synthetic locator records writes. Seed an unsent draft and prove
        # the actual rotation path does not edit, navigate or close its page.
        draft = "Unsaved synthetic draft"
        predecessor._locator.fill(draft)
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_draft_successor_01")
        self.assertEqual((await self.rotate_fixture(successor.url))["revision"], 2)
        self.assertEqual(predecessor._locator.actions, [("fill", draft)])
        self.assertEqual(predecessor.keyboard.actions, [])
        self.assertEqual(predecessor.mouse.actions, [])
        self.assertEqual(predecessor.url, old.direct_url)
        self.assertIsNone(predecessor.last_navigation)
        self.assertFalse(predecessor.is_closed())
        self.assertIn(predecessor, self.context.pages)
        self.assertEqual(routes.history(agent_id="gpt1")[0], old)

    async def test_owner_runtime_accepts_same_project_url_alias_and_opens_actual_url(self):
        routes, _, successor = self.rotation_fixture()
        sidebar_url = successor.url
        successor.url = sidebar_url.replace("/g-p-fixture/", "/g-p-fixture-ai-agent-engine/")
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_alias_01")
        self.assertEqual((await self.rotate_fixture(sidebar_url))["revision"], 2)
        self.assertEqual(routes.active(agent_id="gpt1").direct_url, successor.url)
        result = json.loads(await self.runtime.open_registered_chat(
            "gpt1", "open_alias_01", allowed_agents=frozenset({"gpt1", "gpt2"})))
        self.assertEqual(result, {"status": "SELECTED", "tab_id": "tab-4"})
        self.assertEqual(len(self.context.pages), 4)

    async def test_owner_runtime_refuses_duplicate_alias_and_foreign_project(self):
        routes, _, successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        sidebar_url = successor.url
        successor.url = sidebar_url.replace("/g-p-fixture/", "/g-p-fixture-ai-agent-engine/")
        duplicate = FakePage(sidebar_url)
        self.context.pages.append(duplicate)
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_alias_02")
        with self.assertRaisesRegex(BrowserHold, "SUCCESSOR_CHAT_UNVERIFIED"):
            await self.rotate_fixture(sidebar_url)
        self.context.pages.remove(duplicate)
        successor.url = sidebar_url.replace("/g-p-fixture/", "/g-p-foreign/")
        with self.assertRaisesRegex(BrowserHold, "SUCCESSOR_CHAT_UNVERIFIED"):
            await self.rotate_fixture(sidebar_url, op="rotation_alias_02")
        self.assertEqual(routes.active(agent_id="gpt1"), old)

    async def test_owner_runtime_refuses_wrong_selected_page_or_missing_link(self):
        routes, _, successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        await self.runtime.invoke("browser_select_tab", tab_id="tab-3",
                                  operation_id="select_other_01")
        with self.assertRaisesRegex(BrowserHold, "SUCCESSOR_CHAT_UNVERIFIED"):
            await self.rotate_fixture(successor.url)
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_successor_02")
        successor.link_visible = False
        with self.assertRaisesRegex(BrowserHold, "SUCCESSOR_CHAT_UNVERIFIED"):
            await self.rotate_fixture(successor.url, op="rotation_test_02")
        self.assertEqual(routes.active(agent_id="gpt1"), old)
        self.assertEqual(self.runtime.status()["unknown_operations"], 0)

    async def test_owner_runtime_refuses_live_grant_stale_revision_or_wrong_agent(self):
        from ai_agent_engine.agent_message_bus import MessagePrincipal
        routes, store, successor = self.rotation_fixture()
        original = routes.active(agent_id="gpt1")
        a = store.assign(MessagePrincipal("owner", "project", "gpt2", frozenset({"gpt1"})),
                         recipient_id="gpt1", body="control task", request_id="rotation_task_01")
        grant = store.issue(a["task_id"], agent_id="gpt1", expected_generation=0)
        await self.runtime.invoke("browser_select_tab", tab_id="tab-4",
                                  operation_id="select_successor_03")
        with self.assertRaisesRegex(BrowserHold, "WORKER_GRANT_ACTIVE"):
            await self.rotate_fixture(successor.url)
        with self.assertRaisesRegex(BrowserHold, "ROUTE_REVISION_CHANGED"):
            await self.rotate_fixture(successor.url, revision=2, op="rotation_test_02")
        with self.assertRaisesRegex(BrowserHold, "REGISTERED_AGENT_DENIED"):
            await self.rotate_fixture(successor.url, agent="foreign", op="rotation_test_03")
        self.assertEqual(routes.active(agent_id="gpt1"), original)
        self.assertEqual(store.read_task(grant.task_id, grant.token)["body"], "control task")
        store.revoke(grant.task_id, expected_generation=grant.generation)
        self.assertEqual((await self.rotate_fixture(successor.url, op="rotation_test_04"))["revision"], 2)

    async def test_capability_dispatch_uses_one_leased_browser_operation(self):
        from ai_agent_engine.agent_message_bus import MessagePrincipal
        from tests.test_browser_operator import FakeLocator
        routes, store, successor = self.rotation_fixture()
        route = routes.active(agent_id="gpt2")
        # Replace the registered GPT2 fixture page with a dynamic editor.
        target = type(successor)(route.direct_url)
        self.context.pages[2] = target
        text = {"value": "", "sent": 0, "grant": None}
        task = store.assign(MessagePrincipal("owner","project","gpt1",frozenset({"gpt2"})),
                            recipient_id="gpt2",body="synthetic",request_id="dispatch-runtime-01")["task_id"]
        class Editor(FakeLocator):
            def fill(self, value, timeout=None):
                text["value"] = value
        class Send(FakeLocator):
            def click(self, timeout=None):
                text["sent"] += 1
                import re
                token = re.search(r"capability ([A-Za-z0-9_-]{43})",text["value"]).group(1)
                self_test.assertEqual(store.read_task(task,token)["agent_id"],"gpt2")
                store.submit_result(task,token,kind="result",body="verified")
                text["value"] = ""
        class Body(FakeLocator):
            def aria_snapshot(self,timeout=None):
                return '- textbox "Ask ChatGPT":\n  - paragraph'+(
                    ": "+text["value"]+'\n- button "Send"' if text["value"] else "")
        # The residual draft inspection reads the composer of the ordinary
        # chat; the empty composer is the normal case.
        def evaluate(_expression):
            return {"editor_count": 1, "draft_starts_with_prefix": False,
                    "draft_has_middle": False, "draft_ends_with_tail": False,
                    "draft_task_id": None, "draft_length": 0,
                    "generating": False, "transcript_has_task_id": False,
                    "transcript_scanned": 0, "transcript_editor_only": False,
                    "origin_valid": True}
        target.evaluate = evaluate
        self_test = self
        original_locator = target.locator
        target.locator = lambda selector: Body() if selector=="body" else original_locator(selector)
        target.get_by_role = lambda role,name,exact: Editor() if role=="textbox" else Send()
        result = json.loads(await self.runtime.dispatch_capability_task(
            task,"gpt2",1,"dispatch_runtime_01",allowed_agents=frozenset({"gpt1","gpt2"})))
        self.assertEqual(result["status"],"RESULT_RECORDED")
        self.assertEqual(text["sent"],1)
        self.assertEqual(store.collect_result(task)["body"],"verified")
        again = json.loads(await self.runtime.dispatch_capability_task(
            task,"gpt2",1,"dispatch_runtime_02",allowed_agents=frozenset({"gpt1","gpt2"})))
        self.assertEqual(again["status"],"RESULT_RECORDED")
        self.assertEqual(text["sent"],1)
        self.assertNotIn("capability ",json.dumps(result))
        self.assertEqual(len(self.context.pages),4)

    async def test_admission_idempotency_and_fixed_scope(self):
        first = self.start()
        self.assertEqual(first["status"], "RUNNING")
        self.assertEqual(self.start()["task_id"], first["task_id"])
        with self.assertRaises(BrowserHold):
            self.start("request_0002")
        self.assertEqual(len(self.runtime.inbox._by_id), 1)
        record = self.runtime.inbox._by_id[first["task_id"]]
        self.assertEqual((record.owner_id,record.project_id), ("owner","project"))
        self.assertIsNone(self.runtime.bridge._tools)  # lazy CDP

    async def test_exclusive_writer_and_restart_never_extends_grants(self):
        first = self.start()
        with self.assertRaises(StorageUnavailable):
            SQLiteTaskStore(self.root/"db"/"tasks.sqlite")
        await self.runtime.aclose()
        self.runtime, self.context = fixture(self.root)
        status = self.runtime.status()
        self.assertEqual(status["status"], "HOLD")
        self.assertEqual(status["expires_at"], first["expires_at"])
        self.assertEqual(status["task_id"], first["task_id"])
        self.assertEqual(self.start()["status"], "HOLD")
        await self.runtime.end()
        self.assertEqual(self.start("request_0002")["status"], "RUNNING")

    async def test_journal_crash_window_is_sticky_and_deduplicated(self):
        task_id = self.start()["task_id"]
        self.runtime._begin_command(task_id,"operation_1","browser_click",{"name":"Open"})
        await self.runtime.aclose()
        self.runtime, self.context = fixture(self.root)
        self.assertEqual(self.runtime.status()["unknown_operations"],1)
        with self.assertRaisesRegex(BrowserHold,"BROWSER_OUTCOME_UNCERTAIN"):
            self.runtime._begin_command(task_id,"operation_1","browser_click",{"name":"Open"})
        with self.assertRaisesRegex(BrowserHold,"OPERATION_ID_CONFLICT"):
            self.runtime._begin_command(task_id,"operation_1","browser_click",{"name":"Other"})
        self.assertFalse(self.context.pages[0].is_closed())

    async def test_sigkill_after_journal_commit_survives_cold_restart(self):
        await self.runtime.aclose()
        script = """import os,signal,sys
from pathlib import Path
from tests.test_browser_runtime import fixture
runtime,_=fixture(Path(sys.argv[1]))
task=runtime.start('request_kill','Crash test','No browser side effect')['task_id']
runtime._begin_command(task,'operation_kill','browser_click',{'name':'Open'})
os.kill(os.getpid(),signal.SIGKILL)
"""
        result = subprocess.run([sys.executable,"-c",script,str(self.root)],
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, -9, result.stderr.decode())
        self.runtime, self.context = fixture(self.root)
        self.assertEqual(self.runtime.status()["status"],"HOLD")
        self.assertEqual(self.runtime.status()["unknown_operations"],1)
        self.assertIsNone(self.runtime.bridge._tools)

    async def test_expired_grants_and_authority_drift_hold(self):
        first = self.start()
        with patch("ai_agent_engine.browser_runtime.time.time",
                   return_value=first["expires_at"]+1):
            self.assertEqual(self.runtime.status()["status"],"HOLD")
        self.runtime.authority = "changed"
        self.assertEqual(self.runtime.status()["status"],"HOLD")

    async def test_mid_admission_failure_is_recoverable_hold(self):
        with patch.object(self.runtime.inbox,"claim_task",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.start()
        self.assertEqual(self.runtime.status()["status"], "HOLD")
        await self.runtime.end()
        self.assertEqual(self.start("request_0002")["status"], "RUNNING")


@unittest.skipUnless(LINUX and Client is not None, "optional MCP v2 on Linux")
class RuntimeProtocolTests(RuntimeTests):
    # The parent lifecycle tests are intentionally inherited under real MCP too.
    def protocol_checkpoint(self, routes, caps, contexts):
        from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
        from ai_agent_engine.chatgpt_web_send_host import SendOnlyHost
        from ai_agent_engine.chatgpt_web_send_recovery import SendRecovery
        from ai_agent_engine.chatgpt_web_send_checkpoint import SendCheckpointStore
        peers = {"gpt1":frozenset({"gpt2"}),"gpt2":frozenset({"gpt1"})}
        principals = {a:MessagePrincipal("owner","project",a,p)
                      for a,p in peers.items()}
        checkpoints = SendCheckpointStore(SendRecovery(
            SendOnlyHost(AgentMessageBus(caps._db,caps._lock,owner_id="owner",
                                        project_id="project"),routes,principals,lambda _: None)))
        cp = checkpoints.capture(principals["gpt1"],
            instructions="Continue approved work",source_sha256="a"*64,
            summary="Synthetic handoff",task_context=contexts)
        server = create_owner_runtime_mcp(self.runtime,agent_peers=peers,
                                          task_capability_store=caps)
        return cp, server

    async def test_protocol_rotation_uses_trusted_checkpoint_and_keeps_task(self):
        await self._protocol_rotation_continuation(revoked=False)

    async def test_protocol_rotation_continues_revoked_manual_grant(self):
        await self._protocol_rotation_continuation(revoked=True)

    async def test_protocol_rotation_rejects_changed_revoked_grant(self):
        await self._protocol_rotation_continuation(revoked=True, changed=True)

    async def test_protocol_rotation_captures_handoff_without_precreated_checkpoint(self):
        await self._protocol_rotation_continuation(revoked=True, capture=True)

    async def test_protocol_rotation_uses_agent_handoff_receipt(self):
        await self._protocol_rotation_continuation(revoked=True, capture=True, agent_receipt=True)

    async def test_protocol_rotation_excludes_expired_assignments_but_preserves_history(self):
        await self._protocol_rotation_continuation(revoked=True, capture=True,
                                                   agent_receipt=True, expired_history=True)

    async def _protocol_rotation_continuation(self, *, revoked, changed=False, capture=False,
                                              agent_receipt=False, expired_history=False):
        from ai_agent_engine.agent_message_bus import MessagePrincipal
        routes,caps,successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        sender = MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        mid = caps.assign(sender,recipient_id="gpt1",body="Add 5 to subtotal",
                          request_id="mcp_checkpoint_task_01")["task_id"]
        other = caps.assign(sender,recipient_id="gpt1",body="Other work",
                            request_id="mcp_checkpoint_other_01")["task_id"]
        prior = None
        if revoked:
            prior = caps.issue(mid, agent_id="gpt1", expected_generation=0)
            caps.revoke(mid, expected_generation=prior.generation)
        contexts = {mid:"17",other:"Unrelated checkpoint context"}
        expired = None
        if expired_history:
            # A real expired assignment, issued but not completed. No sleep,
            # no mutation of durable timestamps after issuance.
            clock = caps._clock
            try:
                caps._clock = lambda: clock()-120
                expired = caps.assign(sender,recipient_id="gpt1",body="Old work",
                    request_id="mcp_checkpoint_expired_01",ttl_seconds=60)["task_id"]
                caps.issue(expired,agent_id="gpt1",expected_generation=0,ttl_seconds=1)
            finally:
                caps._clock = clock
            expired_history_rows = (caps._assignment(expired),caps._row(expired))
        if capture:
            cp = None
            server = create_owner_runtime_mcp(self.runtime,
                agent_peers={"gpt1":frozenset({"gpt2"}),"gpt2":frozenset({"gpt1"})},
                task_capability_store=caps)
        else:
            cp,server = self.protocol_checkpoint(routes,caps,contexts)
        async with Client(server) as client:
            if agent_receipt:
                from ai_agent_engine.task_capability_mcp import create_task_capability_mcp
                handoff_task = caps.assign(sender,recipient_id="gpt1",
                    body="Report working context for handoff, not final result of original task",
                    request_id="mcp_checkpoint_handoff_01")["task_id"]
                grant = caps.issue(handoff_task,agent_id="gpt1",expected_generation=0)
                async with Client(create_task_capability_mcp(caps)) as predecessor:
                    read = await predecessor.call_tool("task_read",
                        {"task_id":handoff_task,"capability":grant.token})
                    self.assertFalse(read.is_error)
                    saved = await predecessor.call_tool("task_submit",
                        {"task_id":handoff_task,"capability":grant.token,"kind":"result",
                         "body":json.dumps({"instructions":"Continue approved work",
                            "summary":"Synthetic handoff","task_context":contexts,
                            "route_revision":1})})
                    self.assertFalse(saved.is_error)
                collected = await client.call_tool("task_collect",{"task_id":handoff_task})
                self.assertFalse(collected.is_error)
                handoff_digest = json.loads(collected.content[0].text)["result_digest"]
            selected = await client.call_tool("browser_select_tab",
                {"tab_id":"tab-4","operation_id":"select_cp_protocol_01"})
            self.assertFalse(selected.is_error)
            args = {"agent_id":"gpt1","expected_revision":1,
                    "successor_url":successor.url,"operation_id":"rotate_cp_protocol_01",
                    "source_sha256":"a"*64}
            if agent_receipt:
                args["handoff"] = {"receipt_task_id":handoff_task}
                args["source_sha256"] = handoff_digest
                denied = await client.call_tool("browser_rotate_registered_chat",
                    dict(args,source_sha256="0"*64,operation_id="rotate_cp_wrong_digest_01"))
                self.assertTrue(denied.is_error)
                self.assertIn("HANDOFF_RECEIPT_DENIED",denied.content[0].text)
                self.assertEqual(routes.active(agent_id="gpt1"),old)
            elif capture:
                args["handoff"] = {"instructions":"Continue approved work",
                    "summary":"Synthetic handoff","task_context":contexts}
            else:
                args["checkpoint_id"] = cp.checkpoint_id
            result = await client.call_tool("browser_rotate_registered_chat",args)
            self.assertFalse(result.is_error,str(result))
            receipt = json.loads(result.content[0].text)
            self.assertEqual(receipt["revision"],2)
            checkpoint_id = receipt["checkpoint_id"] if capture else cp.checkpoint_id
            self.assertRegex(checkpoint_id,r"^cp_[0-9a-f]{64}$")
            self.assertEqual(routes.history(agent_id="gpt1")[0],old)
            replay = await client.call_tool("browser_rotate_registered_chat",args)
            self.assertFalse(replay.is_error,str(replay))
            self.assertIn("ALREADY_RECORDED",replay.content[0].text)
            self.assertEqual(len(routes.history(agent_id="gpt1")),2)
            # Exercise the existing owner dispatch and real worker SDK rather
            # than issuing a grant and submitting directly against SQLite.
            # All browser content and capabilities here are disposable fixtures.
            from tests.test_browser_operator import FakeLocator
            from ai_agent_engine.task_capability_mcp import create_task_capability_mcp
            import re
            editor = {"draft": "", "sent": []}

            class Editor(FakeLocator):
                def fill(self, value, timeout=None):
                    editor["draft"] = value

            class Send(FakeLocator):
                def click(self, timeout=None):
                    editor["sent"].append(editor["draft"])
                    editor["draft"] = ""

            class Body(FakeLocator):
                def aria_snapshot(self, timeout=None):
                    return '- textbox "Ask ChatGPT":\n  - paragraph'+(
                        ": "+editor["draft"]+'\n- button "Send"' if editor["draft"] else "")

            successor.evaluate = lambda _: {
                "editor_count": 1, "draft_starts_with_prefix": False,
                "draft_has_middle": False, "draft_ends_with_tail": False,
                "draft_task_id": None, "draft_length": 0,
                "generating": False, "transcript_has_task_id": False,
                "transcript_scanned": 0, "transcript_editor_only": False,
                "origin_valid": True}
            original_locator = successor.locator
            successor.locator = lambda selector: (Body() if selector == "body"
                                                  else original_locator(selector))
            successor.get_by_role = lambda role,name,exact: Editor() if role == "textbox" else Send()
            dispatch_args = {"task_id":mid,"recipient_id":"gpt1",
                             "expected_revision":2,"operation_id":"dispatch_cp_protocol_01"}
            if changed:
                newer = caps.issue(mid, agent_id="gpt1", expected_generation=prior.generation)
                caps.revoke(mid, expected_generation=newer.generation)
            dispatched = await client.call_tool("browser_dispatch_capability_task",dispatch_args)
            if changed:
                self.assertTrue(dispatched.is_error)
                self.assertEqual(editor["sent"],[])
                self.assertEqual(caps._row(mid)[2],2)
                self.assertTrue(caps._row(mid)[5])
                return
            self.assertFalse(dispatched.is_error)
            self.assertEqual(json.loads(dispatched.content[0].text)["status"],"SUBMITTED")
            self.assertEqual(json.loads(dispatched.content[0].text)["generation"],
                             2 if revoked else 1)
            self.assertEqual(len(editor["sent"]),1)
            self.assertIn(mid,editor["sent"][0])
            token = re.search(r"capability ([A-Za-z0-9_-]{43})",editor["sent"][0]).group(1)
            self.assertNotIn(token,dispatched.content[0].text)
            worker_args = {"task_id":mid,"capability":token}
            async with Client(create_task_capability_mcp(caps)) as worker:
                if prior is not None:
                    stale = await worker.call_tool("task_read",
                        {"task_id":mid,"capability":prior.token})
                    self.assertTrue(stale.is_error)
                read = await worker.call_tool("task_read",worker_args)
                self.assertFalse(read.is_error)
                task = json.loads(read.content[0].text)
                self.assertEqual((task["task_id"],task["agent_id"],task["correlation_id"],task["body"]),
                                 (mid,"gpt1",mid,"Add 5 to subtotal"))
                self.assertEqual(task["continuation"],{
                    "checkpoint_id":checkpoint_id,
                    "route_revision":2,"approved_context":"17"})
                self.assertNotIn("Unrelated checkpoint context",read.content[0].text)
                answer = str(int(task["continuation"]["approved_context"])+5)
                self.assertFalse((await worker.call_tool("task_submit",
                    dict(worker_args,kind="result",body=answer))).is_error)
            collected = await client.call_tool("task_collect",{"task_id":mid})
            self.assertFalse(collected.is_error)
            receipt = json.loads(collected.content[0].text)["result"]
            self.assertEqual((receipt["agent_id"],receipt["correlation_id"],receipt["body"]),
                             ("gpt1",mid,"22"))
            again = await client.call_tool("browser_dispatch_capability_task",
                dict(dispatch_args,operation_id="dispatch_cp_protocol_02"))
            self.assertFalse(again.is_error)
            self.assertEqual(json.loads(again.content[0].text)["status"],"RESULT_RECORDED")
            self.assertEqual(len(editor["sent"]),1)
            self.assertEqual(len(routes.history(agent_id="gpt1")),2)
            if expired is not None:
                self.assertEqual((caps._assignment(expired),caps._row(expired)),
                                 expired_history_rows)

    async def test_protocol_rotation_rejects_stale_checkpoint_without_route_change(self):
        from ai_agent_engine.agent_message_bus import MessagePrincipal
        routes,caps,successor = self.rotation_fixture()
        old = routes.active(agent_id="gpt1")
        cp,server = self.protocol_checkpoint(routes,caps,{})
        sender = MessagePrincipal("owner","project","gpt2",frozenset({"gpt1"}))
        caps.assign(sender,recipient_id="gpt1",body="new synthetic task",
                    request_id="mcp_checkpoint_task_02")
        async with Client(server) as client:
            selected = await client.call_tool("browser_select_tab",
                {"tab_id":"tab-4","operation_id":"select_cp_protocol_02"})
            self.assertFalse(selected.is_error)
            result = await client.call_tool("browser_rotate_registered_chat",
                {"agent_id":"gpt1","expected_revision":1,
                 "successor_url":successor.url,"operation_id":"rotate_cp_protocol_02",
                 "checkpoint_id":cp.checkpoint_id,"source_sha256":"a"*64})
            self.assertTrue(result.is_error)
            self.assertIn("CHECKPOINT_STALE",result.content[0].text)
            self.assertEqual(self.runtime.status()["status"],"RUNNING")
            self.assertEqual(routes.active(agent_id="gpt1"),old)

    async def test_protocol_tasks_real_grants_image_dedupe_and_original_safety(self):
        server = create_owner_runtime_mcp(self.runtime)
        async with Client(server) as client:
            tools = await client.list_tools()
            self.assertEqual(len(tools.tools),27)
            self.assertTrue((await client.call_tool("browser_tabs")).is_error)
            result = await client.call_tool("browser_task_start",{
                "request_id":"request_0001","title":"MCP task","prompt":"Inspect permitted pages"})
            self.assertFalse(result.is_error, str(result))
            result = await client.call_tool("browser_open_tab",{
                "url":"https://example.com/project/new","operation_id":"operation_1"})
            self.assertFalse(result.is_error, str(result))
            self.assertEqual(len(self.context.pages),2)
            replay = await client.call_tool("browser_open_tab",{
                "url":"https://example.com/project/new","operation_id":"operation_1"})
            self.assertFalse(replay.is_error)
            self.assertIn("ALREADY_RECORDED",str(replay))
            self.assertEqual(len(self.context.pages),2)
            clicked = await client.call_tool("browser_click",{
                "role":"button","name":"Open","operation_id":"text_click_1"})
            self.assertFalse(clicked.is_error, str(clicked))
            self.assertEqual(self.context.pages[1]._locator.actions,[("click",)])
            shot = await client.call_tool("browser_observe")
            self.assertFalse(shot.is_error)
            self.assertTrue(any(x.type=="image" for x in shot.content))
            click = await client.call_tool("browser_visual_click",{
                "x":10,"y":20,"operation_id":"operation_2"})
            self.assertFalse(click.is_error)
            self.assertEqual(self.context.pages[1].mouse.actions,[("click",10,20)])
            audit = self.runtime.bridge._tools._gate.audit_history(
                self.runtime.status()["task_id"],self.runtime.scope)
            self.assertTrue(audit)
            ended = await client.call_tool("browser_task_end")
            self.assertFalse(ended.is_error)
            self.assertFalse(self.context.pages[0].is_closed())

    async def test_unknown_effect_blocks_fresh_ids_and_concurrent_calls(self):
        self.start()
        entered = asyncio.Event()
        release = asyncio.Event()
        async def uncertain(command,**values):
            entered.set()
            await release.wait()
            raise BrowserHold("ACTION_UNCERTAIN")
        with patch.object(self.runtime.bridge,"invoke",side_effect=uncertain):
            task = asyncio.create_task(self.runtime.invoke(
                "browser_click",operation_id="operation_1",role="button",name="Open"))
            await entered.wait()
            with self.assertRaisesRegex(BrowserHold,"BROWSER_BUSY"):
                await self.runtime.invoke("browser_click",operation_id="operation_2")
            release.set()
            with self.assertRaisesRegex(BrowserHold,"ACTION_UNCERTAIN"):
                await task
        self.assertEqual(self.runtime.status()["status"],"HOLD")
        with self.assertRaisesRegex(BrowserHold,"BROWSER_TASK_HOLD"):
            await self.runtime.invoke("browser_click",operation_id="operation_3")

    async def test_finish_requires_fresh_page_proof_and_survives_restart(self):
        task_id=self.start()["task_id"]
        await self.runtime.invoke("browser_open_tab",url="https://example.com/project/new",
                                  operation_id="operation_1")
        with self.assertRaisesRegex(BrowserHold,"RESULT_NOT_VERIFIED"):
            await self.runtime.finish("missing result","unverified claim")
        self.assertEqual(self.runtime.status()["status"],"RUNNING")
        result=await self.runtime.finish("Open","Verified observed control")
        self.assertEqual(result["task_state"],"succeeded")
        self.assertEqual(result["verification"],"EXACT_PAGE_TEXT")
        await self.runtime.aclose()
        self.runtime,self.context=fixture(self.root)
        self.assertEqual(self.runtime.status()["status"],"IDLE")
        self.assertEqual(self.runtime.result(task_id),result)
        with self.assertRaises(Exception):
            self.runtime.result("task_"+"f"*32)

    async def test_bearer_blocks_missing_wrong_duplicate_before_dispatch(self):
        seen=[]
        async def app(scope,receive,send):
            seen.append(scope)
        wrapper=OwnerBearerASGI(app,"test-token-with-at-least-forty-three-characters")
        for headers in ([],[(b"authorization",b"Bearer wrong")],
                        [(b"authorization",wrapper.expected)]*2):
            messages=[]
            async def send(message):
                messages.append(message)
            async def receive():
                return {"type":"http.request","body":b""}
            await wrapper({"type":"http","headers":headers},receive,send)
            self.assertEqual(messages[0]["status"],401)
        self.assertFalse(seen)
        await wrapper({"type":"http","headers":[(b"authorization",wrapper.expected)]},
                      receive,send)
        self.assertEqual(len(seen),1)
