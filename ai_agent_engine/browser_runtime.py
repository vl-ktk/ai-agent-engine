"""Owner-only WEB-18 runtime. One HTTP process, one TaskInbox writer.

The transport must authenticate before dispatch. Trusted host configuration,
not tool arguments, fixes the owner, project, worker, URL policy and grant TTL.
Every mutating call has a durable operation ID. Pending calls survive crashes
as UNKNOWN; no recovery path retries a browser action.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import stat
import time

from .browser_chatgpt_mcp import BrowserMCPBridge, create_browser_chatgpt_mcp
# Optional until the trusted MCP server is instantiated. Keep the type in
# module globals so SDK get_type_hints resolves postponed annotations.
try:
    from mcp.server.mcpserver import Context
except ImportError:
    Context = None
from .browser_operator import BrowserHold, BrowserPolicy, connect_existing_chrome
from .task_api import OwnerScope, TaskInbox, parse_submission
from .task_assignment import WorkspaceRoot, validate_worker
from .task_browser_tools import scoped_task_browser_tools
from .task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from .task_state import TaskState, TERMINAL_STATES
from .task_storage import SQLiteTaskStore

READ_TOOLS = frozenset({"browser_tabs", "browser_snapshot", "browser_observe", "browser_wait"})
OP_ID = re.compile(r"[a-zA-Z0-9_-]{8,96}\Z")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def private_file(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or not 0 < info.st_size <= 65536):
            raise ValueError("private owner configuration required")
        return os.read(fd, 65537)
    finally:
        os.close(fd)


class OwnerBrowserRuntime:
    """Durable task admission and browser command fence on the existing writer."""

    def __init__(self, inbox, scope, *, project_id, worker_id, policy,
                 browser_lock_root, browser_lock_name, grant_seconds=3600,
                 connect=connect_existing_chrome):
        if (not isinstance(inbox, TaskInbox) or not inbox.durable
                or not isinstance(scope, OwnerScope) or project_id not in scope.project_ids
                or type(policy) is not BrowserPolicy
                or type(grant_seconds) is not int or not 60 <= grant_seconds <= 86400):
            raise ValueError("trusted owner browser configuration required")
        validate_worker(worker_id)
        self.inbox, self.scope = inbox, scope
        self.project_id, self.worker_id = project_id, worker_id
        self.policy = policy
        self.lock_root, self.lock_name = browser_lock_root, browser_lock_name
        self.grant_seconds, self.connect = grant_seconds, connect
        self.authority = digest({"owner": scope.owner_id, "project": project_id,
                                 "worker": worker_id, "policy": asdict(policy),
                                 "ttl": grant_seconds})
        self._busy = False
        # These extension tables use the SAME locked SQLite connection.
        # No second sqlite3.connect, no alternate writer, no task schema downgrade.
        with self.inbox._lock:
            db = self.inbox._store._db()
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS web18_sessions (
                    task_id TEXT PRIMARY KEY REFERENCES tasks(task_id),
                    authority TEXT NOT NULL, expires REAL NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('active','hold','ended')))""")
                db.execute("""CREATE TABLE IF NOT EXISTS web18_commands (
                    task_id TEXT NOT NULL REFERENCES tasks(task_id),
                    operation_id TEXT NOT NULL, command TEXT NOT NULL,
                    payload_sha TEXT NOT NULL, outcome TEXT NOT NULL
                    CHECK(outcome IN ('unknown','returned','rejected')),
                    receipt TEXT, PRIMARY KEY(task_id,operation_id))""")
                db.execute("""CREATE TABLE IF NOT EXISTS web18_results (
                    task_id TEXT PRIMARY KEY REFERENCES tasks(task_id),
                    summary TEXT NOT NULL, expected_sha TEXT NOT NULL,
                    snapshot_sha TEXT NOT NULL, verified_at REAL NOT NULL)""")
                # A fresh browser connection has different tab IDs and loses
                # one-shot frames. Every formerly active session needs an explicit
                # end/new-task decision. Even a clean restart never replays it.
                db.execute("""UPDATE web18_sessions SET state='hold' WHERE state='active'
                    AND task_id IN (SELECT task_id FROM tasks WHERE owner_id=? AND project_id=?)""",
                           (scope.owner_id, project_id))
        self.bridge = BrowserMCPBridge(self._session)

    def _row(self):
        with self.inbox._lock:
            rows = self.inbox._store._db().execute(
                """SELECT s.task_id,s.authority,s.expires,s.state
                   FROM web18_sessions s JOIN tasks t USING(task_id)
                   WHERE t.owner_id=? AND t.project_id=? AND s.state!='ended'""",
                (self.scope.owner_id, self.project_id)).fetchall()
        if len(rows) > 1:
            raise BrowserHold("AMBIGUOUS_BROWSER_TASK")
        return rows[0] if rows else None

    def status(self):
        row = self._row()
        if row is None:
            return {"status": "IDLE", "task_id": None}
        task_id, authority, expires, state = row
        task_state = self.inbox.state(task_id, self.scope)
        held = (state != "active" or authority != self.authority
                or time.time() >= expires or task_state is not TaskState.RUNNING)
        with self.inbox._lock:
            count = self.inbox._store._db().execute(
                "SELECT count(*) FROM web18_commands WHERE task_id=? AND outcome='unknown'",
                (task_id,)).fetchone()[0]
        return {"status": "HOLD" if held or count else "RUNNING",
                "task_id": task_id, "task_state": task_state.value,
                "unknown_operations": count, "expires_at": expires,
                "automatic_retry": False}

    def start(self, request_id, title, prompt):
        if type(request_id) is not str or not OP_ID.fullmatch(request_id):
            raise BrowserHold("INVALID_REQUEST_ID")
        submission = parse_submission(json.dumps({
            "project_id": self.project_id, "title": title, "prompt": prompt
        }).encode())
        row = self._row()
        # TaskInbox implements durable key/payload conflict checks. Do not allow
        # another active task to claim the same workspace or mint new grants.
        if row is not None:
            with self.inbox._lock:
                records = self.inbox._by_id
                existing = records[row[0]]
                if existing.submission != submission:
                    raise BrowserHold("BROWSER_TASK_ACTIVE")
            with self.inbox._lock:
                previous = self.inbox._store.admission_key(
                    self.scope.owner_id, self.project_id,
                    sha256(request_id.encode("ascii")).hexdigest())
            if previous is None or previous[0] != row[0]:
                raise BrowserHold("BROWSER_TASK_ACTIVE")
            record = self.inbox.accept(submission, self.scope,
                                       idempotency_key=request_id)
            if record.task_id != row[0]:
                raise BrowserHold("BROWSER_TASK_ACTIVE")
            return self.status()
        record = self.inbox.accept(submission, self.scope, idempotency_key=request_id)
        if self.inbox.state(record.task_id, self.scope) is not TaskState.QUEUED:
            raise BrowserHold("TASK_REQUEST_ALREADY_USED")
        # Persist admission authority before claim/start. A crash in either
        # subsequent step is recovered as HOLD, never an executable orphan.
        with self.inbox._lock:
            db = self.inbox._store._db()
            with db:
                db.execute("INSERT INTO web18_sessions VALUES(?,?,?,'active')",
                           (record.task_id, self.authority, time.time()+self.grant_seconds))
        self.inbox.claim_task(record.task_id, self.worker_id, self.lock_name, self.scope)
        self.inbox.transition_state(record.task_id, TaskState.RUNNING,
                                    self.scope, actor_id=self.worker_id)
        return self.status()

    @contextmanager
    def _session(self):
        # invoke() checked the durable fence before committing its current
        # UNKNOWN intent. That very intent must not prevent lazy connection.
        row = self._row()
        if (not self._busy or row is None or row[3] != "active"
                or row[1] != self.authority or time.time() >= row[2]
                or self.inbox.state(row[0], self.scope) is not TaskState.RUNNING):
            raise BrowserHold("BROWSER_TASK_HOLD")
        task_id = row[0]
        status = {"expires_at": row[2]}
        # The immutable authority and absolute expiry are durable. A restart
        # never extends grants. Revocations/emergency holds are checked by gate.
        grants = tuple(ActionGrant(task_id, self.worker_id, action,
                                   expires_at=status["expires_at"])
                       for action in (ProtectedAction.EXECUTE_TOOL,
                                      ProtectedAction.EXTERNAL_REQUEST))
        gate = TaskPermissionGate(self.inbox, grants=grants)
        with scoped_task_browser_tools(
                self.inbox, self.scope, task_id=task_id, worker_id=self.worker_id,
                gate=gate, policy=self.policy, browser_lock_root=self.lock_root,
                browser_lock_name=self.lock_name, connect=self.connect) as tools:
            yield tools

    def _begin_command(self, task_id, operation_id, name, values):
        if type(operation_id) is not str or not OP_ID.fullmatch(operation_id):
            raise BrowserHold("OPERATION_ID_REQUIRED")
        payload = digest(values)
        with self.inbox._lock:
            db = self.inbox._store._db()
            row = db.execute("""SELECT command,payload_sha,outcome,receipt
                FROM web18_commands WHERE task_id=? AND operation_id=?""",
                (task_id, operation_id)).fetchone()
            if row is not None:
                if row[:2] != (name, payload):
                    raise BrowserHold("OPERATION_ID_CONFLICT")
                if row[2] == "unknown":
                    raise BrowserHold("BROWSER_OUTCOME_UNCERTAIN")
                # Replayed receipts are hash/status only; do NOT make the
                # client interpret a duplicate as a fresh action or fresh PNG.
                return {"status": "ALREADY_RECORDED", "outcome": row[2],
                        "receipt_sha256": row[3], "automatic_retry": False}
            with db:
                db.execute("INSERT INTO web18_commands VALUES(?,?,?,?,'unknown',NULL)",
                           (task_id, operation_id, name, payload))
        return None

    def _record(self, task_id, operation_id, outcome, receipt=None):
        with self.inbox._lock:
            db = self.inbox._store._db()
            with db:
                db.execute("""UPDATE web18_commands SET outcome=?,receipt=?
                    WHERE task_id=? AND operation_id=? AND outcome='unknown'""",
                           (outcome, receipt, task_id, operation_id))

    async def invoke(self, name, /, **values):
        if self._busy:
            raise BrowserHold("BROWSER_BUSY")
        self._busy = True
        try:
            status = self.status()
            if status["status"] != "RUNNING":
                raise BrowserHold("BROWSER_TASK_HOLD")
            operation_id = values.pop("operation_id", None)
            write = name not in READ_TOOLS
            task_id = status["task_id"]
            if write:
                replay = self._begin_command(task_id, operation_id, name, values)
                if replay is not None:
                    return json.dumps(replay)
            try:
                result = await self.bridge.invoke(name, **values)
            except BrowserHold as exc:
                # Explicit known validation failures have no effect. An
                # uncertain worker failure remains UNKNOWN permanently.
                if write and exc.code in {
                        "INVALID_TOOL_CALL", "INVALID_INPUT", "INVALID_WAIT",
                        "UNSUPPORTED_TEXT_TOOL", "STALE_VISUAL_FRAME",
                        "STALE_VISUAL_TARGET", "ACTION_NOT_APPROVED",
                        "ORIGINAL_TAB_PROTECTED", "TAB_LIMIT",
                        "ROUTE_REVISION_CHANGED", "WORKER_GRANT_ACTIVE",
                        "WORKER_GRANT_STATE_UNAVAILABLE", "SUCCESSOR_CHAT_UNVERIFIED",
                        "CHAT_URL_PIN_INVALID", "ROTATION_REQUIRES_NEW_CHAT",
                        "CONVERSATION_ALREADY_ASSIGNED", "ROTATION_KEY_CONFLICT",
                        "CAPABILITY_DISPATCH_HOLD", "REGISTERED_ROUTE_UNAVAILABLE",
                        "CHECKPOINT_STALE", "CHECKPOINT_SCOPE_DENIED",
                        "CHECKPOINT_NOT_FOUND", "INVALID_CHECKPOINT_ID",
                        "CHECKPOINT_INTEGRITY_MISMATCH"}:
                    self._record(task_id, operation_id, "rejected", digest(exc.code))
                raise
            if write:
                self._record(task_id, operation_id, "returned", digest(result))
            return result
        finally:
            self._busy = False

    async def open_registered_chat(self, agent_id, operation_id, *, allowed_agents):
        """Open or select the stored private chat URL in the current owner task."""
        from .chatgpt_web_routes import _chat_id, _direct_chat_url, ChatRouteHold
        if type(agent_id) is not str or agent_id not in allowed_agents:
            raise BrowserHold("REGISTERED_AGENT_DENIED")
        with self.inbox._lock:
            db=self.inbox._store._db()
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ae_chatgpt_routes'").fetchone():
                raise BrowserHold("REGISTERED_ROUTE_UNAVAILABLE")
            row=db.execute("""SELECT chatgpt_project_id,conversation_id,direct_url,revision
                FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=? AND agent_id=?
                ORDER BY revision DESC LIMIT 1""",
                (self.scope.owner_id,self.project_id,agent_id)).fetchone()
        if row is None or type(row[3]) is not int or row[3]<1:
            raise BrowserHold("REGISTERED_ROUTE_UNAVAILABLE")
        try:
            url=_direct_chat_url(row[2],_chat_id(row[1]),row[0])
        except ChatRouteHold:
            raise BrowserHold("REGISTERED_ROUTE_INVALID") from None
        # Use the same durable command fence, leased bridge and permission gates.
        # The URL is not exported; operation payloads are hashed by invoke.
        return await self.invoke("_open_registered_url",url=url,operation_id=operation_id)

    async def rotate_registered_chat(self, agent_id, expected_revision,
                                     successor_url, operation_id, *, allowed_agents,
                                     checkpoint_id=None, source_sha256=None,
                                     checkpoint_peers=None):
        """Bind one owner-selected exact successor using the existing command fence."""
        if type(agent_id) is not str or agent_id not in allowed_agents:
            raise BrowserHold("REGISTERED_AGENT_DENIED")
        if (type(expected_revision) is not int or expected_revision < 1
                or type(successor_url) is not str or len(successor_url) > 240
                or type(operation_id) is not str or not OP_ID.fullmatch(operation_id)):
            raise BrowserHold("INVALID_TOOL_CALL")
        # The argument is only an expectation; the leased browser verifies
        # the selected live URL and project before the existing registry CAS.
        # Task ID is part of the durable command scope and rotation key.
        status = self.status()
        if status["status"] != "RUNNING":
            raise BrowserHold("BROWSER_TASK_HOLD")
        rotation_key = "rot_" + digest([status["task_id"], operation_id])
        bound = {}
        if checkpoint_id is not None or source_sha256 is not None:
            if (type(checkpoint_id) is not str or not re.fullmatch(r"cp_[0-9a-f]{64}",checkpoint_id)
                    or type(source_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}",source_sha256)
                    or type(checkpoint_peers) is not dict):
                raise BrowserHold("INVALID_TOOL_CALL")
            bound = dict(checkpoint_id=checkpoint_id, source_sha256=source_sha256,
                         checkpoint_peers=checkpoint_peers)
        return await self.invoke("_rotate_registered_chat", agent_id=agent_id,
                                 expected_revision=expected_revision,
                                 successor_url=successor_url,
                                 rotation_key=rotation_key, operation_id=operation_id, **bound)

    async def dispatch_capability_task(self, task_id, recipient_id, expected_revision,
                                       operation_id, *, allowed_agents):
        """Trusted host entry, no public tool or automatic activation permission."""
        from .task_capabilities import TaskCapabilityStore, CapabilityDenied
        if type(recipient_id) is not str or recipient_id not in allowed_agents:
            raise BrowserHold("REGISTERED_AGENT_DENIED")
        try:
            TaskCapabilityStore._task_id(task_id)
        except CapabilityDenied:
            raise BrowserHold("INVALID_TOOL_CALL") from None
        if type(expected_revision) is not int or expected_revision < 1:
            raise BrowserHold("INVALID_TOOL_CALL")
        return await self.invoke("_dispatch_capability_task",task_id=task_id,
            recipient_id=recipient_id,expected_revision=expected_revision,
            operation_id=operation_id)

    async def deliver_project_mail(self, worker, message_id: str, *, operation_id: str):
        """Trusted host entry: one assigned task, writer, profile lease and audit.

        The host provisions the verified recipient port. No browser endpoint,
        route, profile or model can be supplied through an MCP tool argument.
        A durable unknown command is never automatically re-executed.
        """
        from .chatgpt_web_mail_worker import ChatGPTProjectMailWorker
        if (type(worker) is not ChatGPTProjectMailWorker
                or worker._db is not self.inbox._store._db()
                or worker._lock is not self.inbox._lock
                or worker._bus.owner_id != self.scope.owner_id
                or worker._bus.project_id != self.project_id):
            raise BrowserHold("UNTRUSTED_MAIL_WORKER")
        if self._busy:
            raise BrowserHold("BROWSER_BUSY")
        self._busy = True
        try:
            status = self.status()
            if status["status"] != "RUNNING":
                raise BrowserHold("BROWSER_TASK_HOLD")
            task_id = status["task_id"]
            replay = self._begin_command(task_id,operation_id,"kernel_mail_deliver",
                                         {"message_id": message_id})
            if replay is not None:
                return replay
            def execute():
                # The existing host lease serializes this with generic tools.
                lease = self.lock_root.acquire(self.lock_name)
                try:
                    grant = ActionGrant(task_id,self.worker_id,ProtectedAction.EXTERNAL_REQUEST,
                                        expires_at=status["expires_at"])
                    gate = TaskPermissionGate(self.inbox,grants=(grant,))
                    return gate.run(task_id,self.scope,actor_id=self.worker_id,
                        action=ProtectedAction.EXTERNAL_REQUEST,
                        operation=lambda: worker.run(message_id))
                finally:
                    lease.close()
            result = asdict(await asyncio.to_thread(execute))
            self._record(task_id,operation_id,"returned",digest(result))
            return result
        finally:
            self._busy = False

    async def finish(self, expected_text, summary):
        """Complete only after a fresh exact text predicate on the live page."""
        if (type(expected_text) is not str or not expected_text.strip()
                or len(expected_text)>1000 or "\x00" in expected_text
                or type(summary) is not str or not summary.strip()
                or len(summary)>4000 or "\x00" in summary):
            raise BrowserHold("INVALID_VERIFICATION")
        if self._busy:
            raise BrowserHold("BROWSER_BUSY")
        self._busy=True
        try:
            status=self.status()
            if status["status"]!="RUNNING":
                raise BrowserHold("BROWSER_TASK_HOLD")
            raw=await self.bridge.invoke("browser_snapshot")
            snapshot=json.loads(raw)
            text=snapshot.get("untrusted_accessibility")
            if type(text) is not str or expected_text not in text:
                raise BrowserHold("RESULT_NOT_VERIFIED")
            await self.bridge.aclose()
            task_id=status["task_id"]
            with self.inbox._lock:
                db=self.inbox._store._db()
                with db:
                    db.execute("INSERT INTO web18_results VALUES(?,?,?,?,?)",
                               (task_id,summary,digest(expected_text),digest(snapshot),time.time()))
            self.inbox.transition_state(task_id,TaskState.SUCCEEDED,self.scope,
                                        actor_id=self.worker_id)
            with self.inbox._lock:
                db=self.inbox._store._db()
                with db:
                    db.execute("UPDATE web18_sessions SET state='ended' WHERE task_id=?",
                               (task_id,))
            self.bridge=BrowserMCPBridge(self._session)
            return self.result(task_id)
        finally:
            self._busy=False

    def result(self, task_id):
        with self.inbox._lock:
            self.inbox._scoped_record(task_id,self.scope)
            row=self.inbox._store._db().execute(
                "SELECT summary,expected_sha,snapshot_sha,verified_at FROM web18_results WHERE task_id=?",
                (task_id,)).fetchone()
            state=self.inbox.state(task_id,self.scope)
        return {"task_id":task_id,"task_state":state.value,
                "verification":"EXACT_PAGE_TEXT" if row else "NONE",
                "model_report":row[0] if row else None,
                "expected_sha256":row[1] if row else None,
                "snapshot_sha256":row[2] if row else None,
                "verified_at":row[3] if row else None,
                "completion_ack":False}

    async def end(self):
        if self._busy:
            raise BrowserHold("BROWSER_BUSY")
        self._busy = True
        try:
            row = self._row()
            if row is None:
                return {"status": "IDLE"}
            # Disconnect only; never close or navigate pre-existing tabs, and
            # never replay pending browser operations during recovery.
            await self.bridge.aclose()
            task_id = row[0]
            if self.inbox.state(task_id, self.scope) not in TERMINAL_STATES:
                self.inbox.transition_state(task_id, TaskState.CANCELLED,
                                            self.scope, actor_id=self.worker_id)
            with self.inbox._lock:
                db = self.inbox._store._db()
                with db:
                    db.execute("UPDATE web18_sessions SET state='ended' WHERE task_id=?",
                               (task_id,))
            self.bridge = BrowserMCPBridge(self._session)
            return {"status": "ENDED", "task_id": task_id,
                    "completion_ack": False, "automatic_retry": False}
        finally:
            self._busy = False

    async def aclose(self):
        await self.bridge.aclose()
        self.inbox.close()


