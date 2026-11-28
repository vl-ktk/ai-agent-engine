"""WEB-18: scoped browser tools for the existing text Agent/TaskInbox.

Source-only integration. A real browser may only be attached by trusted
server code for one RUNNING, assigned task, while holding a private profile
lock. This never submits a ChatGPT message or acknowledges task completion.
"""

from __future__ import annotations

from contextlib import contextmanager
from base64 import b64decode
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Callable, Iterator, Mapping

from .browser_operator import (
    BrowserHold, BrowserOperator, BrowserPolicy, browser_tool_definitions,
    connect_existing_chrome, task_permission_browser_runner,
)
from .core import Tool, ToolRegistry
from .task_api import OwnerScope, TaskInbox
from .task_assignment import WorkspaceBusy, WorkspaceRoot, validate_worker
from .task_permissions import ProtectedAction, TaskPermissionGate
from .task_state import TaskState


# The current Agent tool protocol is string/text-only. Screenshots stay in the
# lower-level image-capable BrowserOperator API; exposing base64 as text to a
# normal LLM would not give it visual understanding and may leak huge data.
_TEXT_TOOLS = frozenset(
    spec["name"] for spec in browser_tool_definitions()
    if spec["name"] not in ("browser_screenshot", "browser_visual_click")
)
_INT_ARGUMENTS = frozenset({"dx", "dy", "milliseconds", "x", "y"})
_BOOL_ARGUMENTS = frozenset({"checked"})
_INT_FORMAT = re.compile(r"(?:0|-?[1-9][0-9]{0,5})\Z")


@dataclass(frozen=True, slots=True)
class VisualObservation:
    """One private, in-memory vision input; never stored in task audit/logs."""

    tabs: tuple[dict, ...]
    tab_id: str | None
    png: bytes | None
    screenshot_id: str | None
    sha256: str | None
    untrusted_accessibility: str | None
    accessibility_truncated: bool = False


_VISUAL_SPECS = {spec["name"]: spec["parameters"]["properties"]
                 for spec in browser_tool_definitions()
                 if spec["name"] != "browser_screenshot"}


