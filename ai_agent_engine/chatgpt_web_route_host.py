"""WEB-18: trusted in-process host binding of an already verified Project chat.

This entry point is deliberately NOT an MCP tool or HTTP endpoint. The host
supplies a private owner-pinned route, the already running OwnerBrowserRuntime
and its existing single SQLite writer. No navigation, Send, chat-body reads,
new SQLite connection, or browser-profile modifications are performed.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import time
from pathlib import Path
from typing import Callable, ContextManager, Iterator

from .browser_runtime import OwnerBrowserRuntime, private_file
from .mailbox_http_binding import LEGACY_MAILBOX_AGENTS, validated_mailbox_agents
from .chatgpt_web_route_capture import (
    BrowserRouteCaptureHold, BrowserVerifiedRouteCapture, PinnedProjectChat,
)
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRoute, ChatRouteHold
from .task_assignment import WorkspaceBusy


@contextmanager
def _existing_cdp_browser(endpoint: str) -> Iterator[object]:
    """Read-only attachment to existing owner Chromium; never launch a profile."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise BrowserRouteCaptureHold("PLAYWRIGHT_MISSING") from None
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(endpoint, timeout=10_000)
            # Closing Playwright's CDP connection must not close original tabs.
            yield browser
    except ChatRouteHold:
        raise
    except Exception:
        raise BrowserRouteCaptureHold("OWNER_BROWSER_UNAVAILABLE") from None


@contextmanager
def _owner_project_capture(
    runtime: OwnerBrowserRuntime, pin: PinnedProjectChat, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
    allowed_agents: frozenset[str] = LEGACY_MAILBOX_AGENTS,
) -> Iterator[BrowserVerifiedRouteCapture]:
    """Reuse the owner scope, browser lease and existing SQLite writer."""
    if (type(runtime) is not OwnerBrowserRuntime
            or type(pin) is not PinnedProjectChat
            or not callable(connect)):
        raise BrowserRouteCaptureHold("TRUSTED_ROUTE_HOST_REQUIRED")
    try:
        allowed_agents = validated_mailbox_agents(allowed_agents)
    except ValueError:
        raise BrowserRouteCaptureHold("UNTRUSTED_PROJECT_PIN") from None
    if (pin.owner_id != runtime.scope.owner_id
            or pin.project_id != runtime.project_id
            or pin.project_id not in runtime.scope.project_ids
            or pin.agent_id not in allowed_agents):
        raise BrowserRouteCaptureHold("UNTRUSTED_PROJECT_PIN")
    if runtime._busy or runtime.status()["status"] != "IDLE":
        raise BrowserRouteCaptureHold("BROWSER_TASK_ACTIVE")
    try:
        lease = runtime.lock_root.acquire(runtime.lock_name)
    except WorkspaceBusy:
        raise BrowserRouteCaptureHold("BROWSER_BUSY") from None
    except Exception:
        raise BrowserRouteCaptureHold("BROWSER_LEASE_UNAVAILABLE") from None
    try:
        # Recheck after acquiring the cross-process browser lease.
        if runtime._busy or runtime.status()["status"] != "IDLE":
            raise BrowserRouteCaptureHold("BROWSER_TASK_ACTIVE")
        try:
            with connect(runtime.policy.cdp_endpoint) as browser:
                # Same connection and RLock as the live runtime / MessageBus.
                routes = ChatGPTProjectRouteRegistry(
                    runtime.inbox._store._db(), runtime.inbox._lock,
                    owner_id=runtime.scope.owner_id,
                    project_id=runtime.project_id,
                    chatgpt_project_id=pin.chatgpt_project_id,
                    allowed_agents=allowed_agents,
                )
                yield BrowserVerifiedRouteCapture(routes, browser)
        except ChatRouteHold:
            raise
        except Exception:
            raise BrowserRouteCaptureHold("ROUTE_BIND_UNAVAILABLE") from None
    finally:
        lease.close()


def bind_existing_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin: PinnedProjectChat, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
    allowed_agents: frozenset[str] = LEGACY_MAILBOX_AGENTS,
) -> ChatRoute:
    """Bind only a verified initial private owner-pinned chat."""
    with _owner_project_capture(runtime, pin, connect=connect,
                                allowed_agents=allowed_agents) as capture:
        return capture.bind_initial(pin)