class OwnerBearerASGI:
    """A unique private host token; no request reaches MCP without authentication."""
    def __init__(self, app, token):
        if type(token) is not str or not 43 <= len(token) <= 256 or not re.fullmatch(
                r"[a-zA-Z0-9_-]+", token):
            raise ValueError("strong owner token required")
        self.app, self.expected = app, ("Bearer "+token).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        auth = [v for k,v in scope.get("headers", []) if k.lower() == b"authorization"]
        if len(auth) != 1 or not hmac.compare_digest(auth[0], self.expected):
            from starlette.responses import Response
            return await Response(status_code=401, headers={
                "WWW-Authenticate": "Bearer", "Cache-Control": "no-store"
            })(scope, receive, send)
        return await self.app(scope, receive, send)


def create_owner_runtime_mcp(runtime, *, bound_agent_id=None, agent_peers=None,
                             task_capability_store=None, chain_launch=None):
    """Compose one host-selected mailbox on the existing writer.

    The authenticated transport host must select the binding, independently
    of tool arguments and client metadata. This does not attest a ChatGPT
    conversation or provide a way to activate one. None preserves the
    existing shared-owner connector; CLI startup remains shared.
    """
    if task_capability_store is not None:
        from .task_capabilities import TaskCapabilityStore
        if (bound_agent_id is not None or type(task_capability_store) is not TaskCapabilityStore
                or task_capability_store._db is not runtime.inbox._store._db()
                or task_capability_store._lock is not runtime.inbox._lock
                or task_capability_store._scope != (runtime.scope.owner_id, runtime.project_id)):
            raise ValueError("OWNER_TASK_STORE_SCOPE_REQUIRED")
    from .agent_message_binding import host_agent_peers
    peers = host_agent_peers(agent_peers)
    if bound_agent_id is not None and (
            type(bound_agent_id) is not str or bound_agent_id not in peers):
        raise ValueError("TRUSTED_MAILBOX_BINDING_REQUIRED")
    from mcp.server.mcpserver.exceptions import ToolError
    server = create_browser_chatgpt_mcp(runtime._session, trusted_bridge=runtime)
    # Per-process correlation only. Never use client _meta for authorization.
    session_key = os.urandom(32)

    async def invoke(fn, *args):
        try:
            result = fn(*args)
            if asyncio.iscoroutine(result):
                result = await result
            return result
        except BrowserHold as exc:
            raise ToolError(exc.code) from None
        except Exception:
            raise ToolError("BROWSER_TASK_UNAVAILABLE") from None

    @server.tool()
    async def browser_task_start(request_id: str, title: str, prompt: str):
        """Start one owner task in the preapproved project. Reuse request_id on retry.
        Cannot change owner, project, worker, URL scope or grants. Start before
        browser tools; all mutating tools require a unique operation_id.
        """
        if runtime._busy:
            raise ToolError("BROWSER_BUSY")
        return await invoke(runtime.start, request_id, title, prompt)

    @server.tool()
    async def browser_task_status(ctx: Context):
        """Inspect durable task state and privacy-safe MCP session correlation.
        `_meta["openai/session"]` is an untrusted hint, not an authenticated agent.
        """
        result = await invoke(runtime.status)
        meta = ctx.request_context.meta
        session = meta.get("openai/session") if isinstance(meta, dict) else None
        present = type(session) is str and 1 <= len(session) <= 512
        correlation = None
        if present:
            try:
                correlation = hmac.new(session_key, session.encode("utf-8"),
                                       "sha256").hexdigest()[:20]
            except UnicodeError:
                present = False
        return {**result, "mailbox_binding": {
            "mode": "HOST_BOUND" if bound_agent_id else "SHARED_OWNER",
            "agent_id": bound_agent_id, "conversation_attested": False,
        }, "session_hint": {
            "present": present, "correlation": correlation,
            "authenticated": False, "can_wake_chat": False}}

    @server.tool()
    async def browser_task_finish(expected_text: str, summary: str):
        """Verify exact text in a fresh live page snapshot, then finish the task.
        This proves observed page text. Summary remains a private model report.
        """
        return await invoke(runtime.finish, expected_text, summary)

    @server.tool()
    async def browser_task_result(task_id: str):
        """Read scoped durable result and page-text evidence after restart."""
        return await invoke(runtime.result, task_id)

    @server.tool()
    async def browser_task_end():
        """End/cancel this task without retry or closing original browser tabs.
        Use after a HOLD and inspect effects before requesting a new task.
        This is not an automatic completion ACK.
        """
        return await invoke(runtime.end)

    # Only configured principals and explicit peer edges authorize mailbox access.
    # Roles identify mailboxes; they do not prove the originating ChatGPT chat.
    from .agent_message_bus import AgentMessageBus, MessagePrincipal
    from .agent_message_mcp import register_message_tools
    bus = AgentMessageBus(runtime.inbox._store._db(), runtime.inbox._lock,
                          owner_id=runtime.scope.owner_id, project_id=runtime.project_id)
    selected = (bound_agent_id,) if bound_agent_id is not None else sorted(peers)
    principals = {agent: MessagePrincipal(runtime.scope.owner_id, runtime.project_id,
                  agent, peers[agent]) for agent in selected}
    if task_capability_store is not None:
        # Trusted owner startup registers existing configured logical agents.
        # The peer graph, not historical registry rows, defines permissions.
        from .configured_agent_registry import ConfiguredAgentRegistry
        principals = ConfiguredAgentRegistry(task_capability_store, peers).principals()
    register_message_tools(server, bus, principals, bound_agent_id=bound_agent_id)
    if task_capability_store is not None:
        from .task_capability_owner_mcp import register_task_owner_tools
        register_task_owner_tools(server, task_capability_store, principals,
                                  launch_admitted=chain_launch)

        from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold
        from .chatgpt_web_send_host import SendOnlyHost, SendHostHold
        from .chatgpt_web_send_recovery import SendRecovery
        from .chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
        from .chatgpt_web_send_routing import SendRoutingHold
        from .chatgpt_web_send_journal import SendJournalHold
        from .chatgpt_web_return_delivery import ReturnDeliveryHold
        from mcp.types import ToolAnnotations

        def checkpoint_store(agent_id):
            principal = principals.get(agent_id)
            if principal is None:
                raise CheckpointHold("CHECKPOINT_SCOPE_DENIED")
            row = bus._db.execute(
                """SELECT chatgpt_project_id FROM ae_chatgpt_routes
                   WHERE owner_id=? AND project_id=? AND agent_id=?
                   ORDER BY revision DESC LIMIT 1""",
                (bus.owner_id, bus.project_id, agent_id)).fetchone()
            if row is None:
                raise CheckpointHold("REGISTERED_ROUTE_UNAVAILABLE")
            routes = ChatGPTProjectRouteRegistry(
                bus._db, bus._lock, owner_id=bus.owner_id,
                project_id=bus.project_id, chatgpt_project_id=row[0],
                allowed_agents=frozenset(principals))
            def unavailable_send(_request):
                raise SendHostHold("CHECKPOINT_SEND_UNAVAILABLE")
            return SendCheckpointStore(SendRecovery(
                SendOnlyHost(bus, routes, principals, unavailable_send))), principal

        def checkpoint_call(agent_id, action, **kwargs):
            try:
                with bus._lock:
                    store, principal = checkpoint_store(agent_id)
                    return getattr(store, action)(principal, **kwargs)
            except (CheckpointHold, ChatRouteHold, SendHostHold, SendRoutingHold,
                    SendJournalHold, ReturnDeliveryHold) as exc:
                raise ToolError(str(exc)) from None
            except Exception:
                raise ToolError("CHECKPOINT_SERVICE_UNAVAILABLE") from None

        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                                 idempotentHint=True, openWorldHint=False))
        async def task_checkpoint_capture(agent_id: str, instructions: str, source_sha256: str,
                                          summary: str, task_context: dict[str, str]):
            """Owner only: save explicitly approved bounded handoff text for all unfinished tasks.

            Provide no credentials or raw transcripts. No browser access, dispatch,
            grant issuance or route change. A checkpoint is not execution authority.
            """
            cp = checkpoint_call(agent_id, "capture", instructions=instructions,
                                 source_sha256=source_sha256, summary=summary,
                                 task_context=task_context)
            return {"checkpoint_id": cp.checkpoint_id, "agent_id": cp.agent_id,
                    "route_revision": cp.route_revision}

        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                                 idempotentHint=True, openWorldHint=False))
        async def task_checkpoint_read(agent_id: str, checkpoint_id: str):
            """Owner only: retrieve exact approved handoff text for manual transfer.

            May return a historical checkpoint. Verify freshness separately before
            rotation; retrieval does not authorize sending or executing the task.
            Storage initialization may occur, but no task or route is changed.
            """
            cp = checkpoint_call(agent_id, "load", checkpoint_id=checkpoint_id)
            return {"checkpoint_id": cp.checkpoint_id, "agent_id": cp.agent_id,
                    "route_revision": cp.route_revision, "bootstrap": cp.bootstrap}

        @server.tool()
        async def browser_open_registered_chat(agent_id: str, operation_id: str):
            """Owner only: select or open a registered chat by agent_id; no send."""
            try:
                return await runtime.open_registered_chat(agent_id,operation_id,
                                                          allowed_agents=frozenset(principals))
            except BrowserHold as exc:
                raise ToolError(exc.code) from None
            except Exception:
                raise ToolError("BROWSER_TASK_UNAVAILABLE") from None
        @server.tool()
        async def browser_rotate_registered_chat(agent_id: str, expected_revision: int,
                                                 successor_url: str, operation_id: str,
                                                 checkpoint_id: str | None = None,
                                                 source_sha256: str | None = None):
            """Owner only: bind the already-selected verified successor to an existing agent.
            No chat creation, navigation, sending, grant revocation or transcript transfer.
            """
            try:
                return await runtime.rotate_registered_chat(
                    agent_id, expected_revision, successor_url, operation_id,
                    allowed_agents=frozenset(principals),
                    checkpoint_id=checkpoint_id, source_sha256=source_sha256,
                    checkpoint_peers={a: sorted(p.allowed_peers) for a,p in principals.items()})
            except BrowserHold as exc:
                raise ToolError(exc.code) from None
            except Exception:
                raise ToolError("BROWSER_TASK_UNAVAILABLE") from None
        @server.tool()
        async def browser_dispatch_capability_task(task_id: str, recipient_id: str,
                                                   expected_revision: int, operation_id: str):
            """Owner only: dispatch one assigned task in the existing running browser task.

            No new chats, authority, permission confirmations, or automatic retries.
            The scoped capability stays inside the host and assigned recipient chat.
            A submission receipt is not a worker result; use task_collect.
            """
            try:
                return await runtime.dispatch_capability_task(
                    task_id, recipient_id, expected_revision, operation_id,
                    allowed_agents=frozenset(principals))
            except BrowserHold as exc:
                raise ToolError(exc.code) from None
            except Exception:
                raise ToolError("BROWSER_TASK_UNAVAILABLE") from None
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private owner-scoped WEB-18 MCP runtime")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--owner-pinned-chat-file", type=Path, action="append", default=[])
    parser.add_argument("--mailbox-credentials-file", type=Path, default=None)
    parser.add_argument("--mailbox-agent-peers-file", type=Path, default=None)
    parser.add_argument("--preserve-owner-connector", action="store_true")
    parser.add_argument("--task-connector-token-file", type=Path, default=None)
    parser.add_argument("--chain-delivery-approval-file", type=Path, default=None)
    parser.add_argument("--reusable-chain-delivery", action="store_true")
    args = parser.parse_args(argv)
    if args.chain_delivery_approval_file is not None and args.task_connector_token_file is None:
        raise SystemExit("CHAIN_DELIVERY_HOST_REQUIRED")
    if args.reusable_chain_delivery and (args.chain_delivery_approval_file is not None
                                         or args.task_connector_token_file is None):
        # The reusable owner-admitted host and the file-bound approval are
        # exclusive paths over the same transport.
        raise SystemExit("CHAIN_DELIVERY_HOST_REQUIRED")
    config = json.loads(private_file(args.config))
    required = {"database", "workspaces", "browser_leases", "owner_id",
                "project_id", "worker_id", "cdp_endpoint", "port", "grant_seconds"}
    legacy = {"allowed_hosts", "allowed_url_prefixes"}
    if not required <= set(config) or set(config) - required - legacy:
        raise SystemExit("INVALID_OWNER_CONFIGURATION")
    port = config["port"]
    if type(port) is not int or not 1024 <= port <= 65535:
        raise SystemExit("INVALID_OWNER_PORT")
    token = private_file(args.token_file).decode("ascii").strip()
    credentials = None
    peers = None
    if (args.mailbox_agent_peers_file is not None or args.preserve_owner_connector) and args.mailbox_credentials_file is None:
        raise SystemExit("MAILBOX_CREDENTIAL_OPT_IN_REQUIRED")
    if args.mailbox_agent_peers_file is not None:
        from .agent_message_binding import parse_host_agent_peers
        peers = parse_host_agent_peers(json.loads(private_file(args.mailbox_agent_peers_file)))
    if args.mailbox_credentials_file is not None:
        from .mailbox_http_binding import _validated_tokens
        credentials = json.loads(private_file(args.mailbox_credentials_file))
        try:
            credentials = _validated_tokens(credentials)
            from .agent_message_binding import host_agent_peers
            if not credentials.keys() <= host_agent_peers(peers).keys():
                raise ValueError('unknown credential principal')
            if args.preserve_owner_connector and token in credentials.values():
                raise ValueError('owner and mailbox credentials must differ')
        except ValueError:
            raise SystemExit("INVALID_MAILBOX_CREDENTIAL_CONFIGURATION") from None
    worker_token = None
    other_tokens = (token, *(credentials or {}).values())
    if args.task_connector_token_file is not None:
        from .task_connector_http import validate_worker_token
        try:
            worker_token = private_file(args.task_connector_token_file).decode("ascii").strip()
            validate_worker_token(worker_token, other_tokens=other_tokens)
            if credentials is not None and not args.preserve_owner_connector:
                raise ValueError("owner connector required for task delegation")
        except (OSError, ValueError, UnicodeError):
            raise SystemExit("INVALID_TASK_CONNECTOR_CREDENTIAL") from None
    policy = BrowserPolicy(tuple(config.get("allowed_hosts", ())),
                           allowed_url_prefixes=tuple(config.get("allowed_url_prefixes", ())),
                           cdp_endpoint=config["cdp_endpoint"])
    scope = OwnerScope(config["owner_id"], frozenset({config["project_id"]}))
    inbox = TaskInbox(store=SQLiteTaskStore(config["database"]),
                      workspace_root=WorkspaceRoot(Path(config["workspaces"])))
    runtime = OwnerBrowserRuntime(
        inbox, scope, project_id=config["project_id"], worker_id=config["worker_id"],
        policy=policy, browser_lock_root=WorkspaceRoot(Path(config["browser_leases"])),
        browser_lock_name="web18", grant_seconds=config["grant_seconds"])
    if args.owner_pinned_chat_file:
        # Explicit owner-host startup opt-in, never a public MCP tool argument.
        from .chatgpt_web_route_host import bind_private_owner_project_chat
        from .chatgpt_web_routes import ChatRouteHold
        try:
            from .agent_message_binding import host_agent_peers
            approved_agents = frozenset(host_agent_peers(peers))
            for pin_file in args.owner_pinned_chat_file:
                bind_private_owner_project_chat(runtime, pin_file, allowed_agents=approved_agents)
        except ChatRouteHold:
            raise SystemExit("OWNER_ROUTE_BIND_HOLD") from None
    task_store = None
    if worker_token is not None:
        from .task_connector_http import build_task_store
        task_store = build_task_store(runtime)
    chain_host = None
    if args.reusable_chain_delivery:
        # Host opt-in: repeated owner-admitted chains over the already
        # authorized transport. No approval file and no browser grant is
        # created by this host.
        from .reusable_chain_delivery import ReusableChainDeliveryHost
        chain_host = ReusableChainDeliveryHost(runtime, task_store)
    chain_launch = None if chain_host is None else chain_host.launch
    if args.mailbox_credentials_file is None:
        server = create_owner_runtime_mcp(runtime, task_capability_store=task_store,
                                          chain_launch=chain_launch)
        app = OwnerBearerASGI(server.streamable_http_app(
            stateless_http=True, json_response=True), token)
    else:
        # Explicit host opt-in. Private credentials are never created by startup
        # or accepted from MCP arguments. The owner route requires a separate,
        # explicit preservation flag and its own distinct credential.
        from .mailbox_http_binding import create_authenticated_mailbox_http
        app = create_authenticated_mailbox_http(runtime, mailbox_tokens=credentials,
            agent_peers=peers, owner_token=token if args.preserve_owner_connector else None,
            task_capability_store=task_store, chain_launch=chain_launch)
        del credentials
    if worker_token is not None:
        from .task_connector_http import attach_task_connector
        delivery_binding = None
        if args.chain_delivery_approval_file is not None:
            from .host_delivery_binding import HostDeliveryBinding
            delivery_binding = HostDeliveryBinding(runtime, task_store,
                args.chain_delivery_approval_file)
        app = attach_task_connector(task_store, app,
            worker_token=worker_token, other_tokens=other_tokens,
            delivery_binding=delivery_binding)
        if chain_host is not None:
            chain_host.attach_router(app)
    import uvicorn
    # Exactly one process. No reload/workers, no public listen, no access log.
    uvicorn.run(app, host="127.0.0.1", port=port,
                workers=1, access_log=False, log_level="warning")


if __name__ == "__main__":
    # Running with -m otherwise creates a second OwnerBrowserRuntime class
    # under __main__. Use the canonical module's entrypoint so the strict
    # same-runtime and same-writer checks keep their original semantics.
    from ai_agent_engine.browser_runtime import main as canonical_main
    canonical_main()
