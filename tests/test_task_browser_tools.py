"""Offline agent → scoped browser → SQLite grants → fake Chrome tests."""

from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest

from ai_agent_engine.browser_operator import BrowserHold, BrowserOperator, BrowserPolicy
from ai_agent_engine.core import Action, Agent, ModelTurn
from ai_agent_engine.task_api import OwnerScope, TaskInbox, parse_submission
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_browser_tools import scoped_task_browser_tools
from ai_agent_engine.task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from ai_agent_engine.task_state import TaskState
from ai_agent_engine.task_storage import SQLiteTaskStore
from tests.test_browser_operator import FakeContext, FakePage


class FakeBrowserModel:
    def __init__(self):
        self.calls = 0

    def complete(self, history, allowed_tools):
        self.calls += 1
        if self.calls == 1:
            assert "browser_open_tab" in allowed_tools
            return ModelTurn(action=Action(
                "browser_open_tab", {"url": "https://example.com/project-a"}))
        if self.calls == 2:
            return ModelTurn(action=Action("browser_snapshot", {}))
        return ModelTurn(final_text="Browser steps observed; task ACK not asserted")


class TaskBrowserIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ae-web18-tasktools-")
        root = Path(self.temp.name)
        self.workspace = root / "tasks"
        self.workspace.mkdir(mode=0o700)
        (self.workspace / "slot-a").mkdir(mode=0o700)
        self.browser_dir = root / "profiles"
        self.browser_dir.mkdir(mode=0o700)
        (self.browser_dir / "chrome-a").mkdir(mode=0o700)
        self.browser_lock = WorkspaceRoot(self.browser_dir)
        self.scope = OwnerScope("owner-a", frozenset({"project-a"}))
        self.inbox = TaskInbox(store=SQLiteTaskStore(root / "task.sqlite"),
                               workspace_root=WorkspaceRoot(self.workspace))
        task = parse_submission(json.dumps({
            "project_id": "project-a", "title": "Test real browser tool bridge",
            "prompt": "Only synthetic action proof",
        }).encode())
        self.task_id = self.inbox.accept(task, self.scope).task_id
        self.inbox.claim_task(self.task_id, "worker-a", "slot-a", self.scope)
        self.inbox.transition_state(self.task_id, TaskState.RUNNING, self.scope,
                                    actor_id="worker-a")
        self.policy = BrowserPolicy(("example.com",), allowed_url_prefixes=(
            "https://example.com/project-a",))
        self.pages = FakeContext(FakePage("https://example.com/project-a/old"))
        self.connect_count = 0

    def tearDown(self):
        self.inbox.close()
        self.temp.cleanup()

    def permission_gate(self, *actions):
        return TaskPermissionGate(self.inbox, grants=tuple(
            ActionGrant(self.task_id, "worker-a", action) for action in actions))

    @contextmanager
    def connect_fake(self, policy, **kwargs):
        self.connect_count += 1
        yield BrowserOperator(self.pages, policy, **kwargs)

    def session(self, gate, **overrides):
        params = {
            "task_id": self.task_id, "worker_id": "worker-a",
            "gate": gate, "policy": self.policy,
            "browser_lock_root": self.browser_lock,
            "browser_lock_name": "chrome-a", "connect": self.connect_fake,
        }
        params.update(overrides)
        return scoped_task_browser_tools(self.inbox, self.scope, **params)

    def test_model_drives_two_browser_tools_with_durable_grants(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            self.assertEqual(len(tools.allowed_tools()), 15)
            self.assertNotIn("browser_screenshot", tools.registry().allowed_names)
            model = FakeBrowserModel()
            answer = Agent(model=model, registry=tools.registry(), max_steps=4).run(
                "Read the example project page")
            self.assertEqual(answer.status, "done")
            self.assertEqual(model.calls, 3)
            self.assertEqual(answer.steps, 3)
            events = gate.audit_history(self.task_id, self.scope)
            self.assertEqual([event.action for event in events], [
                ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                ProtectedAction.EXECUTE_TOOL,
            ])
            self.assertTrue(all(event.allowed for event in events))
            self.assertEqual(self.inbox.state(self.task_id, self.scope),
                             TaskState.RUNNING)  # no invented TaskInbox ACK
        self.assertFalse(self.pages.pages[0].is_closed())

    def test_read_requires_execute_tool_grant(self):
        gate = self.permission_gate(ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            with self.assertRaises(Exception):
                tools.registry().granted_tool("browser_tabs").execute({})
        self.assertEqual(self.connect_count, 1)
        events = gate.audit_history(self.task_id, self.scope)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0].allowed)
        self.assertEqual(events[0].action, ProtectedAction.EXECUTE_TOOL)

    def test_write_requires_both_execute_and_external_request(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL)
        with self.session(gate) as tools:
            with self.assertRaises(Exception):
                tools.registry().granted_tool("browser_open_tab").execute({
                    "url": "https://example.com/project-a/new"})
        self.assertEqual(len(self.pages.pages), 1)
        events = gate.audit_history(self.task_id, self.scope)
        self.assertEqual([(event.action, event.allowed) for event in events], [
            (ProtectedAction.EXECUTE_TOOL, True),
            (ProtectedAction.EXTERNAL_REQUEST, False),
        ])

    def test_second_browser_worker_cannot_attach_same_profile(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL)
        with self.session(gate):
            with self.assertRaises(BrowserHold) as cm:
                with self.session(gate):
                    pass
            self.assertEqual(cm.exception.code, "BROWSER_BUSY")
        self.assertEqual(self.connect_count, 1)
        # The lease is released when the first session exits.
        with self.session(gate):
            pass
        self.assertEqual(self.connect_count, 2)

    def test_missing_project_url_scope_or_wrong_worker_fails_before_connect(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL)
        broad = BrowserPolicy(("example.com",))
        with self.assertRaises(BrowserHold) as cm:
            with self.session(gate, policy=broad):
                pass
        self.assertEqual(cm.exception.code, "UNTRUSTED_TASK_SESSION")
        with self.assertRaises(BrowserHold):
            with self.session(gate, worker_id="other-worker"):
                pass
        self.assertEqual(self.connect_count, 0)

    def test_ended_task_rejects_new_tools_even_with_old_grants(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL)
        with self.session(gate) as tools:
            self.assertIn("browser_tabs", tools.registry().allowed_names)
            self.inbox.transition_state(self.task_id, TaskState.FAILED, self.scope,
                                        actor_id="worker-a")
            with self.assertRaises(BrowserHold) as cm:
                tools.registry().granted_tool("browser_tabs").execute({})
            self.assertEqual(cm.exception.code, "TASK_NOT_RUNNING")

    def test_text_tool_integer_bool_schema_is_exact(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            tool = tools.registry().granted_tool("browser_wait")
            for raw in ("1.5", "1e3", "-0", "00", "900000", "True"):
                with self.subTest(raw=raw), self.assertRaises(BrowserHold):
                    tool.execute({"milliseconds": raw})
            # Even well-typed browser tools still demand a selected tab.
            with self.assertRaises(BrowserHold) as cm:
                tool.execute({"milliseconds": "10"})
            self.assertEqual(cm.exception.code, "NO_SELECTED_TAB")


if __name__ == "__main__":
    unittest.main()