def require_no_live_worker_grants(db, owner_id, project_id, agent_id):
    """Caller holds the existing writer lock; never revoke or delete grants."""
    # A completed, revoked or expired grant cannot execute unfinished
    # work in the old conversation. A live grant must be resolved by
    # the owner first; never silently revoke or redispatch it.
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='ae_task_capabilities'"
    ).fetchone():
        raise BrowserRouteCaptureHold("WORKER_GRANT_STATE_UNAVAILABLE")
    if db.execute(
        """SELECT 1 FROM ae_task_capabilities
           WHERE owner_id=? AND project_id=? AND agent_id=?
             AND completed_at IS NULL AND revoked=0 AND expires_at>?
           LIMIT 1""",
        (owner_id, project_id, agent_id,
         time.time()),
    ).fetchone():
        raise BrowserRouteCaptureHold("WORKER_GRANT_ACTIVE")


def require_current_rotation_checkpoint(db, lock, pin, active, *,
                                        expected_conversation_id, expected_revision,
                                        checkpoints, principal, checkpoint_id, source_sha256):
    """Validate the trusted checkpoint on the existing writer before route CAS."""
    from .chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
    from .agent_message_bus import MessagePrincipal
    if (type(checkpoints) is not SendCheckpointStore
            or type(principal) is not MessagePrincipal
            or checkpoints._db is not db or checkpoints._lock is not lock
            or checkpoints._scope != (pin.owner_id, pin.project_id)
            or checkpoints._host.resolver._routes.chatgpt_project_id != pin.chatgpt_project_id
            or (principal.owner_id, principal.project_id, principal.agent_id)
               != (pin.owner_id, pin.project_id, pin.agent_id)):
        raise BrowserRouteCaptureHold("CHECKPOINT_SCOPE_DENIED")
    try:
        cp = checkpoints.assert_current(principal, checkpoint_id, source_sha256=source_sha256)
    except CheckpointHold as exc:
        raise BrowserRouteCaptureHold(str(exc)) from None
    if (cp.route_revision != expected_revision or active.revision != expected_revision
            or active.conversation_id != expected_conversation_id):
        raise BrowserRouteCaptureHold("CHECKPOINT_STALE")
    return cp


def rotate_existing_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin: PinnedProjectChat, *,
    expected_conversation_id: str, expected_revision: int, rotation_key: str,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
    allowed_agents: frozenset[str] = LEGACY_MAILBOX_AGENTS,
    checkpoints=None, principal=None, checkpoint_id: str | None = None,
    source_sha256: str | None = None,
) -> ChatRoute:
    """Trusted host only: rotate a verified successor, without creating a chat.

    The successor pin and predecessor revision come from the authorized
    creation/owner host, not a title, a guessed URL or MCP client arguments.
    The existing browser lease and writer lock serialize the live grant check
    and registry CAS. No task, result or historical route is deleted.
    The optional checkpoint contract is all-or-none and uses that same writer.
    A stale checkpoint cannot authorize a new CAS. A verified checkpoint binding
    makes scoped context available to a subsequently dispatched worker; this
    does not issue grants, create a chat or send a message.
    """
    from .chatgpt_web_send_checkpoint import SendCheckpointStore, CheckpointHold
    from .agent_message_bus import MessagePrincipal

    checkpoint_args = (checkpoints, principal, checkpoint_id, source_sha256)
    bound = any(value is not None for value in checkpoint_args)
    if bound and (any(value is None for value in checkpoint_args)
                  or type(checkpoints) is not SendCheckpointStore
                  or type(principal) is not MessagePrincipal):
        raise BrowserRouteCaptureHold("CHECKPOINT_SCOPE_DENIED")
    with _owner_project_capture(runtime, pin, connect=connect,
                                allowed_agents=allowed_agents) as capture:
        with runtime.inbox._lock:
            db = runtime.inbox._store._db()
            active = capture._routes.active(agent_id=pin.agent_id)
            if active.chatgpt_project_id != pin.chatgpt_project_id:
                raise BrowserRouteCaptureHold("UNTRUSTED_PROJECT_PIN")
            require_no_live_worker_grants(db, runtime.scope.owner_id,
                                          runtime.project_id, pin.agent_id)
            if bound:
                require_current_rotation_checkpoint(
                    db, runtime.inbox._lock, pin, active,
                    expected_conversation_id=expected_conversation_id,
                    expected_revision=expected_revision, checkpoints=checkpoints,
                    principal=principal, checkpoint_id=checkpoint_id,
                    source_sha256=source_sha256)
                from .chatgpt_web_send_rotation import SendChatRotation, RotationHold
                observation = capture._observe(pin)
                try:
                    return SendChatRotation(checkpoints).bind_verified_successor(
                        principal, checkpoint_id, source_sha256=source_sha256,
                        observation=observation, rotation_key=rotation_key)
                except RotationHold as exc:
                    raise BrowserRouteCaptureHold(str(exc)) from None
            return capture.rotate(
                pin, expected_conversation_id=expected_conversation_id,
                expected_revision=expected_revision, rotation_key=rotation_key,
            )