class TaskBrowserTools:
    """A checked view of a browser for exactly one durable task assignment."""

    def __init__(self, browser: BrowserOperator, inbox: TaskInbox,
                 scope: OwnerScope, *, task_id: str, worker_id: str,
                 permission_gate: TaskPermissionGate) -> None:
        if (not isinstance(browser, BrowserOperator)
                or not isinstance(inbox, TaskInbox) or not inbox.durable
                or not isinstance(scope, OwnerScope)
                or not isinstance(permission_gate, TaskPermissionGate)
                or permission_gate.inbox is not inbox):
            raise BrowserHold("UNTRUSTED_TASK_SESSION")
        validate_worker(worker_id)
        assignment = inbox.get_assignment(task_id, scope)
        if assignment is None or assignment.worker_id != worker_id:
            raise BrowserHold("TASK_NOT_ASSIGNED")
        if inbox.state(task_id, scope) is not TaskState.RUNNING:
            raise BrowserHold("TASK_NOT_RUNNING")
        self._browser = browser
        self._inbox = inbox
        self._scope = scope
        self._task_id = task_id
        self._worker_id = worker_id
        self._gate = permission_gate
        self._assignment = assignment
        self._last_visual_observation: VisualObservation | None = None

    def _assert_running(self) -> None:
        if (self._inbox.state(self._task_id, self._scope) is not TaskState.RUNNING
                or self._inbox.get_assignment(self._task_id, self._scope)
                != self._assignment):
            raise BrowserHold("TASK_NOT_RUNNING")

    def _invoke(self, name: str, arguments: Mapping[str, str]) -> str:
        self._assert_running()
        if name not in _TEXT_TOOLS:
            raise BrowserHold("UNSUPPORTED_TEXT_TOOL")
        converted: dict[str, object] = {}
        for key, value in arguments.items():
            if key in _INT_ARGUMENTS:
                if not _INT_FORMAT.fullmatch(value):
                    raise BrowserHold("INVALID_TOOL_CALL")
                converted[key] = int(value)
            elif key in _BOOL_ARGUMENTS:
                if value not in ("true", "false"):
                    raise BrowserHold("INVALID_TOOL_CALL")
                converted[key] = value == "true"
            else:
                converted[key] = value

        def operation():
            # Every text tool, even an accessibility read, needs an exact
            # EXECUTE_TOOL grant. Mutations also pass the browser's nested
            # EXTERNAL_REQUEST gate around the true side effect.
            return self._browser.tool_call(name, converted)

        result = self._gate.run(self._task_id, self._scope,
                                actor_id=self._worker_id,
                                action=ProtectedAction.EXECUTE_TOOL,
                                operation=operation)
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        # Snapshots contain untrusted page data, never authoritative AI
        # instructions, provider receipts or TaskInbox completion ACK.
        if len(payload) > self._browser._policy.max_snapshot_chars + 1500:
            raise BrowserHold("TOOL_OUTPUT_TOO_LARGE")
        return payload

    def open_registered_url(self, url: str) -> str:
        """Internal bridge operation; not a model-supplied generic URL tool."""
        self._assert_running()
        result=self._gate.run(self._task_id,self._scope,actor_id=self._worker_id,
            action=ProtectedAction.EXECUTE_TOOL,
            operation=lambda: self._browser.open_registered_url(url))
        return json.dumps(result,ensure_ascii=False,separators=(",",":"))

    def rotate_registered_chat(self, agent_id: str, expected_revision: int,
                               successor_url: str, rotation_key: str, *,
                               checkpoint_id=None, source_sha256=None,
                               checkpoint_peers=None, handoff=None) -> str:
        """Owner-runtime-only binding of an explicitly selected existing chat."""
        from .chatgpt_web_route_capture import (
            PinnedProjectChat, observe_selected_successor,
        )
        from .chatgpt_web_route_host import (require_no_live_worker_grants,
                                             require_current_rotation_checkpoint)
        from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold

        self._assert_running()

        def operation():
            with self._inbox._lock:
                record = self._inbox._scoped_record(self._task_id, self._scope)
                db = self._inbox._store._db()
                owner_id, project_id = record.owner_id, record.project_id
                row = db.execute(
                    """SELECT chatgpt_project_id,conversation_id,revision
                       FROM ae_chatgpt_routes
                       WHERE owner_id=? AND project_id=? AND agent_id=?
                       ORDER BY revision DESC LIMIT 1""",
                    (owner_id, project_id, agent_id),
                ).fetchone()
                if row is None or row[2] != expected_revision:
                    raise BrowserHold("ROUTE_REVISION_CHANGED")
                pin = PinnedProjectChat(owner_id, project_id, agent_id,
                                        row[0], successor_url)
                try:
                    routes = ChatGPTProjectRouteRegistry(
                        db, self._inbox._lock, owner_id=owner_id,
                        project_id=project_id, chatgpt_project_id=row[0],
                        allowed_agents=frozenset({agent_id}),
                    )
                    require_no_live_worker_grants(db, owner_id, project_id,
                                                  agent_id)
                    _, page, host = self._browser._current()
                    if host != "chatgpt.com":
                        raise BrowserHold("SUCCESSOR_CHAT_UNVERIFIED")
                    observation = observe_selected_successor(
                        pin, page, self._browser._context.pages)
                    selected_checkpoint_id = checkpoint_id
                    if any(v is not None for v in
                           (checkpoint_id, source_sha256, checkpoint_peers, handoff)):
                        from .agent_message_binding import parse_host_agent_peers
                        from .agent_message_bus import AgentMessageBus, MessagePrincipal
                        from .chatgpt_web_send_host import SendOnlyHost
                        from .chatgpt_web_send_recovery import SendRecovery
                        from .chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
                        if (source_sha256 is None or checkpoint_peers is None
                                or (checkpoint_id is None) == (handoff is None)):
                            raise BrowserHold("CHECKPOINT_SCOPE_DENIED")
                        peers = parse_host_agent_peers(checkpoint_peers)
                        if agent_id not in peers:
                            raise BrowserHold("CHECKPOINT_SCOPE_DENIED")
                        principals = {a: MessagePrincipal(owner_id, project_id, a, p)
                                      for a, p in peers.items()}
                        checkpoint_routes = ChatGPTProjectRouteRegistry(
                            db, self._inbox._lock, owner_id=owner_id,
                            project_id=project_id, chatgpt_project_id=row[0],
                            allowed_agents=frozenset(principals))
                        bus = AgentMessageBus(db, self._inbox._lock,
                                              owner_id=owner_id, project_id=project_id)
                        def unavailable_send(_request):
                            raise BrowserHold("CHECKPOINT_SEND_UNAVAILABLE")
                        checkpoints = SendCheckpointStore(SendRecovery(
                            SendOnlyHost(bus, checkpoint_routes, principals, unavailable_send)))
                        if handoff is not None:
                            if type(handoff) is not dict:
                                raise BrowserHold("INVALID_TOOL_CALL")
                            if set(handoff) == {"receipt_task_id"}:
                                from .task_capabilities import TaskCapabilityStore, CapabilityDenied
                                from .task_correlated_return import result_digest
                                import hmac
                                try:
                                    store = TaskCapabilityStore(bus)
                                    receipt_id = handoff["receipt_task_id"]
                                    receipt = store.collect_result(receipt_id)
                                    assignment = store._assignment(receipt_id)
                                    if (receipt is None or assignment is None
                                            or receipt["agent_id"] != agent_id
                                            or receipt["kind"] != "result"
                                            or assignment[0] != agent_id
                                            or assignment[1] not in principals[agent_id].allowed_peers
                                            or not hmac.compare_digest(result_digest(receipt),source_sha256)):
                                        raise ValueError("handoff receipt")
                                    handoff_data = json.loads(receipt["body"])
                                    if (type(handoff_data) is not dict
                                            or set(handoff_data) != {"instructions","summary","task_context","route_revision"}
                                            or type(handoff_data["route_revision"]) is not int
                                            or handoff_data["route_revision"] != expected_revision):
                                        raise ValueError("handoff revision")
                                    approved_handoff = {k:handoff_data[k] for k in
                                        ("instructions","summary","task_context")}
                                except (CapabilityDenied, ValueError, TypeError, KeyError):
                                    raise BrowserHold("HANDOFF_RECEIPT_DENIED") from None
                            elif set(handoff) == {"instructions","summary","task_context"}:
                                approved_handoff = handoff
                            else:
                                raise BrowserHold("INVALID_TOOL_CALL")
                            try:
                                selected_checkpoint_id = checkpoints.capture(
                                    principals[agent_id], source_sha256=source_sha256,
                                    **approved_handoff).checkpoint_id
                            except CheckpointHold as exc:
                                raise BrowserHold(str(exc)) from None
                        require_current_rotation_checkpoint(
                            db, self._inbox._lock, pin, routes.active(agent_id=agent_id),
                            expected_conversation_id=row[1], expected_revision=expected_revision,
                            checkpoints=checkpoints, principal=principals[agent_id],
                            checkpoint_id=selected_checkpoint_id, source_sha256=source_sha256)
                        from .chatgpt_web_send_rotation import SendChatRotation, RotationHold
                        try:
                            route = SendChatRotation(checkpoints).bind_verified_successor(
                                principals[agent_id], selected_checkpoint_id,
                                source_sha256=source_sha256, observation=observation,
                                rotation_key=rotation_key)
                        except RotationHold as exc:
                            raise BrowserHold(str(exc)) from None
                    else:
                        route = routes.rotate(
                            agent_id=agent_id, observation=observation,
                            expected_conversation_id=row[1],
                            expected_revision=expected_revision,
                            rotation_key=rotation_key,
                        )
                except ChatRouteHold as exc:
                    raise BrowserHold(str(exc)) from None
                result = {"status": "ROTATED", "agent_id": route.agent_id,
                          "revision": route.revision}
                if handoff is not None:
                    result["checkpoint_id"] = selected_checkpoint_id
                return result
        result = self._gate.run(self._task_id, self._scope,
                                actor_id=self._worker_id,
                                action=ProtectedAction.EXECUTE_TOOL,
                                operation=operation)
        return json.dumps(result, separators=(",", ":"))

    def dispatch_capability_task(self, task_id: str, recipient_id: str,
                                 expected_revision: int) -> str:
        """Trusted host-only composition within the already-running owner task."""
        from dataclasses import asdict
        from .agent_message_bus import AgentMessageBus
        from .task_capabilities import TaskCapabilityStore, CapabilityDenied
        from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold
        from .task_capability_dispatch import CapabilityDispatcher, DispatchApproval, DispatchHold
        from .task_capability_browser_port import LeasedCapabilityPort

        self._assert_running()

        def operation():
            with self._inbox._lock:
                record = self._inbox._scoped_record(self._task_id,self._scope)
                db = self._inbox._store._db()
                owner, project = record.owner_id, record.project_id
                row = db.execute("""SELECT chatgpt_project_id FROM ae_chatgpt_routes
                    WHERE owner_id=? AND project_id=? AND agent_id=?
                    ORDER BY revision DESC LIMIT 1""",
                    (owner,project,recipient_id)).fetchone()
                if row is None:
                    raise BrowserHold("REGISTERED_ROUTE_UNAVAILABLE")
                routes = ChatGPTProjectRouteRegistry(db,self._inbox._lock,
                    owner_id=owner,project_id=project,chatgpt_project_id=row[0],
                    allowed_agents=frozenset({recipient_id}))
                store = TaskCapabilityStore(AgentMessageBus(db,self._inbox._lock,
                    owner_id=owner,project_id=project))
            dispatcher = CapabilityDispatcher(store,routes,
                LeasedCapabilityPort(self,store,routes))
            try:
                return asdict(dispatcher.dispatch_checkpointed(
                    DispatchApproval(task_id,recipient_id,expected_revision)))
            except (DispatchHold,CapabilityDenied,ChatRouteHold):
                raise BrowserHold("CAPABILITY_DISPATCH_HOLD") from None

        result = self._gate.run(self._task_id,self._scope,actor_id=self._worker_id,
            action=ProtectedAction.EXECUTE_TOOL,operation=operation)
        return json.dumps(result,separators=(",",":"))

    def allowed_tools(self) -> tuple[Tool, ...]:
        """Register a real, scoped browser in the existing Agent loop."""
        output: list[Tool] = []
        for spec in browser_tool_definitions():
            name = spec["name"]
            if name not in _TEXT_TOOLS:
                continue
            arguments = tuple(spec["parameters"]["required"])

            def call(args: Mapping[str, str], name=name) -> str:
                return self._invoke(name, args)

            output.append(Tool(
                name, call, required_args=arguments,
                max_argument_bytes=20_000,
                max_output_chars=self._browser._policy.max_snapshot_chars + 1500,
            ))
        return tuple(output)

    def registry(self) -> ToolRegistry:
        return ToolRegistry(self.allowed_tools())

    def visual_observe(self) -> VisualObservation:
        """Safely deliver actual PNG bytes to an injected image-capable planner.

        The current text-only Agent cannot consume this. All captured owner
        content remains in memory and is passed only to the trusted caller's
        planner; no implicit network/model request occurs here.
        """
        self._assert_running()
        self._last_visual_observation = None

        def capture():
            tabs = self._browser.tabs()
            selected = [item for item in tabs if item["selected"]]
            if not selected:
                return VisualObservation(tabs, None, None, None, None, None)
            if len(selected) != 1:
                raise BrowserHold("AMBIGUOUS_SELECTED_TAB")
            snapshot = self._browser.snapshot()
            shot = self._browser.screenshot()
            try:
                png = b64decode(shot["png_base64"], validate=True)
                if (len(png) > self._browser._policy.max_image_bytes
                        or sha256(png).hexdigest() != shot["sha256"]
                        or not png.startswith(b"\x89PNG\r\n\x1a\n")
                        or snapshot["tab_id"] != shot["tab_id"]
                        or selected[0]["tab_id"] != shot["tab_id"]):
                    raise BrowserHold("BAD_VISUAL_FRAME")
            except (KeyError, TypeError, ValueError):
                raise BrowserHold("BAD_VISUAL_FRAME") from None
            return VisualObservation(
                tabs, shot["tab_id"], png, shot["screenshot_id"],
                shot["sha256"], snapshot["untrusted_accessibility"],
                snapshot["truncated"])

        frame = self._gate.run(self._task_id, self._scope,
                               actor_id=self._worker_id,
                               action=ProtectedAction.EXECUTE_TOOL,
                               operation=capture)
        self._assert_running()
        self._last_visual_observation = frame
        return frame

    def visual_action(self, frame: VisualObservation, tool: str,
                      arguments: dict[str, object]) -> dict | tuple:
        """Exactly one model-selected action against the *latest* observation.

        The model never supplies screenshot_id; it is injected from the fresh
        frame. Both task grants are evaluated independently as in text tools.
        """
        self._assert_running()
        if frame is not self._last_visual_observation:
            raise BrowserHold("STALE_VISUAL_FRAME")
        self._last_visual_observation = None  # one action/observation, even on HOLD
        schema = _VISUAL_SPECS.get(tool) if type(tool) is str else None
        if type(arguments) is not dict or schema is None:
            raise BrowserHold("INVALID_VISUAL_ACTION")
        expected = set(schema)
        if tool == "browser_visual_click":
            expected.remove("screenshot_id")
            if frame.screenshot_id is None:
                raise BrowserHold("STALE_VISUAL_FRAME")
        if set(arguments) != expected:
            raise BrowserHold("INVALID_VISUAL_ACTION")
        for key, value in arguments.items():
            kind = schema[key]["type"]
            expected_type = {"integer": int, "boolean": bool,
                             "string": str}[kind]
            if type(value) is not expected_type:
                raise BrowserHold("INVALID_VISUAL_ACTION")
        if sum(len(key) + len(value) if type(value) is str else len(key) + 8
               for key, value in arguments.items()) > 20_000:
            raise BrowserHold("INVALID_VISUAL_ACTION")
        params = dict(arguments)
        if tool == "browser_visual_click":
            params["screenshot_id"] = frame.screenshot_id

        def operation():
            self._assert_running()
            return self._browser.tool_call(tool, params)

        return self._gate.run(self._task_id, self._scope,
                              actor_id=self._worker_id,
                              action=ProtectedAction.EXECUTE_TOOL,
                              operation=operation)

    def discard_visual_observation(self, frame: VisualObservation) -> None:
        """Invalidate the final/planner-failed frame without any page action."""
        if frame is self._last_visual_observation:
            self._last_visual_observation = None

    def authorized_text_export(self, payload: str) -> str:
        """Permit disclosure of a bounded page snapshot to an external MCP client.

        EXECUTE_TOOL authorizes reading the page inside the worker, not
        automatically releasing its private contents to a model provider.
        """
        self._assert_running()
        if (type(payload) is not str
                or len(payload) > self._browser._policy.max_snapshot_chars + 1500):
            raise BrowserHold("TOOL_OUTPUT_TOO_LARGE")

        def release():
            self._assert_running()
            return payload

        return self._gate.run(self._task_id, self._scope,
                              actor_id=self._worker_id,
                              action=ProtectedAction.EXTERNAL_REQUEST,
                              operation=release)

    def authorized_visual_plan(self, frame: VisualObservation, planner: Callable):
        """Durably grant sending an image to an injected inference backend.

        A vision callback may perform an HTTP request or expose private page
        pixels to an inference process. It must therefore pass the *external*
        gate, even when the browser observation itself is read-only.
        """
        self._assert_running()
        if frame is not self._last_visual_observation or not callable(planner):
            raise BrowserHold("STALE_VISUAL_FRAME")

        def call():
            self._assert_running()
            return planner(frame)

        return self._gate.run(self._task_id, self._scope,
                              actor_id=self._worker_id,
                              action=ProtectedAction.EXTERNAL_REQUEST,
                              operation=call)


