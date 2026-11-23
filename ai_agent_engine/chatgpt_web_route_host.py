"""WEB-18: trusted in-process host binding of an already verified Project chat.

This entry point is deliberately NOT an MCP tool or HTTP endpoint. The host
supplies a private owner-pinned route, the already running OwnerBrowserRuntime
and its existing single SQLite writer. No navigation, Send, chat-body reads,
new SQLite connection, or browser-profile modifications are performed.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
from typing import Callable, ContextManager, Iterator

from .browser_runtime import OwnerBrowserRuntime, private_file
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
    except BrowserRouteCaptureHold:
        raise
    except Exception:
        raise BrowserRouteCaptureHold("OWNER_BROWSER_UNAVAILABLE") from None


def bind_existing_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin: PinnedProjectChat, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
) -> ChatRoute:
    """Bind one server-pinned, already-open chat on the existing TaskInbox writer.

    Call only from trusted owner host code after obtaining the pin from private
    configuration. Never construct a pin from MCP/client/model arguments.
    An active browser task, wrong owner/project/policy or busy profile fails
    closed. Existing browser tabs remain untouched. An identical re-bind is
    idempotent; a changed chat must use the separately checked CAS rotation.
    """
    if (type(runtime) is not OwnerBrowserRuntime
            or type(pin) is not PinnedProjectChat
            or not callable(connect)):
        raise BrowserRouteCaptureHold("TRUSTED_ROUTE_HOST_REQUIRED")
    if (pin.owner_id != runtime.scope.owner_id
            or pin.project_id != runtime.project_id
            or pin.project_id not in runtime.scope.project_ids
            or pin.agent_id not in ("gpt1", "gpt2")):
        raise BrowserRouteCaptureHold("UNTRUSTED_PROJECT_PIN")
    project_root = "https://chatgpt.com/g/" + pin.chatgpt_project_id
    if ("chatgpt.com" not in runtime.policy.allowed_hosts
            or not any(
                prefix.startswith(project_root)
                and prefix[len(project_root):len(project_root)+1] in ("", "-", "/")
                and pin.direct_url.startswith(prefix)
                for prefix in runtime.policy.allowed_url_prefixes
            )):
        raise BrowserRouteCaptureHold("PROJECT_BROWSER_SCOPE_DENIED")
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
                    allowed_agents=frozenset(("gpt1", "gpt2")),
                )
                return BrowserVerifiedRouteCapture(routes, browser).bind_initial(pin)
        except ChatRouteHold:
            raise
        except Exception:
            raise BrowserRouteCaptureHold("ROUTE_BIND_UNAVAILABLE") from None
    finally:
        lease.close()


def bind_private_owner_project_chat(
    runtime: OwnerBrowserRuntime, pin_file: str | Path, *,
    connect: Callable[[str], ContextManager[object]] = _existing_cdp_browser,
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
    return bind_existing_owner_project_chat(runtime, pin, connect=connect)
