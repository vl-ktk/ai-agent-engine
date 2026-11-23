"""Trusted in-process owner TaskInbox -> scoped browser MCP attachment.

Use from the *same* process that already owns the durable SQLiteTaskStore.
This module does not open a second database, grant new permissions, start
Chrome/CDP or expose an unauthenticated network listener. An authenticated
caller supplies an existing RUNNING task assignment and a preapproved URL
policy. A remote MCP transport must independently authenticate its callers.
"""
from __future__ import annotations

from typing import Callable, ContextManager

from .browser_chatgpt_mcp import create_browser_chatgpt_mcp
from .browser_operator import (
    BrowserHold, BrowserIntent, BrowserPolicy, connect_existing_chrome,
)
from .task_api import OwnerScope, TaskInbox
from .task_assignment import WorkspaceRoot, validate_worker, validate_workspace_name
from .task_browser_tools import TaskBrowserTools, scoped_task_browser_tools
from .task_permissions import TaskPermissionGate
from .task_state import TaskState


def bind_owner_browser_session(
        inbox: TaskInbox, scope: OwnerScope, *, task_id: str, worker_id: str,
        permission_gate: TaskPermissionGate, policy: BrowserPolicy,
        browser_lock_root: WorkspaceRoot, browser_lock_name: str,
        connect: Callable = connect_existing_chrome,
        protected_host_gate: Callable[[str], bool] | None = None,
        ) -> Callable[[], ContextManager[TaskBrowserTools]]:
    """Return a lazy browser session factory tied to ONE existing SQLite writer.

    No HTTP request, MCP tool argument, task prompt or model output may
    construct this trusted binding. The existing durable grants are reused,
    never minted here. Session entry and every tool call independently
    revalidate the task's RUNNING state and immutable worker assignment.
    """
    if (not isinstance(inbox, TaskInbox) or not inbox.durable
            or not isinstance(scope, OwnerScope)
            or not isinstance(permission_gate, TaskPermissionGate)
            or permission_gate.inbox is not inbox
            or type(policy) is not BrowserPolicy
            or not policy.allowed_url_prefixes
            or not isinstance(browser_lock_root, WorkspaceRoot)
            or not callable(connect)
            or (protected_host_gate is not None
                and not callable(protected_host_gate))):
        raise BrowserHold("UNTRUSTED_TASK_SESSION")
    validate_worker(worker_id)
    validate_workspace_name(browser_lock_name)
    assignment = inbox.get_assignment(task_id, scope)
    if (assignment is None or assignment.worker_id != worker_id
            or inbox.state(task_id, scope) is not TaskState.RUNNING):
        raise BrowserHold("TASK_NOT_RUNNING")

    def factory() -> ContextManager[TaskBrowserTools]:
        # Reuse the *same* TaskInbox and its one SQLite connection. Never
        # invoke SQLiteTaskStore(...) here or sidestep the profile flock.
        return scoped_task_browser_tools(
            inbox, scope, task_id=task_id, worker_id=worker_id,
            gate=permission_gate, policy=policy,
            browser_lock_root=browser_lock_root,
            browser_lock_name=browser_lock_name,
            connect=connect, protected_host_gate=protected_host_gate)

    return factory


def create_inprocess_owner_browser_mcp(
        inbox: TaskInbox, scope: OwnerScope, *, task_id: str, worker_id: str,
        permission_gate: TaskPermissionGate, policy: BrowserPolicy,
        browser_lock_root: WorkspaceRoot, browser_lock_name: str,
        connect: Callable = connect_existing_chrome,
        protected_host_gate: Callable[[str], bool] | None = None):
    """Create the 17-tool MCP server bound to an ALREADY OPEN owner task store.

    This only creates an in-process tool surface, not a public or private
    listener. The host must supply caller authentication and consent before
    routing MCP requests; never expose this directly to untrusted clients.
    """
    factory = bind_owner_browser_session(
        inbox, scope, task_id=task_id, worker_id=worker_id,
        permission_gate=permission_gate, policy=policy,
        browser_lock_root=browser_lock_root,
        browser_lock_name=browser_lock_name,
        connect=connect, protected_host_gate=protected_host_gate)
    return create_browser_chatgpt_mcp(factory)