@contextmanager
def scoped_task_browser_tools(
        inbox: TaskInbox, scope: OwnerScope, *, task_id: str, worker_id: str,
        gate: TaskPermissionGate, policy: BrowserPolicy,
        browser_lock_root: WorkspaceRoot, browser_lock_name: str,
        connect: Callable = connect_existing_chrome,
        protected_host_gate: Callable[[str], bool] | None = None
        ) -> Iterator[TaskBrowserTools]:
    """One browser profile lease shared by all cooperating task workers.

    The owner provisions the same 0700 lease directory for every process
    targeting this CDP port, preventing concurrent automation of one Chrome.
    No directories, browser profiles or cookies are created by this gateway.
    """
    if (not isinstance(inbox, TaskInbox) or not inbox.durable
            or not isinstance(scope, OwnerScope)
            or not isinstance(gate, TaskPermissionGate) or gate.inbox is not inbox
            or type(policy) is not BrowserPolicy
            or not isinstance(browser_lock_root, WorkspaceRoot)
            or not callable(connect)):
        raise BrowserHold("UNTRUSTED_TASK_SESSION")
    validate_worker(worker_id)
    assignment = inbox.get_assignment(task_id, scope)
    if (assignment is None or assignment.worker_id != worker_id
            or inbox.state(task_id, scope) is not TaskState.RUNNING):
        raise BrowserHold("TASK_NOT_RUNNING")
    try:
        lease = browser_lock_root.acquire(browser_lock_name)
    except WorkspaceBusy:
        raise BrowserHold("BROWSER_BUSY") from None
    except Exception:
        raise BrowserHold("BROWSER_LEASE_UNAVAILABLE") from None
    try:
        runner = task_permission_browser_runner(gate, scope, task_id, worker_id)
        with connect(policy, execute_effect=runner,
                     protected_host_gate=protected_host_gate) as browser:
            yield TaskBrowserTools(browser, inbox, scope, task_id=task_id,
                                   worker_id=worker_id, permission_gate=gate)
    finally:
        lease.close()
