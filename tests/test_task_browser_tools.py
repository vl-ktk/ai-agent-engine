"""Offline agent → scoped browser → SQLite grants → fake Chrome tests."""

from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest

from ai_agent_engine.browser_operator import BrowserHold, BrowserOperator, BrowserPolicy
from ai_agent_engine.browser_visual_agent import BrowserVisualAgent, VisualDecision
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

    def test_actual_png_is_passed_to_visual_planner_then_clicked_once(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        observations = []

        def plan(frame):
            observations.append(frame)
            if len(observations) == 1:
                self.assertIsNone(frame.png)  # No tab implicitly selected.
                return VisualDecision("browser_open_tab", {
                    "url": "https://example.com/project-a/new"})
            if len(observations) == 2:
                self.assertTrue(frame.png.startswith(b"\x89PNG"))
                self.assertEqual(frame.untrusted_accessibility, "- button 'Open'")
                self.assertEqual(len(frame.sha256), 64)
                return VisualDecision("browser_visual_click", {"x": 120, "y": 80})
            return VisualDecision(final_text="Attempted one synthetic click")

        with self.session(gate) as tools:
            result = BrowserVisualAgent(tools, plan, max_turns=4).run()
            self.assertEqual(result.status, "REPORTED_NOT_ACKNOWLEDGED")
            self.assertEqual(result.actions, 2)
            self.assertEqual(len(observations), 3)
            self.assertEqual(self.pages.pages[-1].mouse.actions, [("click", 120, 80)])
            self.assertEqual(self.inbox.state(self.task_id, self.scope), TaskState.RUNNING)
            self.assertEqual([e.action for e in gate.audit_history(
                self.task_id, self.scope)], [
                    ProtectedAction.EXECUTE_TOOL,
                    ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL,
                    ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL,
                    ProtectedAction.EXTERNAL_REQUEST,
            ])

    def test_visual_planner_cannot_supply_screenshot_token_or_unsafe_type(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            tools.visual_action(tools.visual_observe(), "browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            for action in (
                {"x": 12, "y": 9, "screenshot_id": "forged"},
                {"x": True, "y": 9},
                {"x": 5, "y": "9"},
            ):
                with self.subTest(action=action):
                    frame = tools.visual_observe()
                    with self.assertRaises(BrowserHold) as cm:
                        tools.visual_action(frame, "browser_visual_click", action)
                    self.assertEqual(cm.exception.code, "INVALID_VISUAL_ACTION")
            self.assertEqual(self.pages.pages[-1].mouse.actions, [])

    def test_old_frame_cannot_authorize_later_click(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            first = tools.visual_observe()
            second = tools.visual_observe()
            self.assertIsNot(first, second)
            with self.assertRaises(BrowserHold) as cm:
                tools.visual_action(first, "browser_open_tab", {
                    "url": "https://example.com/project-a/new"})
            self.assertEqual(cm.exception.code, "STALE_VISUAL_FRAME")
            tools.visual_action(second, "browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertEqual(len(self.pages.pages), 2)

    def test_visual_read_and_action_require_grants(self):
        no_read = self.permission_gate(ProtectedAction.EXTERNAL_REQUEST)
        with self.session(no_read) as tools:
            with self.assertRaises(Exception):
                tools.visual_observe()
        no_external = self.permission_gate(ProtectedAction.EXECUTE_TOOL)
        with self.session(no_external) as tools:
            frame = tools.visual_observe()
            with self.assertRaises(BrowserHold):
                tools.visual_action(frame, "browser_open_tab", {
                    "url": "https://example.com/project-a/new"})
        self.assertEqual(len(self.pages.pages), 1)

    def test_visual_agent_invalid_final_planner_crash_and_turn_limit(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            with self.assertRaises(BrowserHold) as cm:
                BrowserVisualAgent(tools, lambda _: VisualDecision(
                    tool="browser_tabs", final_text="invented ACK")).run()
            self.assertEqual(cm.exception.code, "INVALID_VISUAL_DECISION")
            with self.assertRaises(BrowserHold) as cm:
                BrowserVisualAgent(tools, lambda _: 42).run()
            self.assertEqual(cm.exception.code, "INVALID_VISUAL_DECISION")
            with self.assertRaises(BrowserHold) as cm:
                BrowserVisualAgent(tools, lambda _: 1 / 0).run()
            self.assertEqual(cm.exception.code, "VISUAL_PLANNER_FAILED")
            with self.assertRaises(BrowserHold) as cm:
                BrowserVisualAgent(tools, lambda _: VisualDecision(
                    "browser_tabs"), max_turns=2).run()
            self.assertEqual(cm.exception.code, "VISUAL_STEP_LIMIT")

    def test_model_cannot_act_after_task_terminal_during_vision_planning(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)

        def plan(_frame):
            self.inbox.transition_state(self.task_id, TaskState.FAILED,
                                        self.scope, actor_id="worker-a")
            return VisualDecision("browser_open_tab", {
                "url": "https://example.com/project-a/new"})

        with self.session(gate) as tools:
            with self.assertRaises(BrowserHold) as cm:
                BrowserVisualAgent(tools, plan).run()
            self.assertEqual(cm.exception.code, "TASK_NOT_RUNNING")
        self.assertEqual(len(self.pages.pages), 1)

    def test_dynamic_screenshot_prevents_stale_coordinate_click(self):
        gate = self.permission_gate(ProtectedAction.EXECUTE_TOOL,
                                    ProtectedAction.EXTERNAL_REQUEST)
        with self.session(gate) as tools:
            tools.visual_action(tools.visual_observe(), "browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            page = self.pages.pages[-1]
            original_screenshot = page.screenshot
            counts = []

            def changing(**kwargs):
                counts.append(1)
                return original_screenshot(**kwargs) + bytes([len(counts)])

            page.screenshot = changing
            frame = tools.visual_observe()
            with self.assertRaises(BrowserHold) as cm:
                tools.visual_action(frame, "browser_visual_click", {"x": 5, "y": 7})
            self.assertEqual(cm.exception.code, "STALE_VISUAL_TARGET")
            self.assertEqual(page.mouse.actions, [])


if __name__ == "__main__":
    unittest.main()