def bind_private_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin_file: str | Path, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
    allowed_agents: frozenset[str] = LEGACY_MAILBOX_AGENTS,
) -> ChatRoute:
    """Owner-host startup hook; read pin only from pre-existing private 0600 file.

    The owner/project identity comes from the authenticated host configuration,
    never from the pin file or an MCP request. Invalid input is a sanitized HOLD.
    Do not expose this function through HTTP/MCP to arbitrary callers.
    """
    if type(runtime) is not OwnerBrowserRuntime or not isinstance(pin_file, (str, Path)):
        raise BrowserRouteCaptureHold("TRUSTED_ROUTE_HOST_REQUIRED")
    try:
        record = json.loads(private_file(Path(pin_file)))
        if (type(record) is not dict
                or set(record) != {"agent_id", "chatgpt_project_id", "direct_url"}
                or any(type(value) is not str for value in record.values())):
            raise ValueError("private route structure")
        pin = PinnedProjectChat(
            owner_id=runtime.scope.owner_id,
            project_id=runtime.project_id,
            agent_id=record["agent_id"],
            chatgpt_project_id=record["chatgpt_project_id"],
            direct_url=record["direct_url"],
        )
    except (OSError, ValueError, TypeError, UnicodeError):
        raise BrowserRouteCaptureHold("PRIVATE_ROUTE_PIN_INVALID") from None
    return bind_existing_owner_project_chat(runtime, pin, connect=connect,
                                            allowed_agents=allowed_agents)


def rotate_private_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin_file: str | Path, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
    allowed_agents: frozenset[str] = LEGACY_MAILBOX_AGENTS,
) -> ChatRoute:
    """Read a pre-existing private successor pin with its exact CAS baseline.

    This is a host entry point, not an MCP tool. It does not acquire the pin
    from a model, create a new chat, or update permissions.
    """
    if type(runtime) is not OwnerBrowserRuntime or not isinstance(pin_file, (str, Path)):
        raise BrowserRouteCaptureHold("TRUSTED_ROUTE_HOST_REQUIRED")
    try:
        record = json.loads(private_file(Path(pin_file)))
        if (type(record) is not dict
                or set(record) != {"agent_id", "chatgpt_project_id", "direct_url",
                                   "expected_conversation_id", "expected_revision",
                                   "rotation_key"}
                or type(record["expected_revision"]) is not int
                or any(type(value) is not str for key, value in record.items()
                       if key != "expected_revision")):
            raise ValueError("private successor structure")
        pin = PinnedProjectChat(
            owner_id=runtime.scope.owner_id,
            project_id=runtime.project_id,
            agent_id=record["agent_id"],
            chatgpt_project_id=record["chatgpt_project_id"],
            direct_url=record["direct_url"],
        )
    except (OSError, ValueError, TypeError, UnicodeError):
        raise BrowserRouteCaptureHold("PRIVATE_ROUTE_PIN_INVALID") from None
    return rotate_existing_owner_project_chat(
        runtime, pin, expected_conversation_id=record["expected_conversation_id"],
        expected_revision=record["expected_revision"],
        rotation_key=record["rotation_key"], connect=connect,
        allowed_agents=allowed_agents,
    )
