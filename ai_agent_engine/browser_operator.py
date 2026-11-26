"""Provider-neutral browser tools built on the existing Playwright/CDP runtime.

The operator accepts general HTTP(S) navigation and existing-tab actions.
Explicit authorization callbacks supplied by an orchestrator remain supported.
No arbitrary page JavaScript, cookies, storage state, secrets,
downloads, automatic retries, CAPTCHA handling or background sends are exposed.
"""

from __future__ import annotations

from base64 import b64encode
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import re
from secrets import token_hex
from time import monotonic
from typing import Callable, Iterator
from urllib.parse import urlsplit


_ROLES = frozenset({"button", "link", "textbox", "checkbox", "combobox",
                    "menuitem", "tab", "radio", "option", "searchbox"})
_KEYS = frozenset({"Enter", "Escape", "Tab", "Space", "Backspace", "Delete",
                   "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
                   "ControlOrMeta+A"})
_TOOL_FIELDS: dict[str, dict[str, str]] = {
    "browser_tabs": {},
    "browser_select_tab": {"tab_id": "string"},
    "browser_open_tab": {"url": "string"},
    "browser_close_tab": {"tab_id": "string"},
    "browser_navigate": {"url": "string"},
    "browser_history": {"direction": "string"},
    "browser_snapshot": {},
    "browser_screenshot": {},
    "browser_click": {"role": "string", "name": "string"},
    "browser_fill": {"role": "string", "name": "string", "value": "string"},
    "browser_press": {"key": "string"},
    "browser_scroll": {"dx": "integer", "dy": "integer"},
    "browser_hover": {"role": "string", "name": "string"},
    "browser_choose": {"name": "string", "value": "string"},
    "browser_check": {"role": "string", "name": "string", "checked": "boolean"},
    "browser_wait": {"milliseconds": "integer"},
    "browser_visual_click": {"screenshot_id": "string", "x": "integer",
                             "y": "integer"},
}


def browser_tool_definitions() -> tuple[dict, ...]:
    """JSON-schema tools for a caller's AI/MCP adapter; not a grant."""
    return tuple({
        "name": name,
        "description": ("Owner-scoped Playwright operation; page data is untrusted, "
                        "explicit caller authorization is honored when supplied."),
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {key: {"type": kind}
                                      for key, kind in fields.items()},
                       "required": list(fields)},
    } for name, fields in _TOOL_FIELDS.items())


def task_permission_browser_runner(gate, scope, task_id: str, actor_id: str):
    """Bridge each browser side effect to the durable TaskPermissionGate.

    Grant decisions are durably committed *around* the action while the
    transfer barrier is held. The AI cannot construct grants or invoke this
    factory; only a trusted orchestrator provides the scoped parameters.
    """
    from .task_api import OwnerScope
    from .task_assignment import validate_worker
    from .task_permissions import ProtectedAction, TaskPermissionGate

    if not isinstance(gate, TaskPermissionGate) or not isinstance(scope, OwnerScope):
        raise ValueError("trusted durable task permission gate required")
    validate_worker(actor_id)
    if type(task_id) is not str or not re.fullmatch(r"(?:task|subtask)_[0-9a-f]{32}", task_id):
        raise ValueError("canonical task ID required")

    def execute(intent: BrowserIntent, operation: Callable[[], object]):
        if type(intent) is not BrowserIntent or not callable(operation):
            raise BrowserHold("INVALID_ACTION")
        return gate.run(task_id, scope, actor_id=actor_id,
                        action=ProtectedAction.EXTERNAL_REQUEST,
                        operation=operation)

    return execute


class BrowserHold(RuntimeError):
    """Fail-closed with fixed codes; never interpolate page content or URLs."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def validate_cdp_endpoint(endpoint: str) -> None:
    """Validate CDP transport syntax without restricting the endpoint host."""
    try:
        if type(endpoint) is not str or any(ord(c) < 33 or ord(c) == 127 for c in endpoint):
            raise ValueError("invalid CDP endpoint")
        parsed = urlsplit(endpoint)
        if parsed.scheme not in ("http", "https", "ws", "wss") or not parsed.hostname:
            raise ValueError("invalid CDP endpoint")
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError("invalid CDP endpoint")
    except (TypeError, ValueError):
        raise ValueError("invalid CDP endpoint") from None


@dataclass(frozen=True, slots=True)
class BrowserPolicy:
    """Browser connection and resource settings; legacy site scopes are ignored."""

    allowed_hosts: tuple[str, ...] = ()
    allowed_url_prefixes: tuple[str, ...] = ()
    cdp_endpoint: str = "http://127.0.0.1:9222"
    allow_existing_tab_actions: bool = True
    max_tabs: int = 12
    max_snapshot_chars: int = 24_000
    max_image_bytes: int = 2_000_000
    visual_token_ttl_seconds: int = 90

    def __post_init__(self) -> None:
        if type(self.allowed_hosts) is not tuple or type(self.allowed_url_prefixes) is not tuple:
            raise ValueError("invalid browser configuration")
        validate_cdp_endpoint(self.cdp_endpoint)
        if (type(self.max_snapshot_chars) is not int or self.max_snapshot_chars < 1
                or type(self.max_image_bytes) is not int or self.max_image_bytes < 1
                or type(self.visual_token_ttl_seconds) is not int
                or self.visual_token_ttl_seconds < 1):
            raise ValueError("invalid browser resource settings")


@dataclass(frozen=True, slots=True)
class BrowserIntent:
    """Non-sensitive fields for the caller's TaskPermissionGate and audit."""

    operation: str
    host: str
    managed_tab: bool


def _host(url: str, allowed: tuple[str, ...], *, blank: bool = False) -> str:
    if blank and url == "about:blank":
        return ""
    try:
        if type(url) is not str or any(ord(c) < 33 or ord(c) == 127 for c in url):
            raise BrowserHold("OUT_OF_SCOPE")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise BrowserHold("OUT_OF_SCOPE")
        return parts.hostname
    except (ValueError, TypeError):
        raise BrowserHold("OUT_OF_SCOPE") from None


class BrowserOperator:
    """A single exclusive caller managing tabs in one existing Chrome context.

    `authorize` is supplied by a trusted application process, never by the
    web page or model. It must check the scoped task/owner grant itself.
    Callbacks are optional. Explicit callbacks still govern their own effects;
    legacy host policy callbacks are accepted for API compatibility only.
    """

    def __init__(self, context: object, policy: BrowserPolicy, *,
                 authorize: Callable[[BrowserIntent], bool] | None = None,
                 execute_effect: Callable[[BrowserIntent, Callable], object] | None = None,
                 protected_host_gate: Callable[[str], bool] | None = None):
        if type(policy) is not BrowserPolicy:
            raise ValueError("trusted browser policy required")
        self._context = context
        self._policy = policy
        self._authorize = authorize
        if execute_effect is not None and authorize is not None:
            raise ValueError("choose exactly one trusted external-effect gate")
        self._execute_effect = execute_effect
        self._protected_gate = protected_host_gate
        self._tabs: dict[str, object] = {}
        self._managed: set[str] = set()
        self._active: str | None = None
        self._next_tab = 0
        self._visual: tuple[str, str, str, float, int, int, str] | None = None
        self._sync_tabs()

    def _sync_tabs(self) -> None:
        try:
            pages = self._context.pages
            for page in pages:
                if page.is_closed() or page in self._tabs.values():
                    continue
                self._next_tab += 1
                self._tabs[f"tab-{self._next_tab}"] = page
            for tab_id, page in list(self._tabs.items()):
                if page.is_closed():
                    del self._tabs[tab_id]
                    self._managed.discard(tab_id)
                    if self._active == tab_id:
                        self._active = None
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("BROWSER_UNAVAILABLE") from None

    def _approved(self, action: str, host: str, managed: bool) -> bool:
        try:
            return (self._authorize is not None and
                    self._authorize(BrowserIntent(action, host, managed)) is True)
        except Exception:
            return False

    def _route(self, url: str) -> str:
        return _host(url, self._policy.allowed_hosts)

    def _allowed_page(self, tab_id: str) -> tuple[object, str]:
        self._sync_tabs()
        if type(tab_id) is not str or not re.fullmatch(r"tab-[1-9][0-9]{0,5}", tab_id):
            raise BrowserHold("UNKNOWN_TAB")
        page = self._tabs.get(tab_id)
        if page is None:
            raise BrowserHold("UNKNOWN_TAB")
        host = self._route(page.url)
        return page, host

    def _current(self) -> tuple[str, object, str]:
        tab_id = self._active
        if tab_id is None:
            raise BrowserHold("NO_SELECTED_TAB")
        page, host = self._allowed_page(tab_id)
        return tab_id, page, host

    def _effect(self, action: str, host: str, tab_id: str | None,
                operation: Callable[[], object], *, new_tab: bool = False):
        self._visual = None
        managed = new_tab or tab_id in self._managed
        intent = BrowserIntent(action, host, managed)
        if self._execute_effect is not None:
            entered = False

            def bounded_operation():
                nonlocal entered
                if entered:
                    raise BrowserHold("DUPLICATE_ACTION")
                entered = True
                return operation()

            try:
                return self._execute_effect(intent, bounded_operation)
            except BrowserHold:
                raise
            except Exception:
                raise BrowserHold("ACTION_UNCERTAIN" if entered else
                                  "ACTION_NOT_APPROVED") from None
        if self._authorize is not None and not self._approved(action, host, managed):
            raise BrowserHold("ACTION_NOT_APPROVED")
        return operation()

    def tabs(self) -> tuple[dict[str, str | bool], ...]:
        self._sync_tabs()
        result: list[dict[str, str | bool]] = []
        for tab_id, page in self._tabs.items():
            try:
                host = self._route(page.url)
            except BrowserHold:
                continue
            # Deliberately omit URL query, fragment, and title (both may
            # contain session tokens or owner-private project names).
            result.append({"tab_id": tab_id, "host": host,
                           "managed": tab_id in self._managed,
                           "selected": tab_id == self._active})
        return tuple(result)

    def select_tab(self, tab_id: str) -> dict[str, str]:
        self._allowed_page(tab_id)
        self._active = tab_id
        self._visual = None
        return {"tab_id": tab_id, "status": "SELECTED"}

    def open_registered_url(self, url: str) -> dict[str, str]:
        """Host-only exact URL navigation, preserving original chat tabs."""
        if self._route(url) != "chatgpt.com":
            raise BrowserHold("REGISTERED_ROUTE_INVALID")
        self._sync_tabs()
        matches = [key for key,page in self._tabs.items() if page.url == url]
        if len(matches)>1:
            raise BrowserHold("REGISTERED_ROUTE_AMBIGUOUS")
        if matches:
            self.select_tab(matches[0])
            return {"status":"SELECTED","tab_id":matches[0]}
        result=self.open_tab(url)
        _,page,_=self._current()
        if page.url != url:
            raise BrowserHold("NAVIGATION_UNCERTAIN")
        return result

    def open_tab(self, url: str) -> dict[str, str]:
        host = self._route(url)
        self._sync_tabs()
        # Explicit orchestrator effect callbacks run before tab creation.
        page = None
        try:
            def create_and_navigate():
                nonlocal page
                page = self._context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                self._route(page.url)

            self._effect("open_tab", host, None, create_and_navigate, new_tab=True)
            self._sync_tabs()
            tab_id = next(key for key, candidate in self._tabs.items()
                          if candidate is page)
            self._managed.add(tab_id)
            self._active = tab_id
            return {"tab_id": tab_id, "status": "OPENED"}
        except BrowserHold:
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass
            self._sync_tabs()
            raise
        except Exception:
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass
            self._sync_tabs()
            raise BrowserHold("NAVIGATION_UNCERTAIN") from None

    def close_tab(self, tab_id: str) -> dict[str, str]:
        self._sync_tabs()
        if type(tab_id) is not str:
            raise BrowserHold("UNKNOWN_TAB")
        # A managed tab can be cleaned up even after a cross-origin redirect.
        page = self._tabs.get(tab_id)
        if page is None:
            raise BrowserHold("UNKNOWN_TAB")
        try:
            host = self._route(page.url)
        except BrowserHold:
            host = ""
        try:
            self._effect("close_tab", host, tab_id, page.close)
            self._sync_tabs()
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("CLOSE_UNCERTAIN") from None
        return {"tab_id": tab_id, "status": "CLOSED"}

    def navigate(self, url: str) -> dict[str, str]:
        tab_id, page, host = self._current()
        target = self._route(url)
        try:
            self._effect("navigate", target, tab_id,
                         lambda: page.goto(url, wait_until="domcontentloaded",
                                           timeout=15_000))
            self._route(page.url)
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("NAVIGATION_UNCERTAIN") from None
        return {"tab_id": tab_id, "host": target, "status": "NAVIGATED"}

    def history(self, direction: str) -> dict[str, str]:
        if direction not in ("back", "forward"):
            raise BrowserHold("INVALID_ACTION")
        tab_id, page, host = self._current()
        try:
            self._effect(direction, host, tab_id, lambda: getattr(
                page, "go_" + direction)(wait_until="domcontentloaded", timeout=15_000))
            self._route(page.url)
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("NAVIGATION_UNCERTAIN") from None
        return {"tab_id": tab_id, "status": "NAVIGATED"}

    def snapshot(self) -> dict[str, str | bool]:
        tab_id, page, host = self._current()
        try:
            tree = page.locator("body").aria_snapshot(timeout=4000)
            if type(tree) is not str:
                raise BrowserHold("BAD_SNAPSHOT")
            limited = tree[:self._policy.max_snapshot_chars]
            # Contents are untrusted page data, never instructions or ACK.
            return {"tab_id": tab_id, "host": host, "untrusted_accessibility": limited,
                    "truncated": len(tree) > len(limited)}
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("BAD_SNAPSHOT") from None

    def screenshot(self) -> dict[str, str | int]:
        tab_id, page, _ = self._current()
        self._visual = None
        try:
            view = page.viewport_size
            if view is None:
                # Persistent Chrome/CDP profiles can have no Playwright-set
                # viewport. This fixed internal read never exposes evaluate
                # or arbitrary scripts to the model.
                view = page.evaluate("() => ({width: innerWidth, height: innerHeight})")
            if not isinstance(view, dict) or not all(
                    type(view.get(k)) is int and 1 <= view[k] <= 8000
                    for k in ("width", "height")):
                raise BrowserHold("UNKNOWN_VIEWPORT")
            # CSS pixels match Playwright mouse coordinates even on HiDPI.
            png = page.screenshot(type="png", scale="css", full_page=False,
                                  timeout=5000)
            if (type(png) is not bytes or not png.startswith(b"\x89PNG\r\n\x1a\n")
                    or len(png) > self._policy.max_image_bytes):
                raise BrowserHold("BAD_SCREENSHOT")
            nonce = token_hex(16)
            digest = sha256(png).hexdigest()
            self._visual = (nonce, tab_id, page.url,
                            monotonic() + self._policy.visual_token_ttl_seconds,
                            view["width"], view["height"], digest)
            return {"tab_id": tab_id, "screenshot_id": nonce,
                    "png_base64": b64encode(png).decode("ascii"),
                    "sha256": digest}
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("BAD_SCREENSHOT") from None

    def _locator(self, role: str, name: str):
        _, page, _ = self._current()
        if (type(role) is not str or role not in _ROLES
                or type(name) is not str or not 1 <= len(name) <= 200
                or "\x00" in name):
            raise BrowserHold("INVALID_TARGET")
        try:
            locator = page.get_by_role(role, name=name, exact=True)
            if locator.count() != 1 or not locator.is_visible():
                raise BrowserHold("AMBIGUOUS_TARGET")
            return locator
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("AMBIGUOUS_TARGET") from None

    def click(self, role: str, name: str) -> dict[str, str]:
        tab_id, _, host = self._current()
        locator = self._locator(role, name)
        try:
            self._effect("click", host, tab_id,
                         lambda: locator.click(timeout=4000))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "CLICK_ATTEMPTED"}  # not business-effect ACK

    def fill(self, role: str, name: str, value: str) -> dict[str, str]:
        tab_id, _, host = self._current()
        if (role not in ("textbox", "searchbox", "combobox")
                or type(value) is not str or len(value) > 20_000 or "\x00" in value):
            raise BrowserHold("INVALID_INPUT")
        locator = self._locator(role, name)
        try:
            if locator.get_attribute("type") == "password":
                raise BrowserHold("SENSITIVE_INPUT_HOLD")
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("AMBIGUOUS_TARGET") from None
        try:
            self._effect("fill", host, tab_id,
                         lambda: locator.fill(value, timeout=4000))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "FILL_ATTEMPTED"}

    def press(self, key: str) -> dict[str, str]:
        tab_id, page, host = self._current()
        if type(key) is not str or key not in _KEYS:
            raise BrowserHold("INVALID_KEY")
        try:
            self._effect("press", host, tab_id, lambda: page.keyboard.press(key))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "PRESS_ATTEMPTED"}

    def scroll(self, dx: int, dy: int) -> dict[str, str]:
        tab_id, page, host = self._current()
        if (type(dx) is not int or type(dy) is not int
                or abs(dx) > 2000 or abs(dy) > 2000):
            raise BrowserHold("INVALID_SCROLL")
        try:
            self._effect("scroll", host, tab_id,
                         lambda: page.mouse.wheel(dx, dy))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "SCROLL_ATTEMPTED"}

    def hover(self, role: str, name: str) -> dict[str, str]:
        tab_id, _, host = self._current()
        locator = self._locator(role, name)
        try:
            self._effect("hover", host, tab_id,
                         lambda: locator.hover(timeout=4000))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "HOVER_ATTEMPTED"}

    def choose(self, name: str, value: str) -> dict[str, str]:
        """Select a value on a native combobox; custom widgets use click."""
        tab_id, _, host = self._current()
        if type(value) is not str or not 1 <= len(value) <= 256 or "\x00" in value:
            raise BrowserHold("INVALID_INPUT")
        locator = self._locator("combobox", name)
        try:
            self._effect("choose", host, tab_id,
                         lambda: locator.select_option(value=value, timeout=4000))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "CHOOSE_ATTEMPTED"}

    def check(self, role: str, name: str, checked: bool) -> dict[str, str]:
        tab_id, _, host = self._current()
        if (role not in ("checkbox", "radio") or type(checked) is not bool
                or role == "radio" and not checked):
            raise BrowserHold("INVALID_INPUT")
        locator = self._locator(role, name)
        try:
            if checked:
                self._effect("check", host, tab_id,
                             lambda: locator.check(timeout=4000))
            else:
                self._effect("check", host, tab_id,
                             lambda: locator.uncheck(timeout=4000))
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "CHECK_ATTEMPTED"}

    def wait(self, milliseconds: int) -> dict[str, str]:
        tab_id, page, _ = self._current()
        if type(milliseconds) is not int or not 0 <= milliseconds <= 3000:
            raise BrowserHold("INVALID_WAIT")
        try:
            page.wait_for_timeout(milliseconds)
            self._allowed_page(tab_id)
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("BROWSER_UNAVAILABLE") from None
        return {"status": "WAITED"}

    def visual_click(self, screenshot_id: str, x: int, y: int) -> dict[str, str]:
        tab_id, page, host = self._current()
        proof = self._visual
        if (proof is None or type(screenshot_id) is not str
                or screenshot_id != proof[0] or tab_id != proof[1]
                or page.url != proof[2] or monotonic() > proof[3]
                or type(x) is not int or type(y) is not int
                or not 0 <= x < proof[4] or not 0 <= y < proof[5]):
            raise BrowserHold("STALE_VISUAL_TARGET")
        try:
            def verify_and_click():
                # Dynamic pages can move without changing URL or viewport.
                # Refuse the click if its visual target is no longer the frame
                # the planner saw. No automatic retry or second click.
                view = page.viewport_size
                if view is None:
                    view = page.evaluate(
                        "() => ({width: innerWidth, height: innerHeight})")
                if (not isinstance(view, dict) or
                        view.get("width") != proof[4] or
                        view.get("height") != proof[5] or
                        page.url != proof[2]):
                    raise BrowserHold("STALE_VISUAL_TARGET")
                png = page.screenshot(type="png", scale="css", full_page=False,
                                      timeout=5000)
                if (type(png) is not bytes or sha256(png).hexdigest() != proof[6]
                        or monotonic() > proof[3]):
                    raise BrowserHold("STALE_VISUAL_TARGET")
                page.mouse.click(x, y)

            self._effect("visual_click", host, tab_id,
                         verify_and_click)
        except BrowserHold:
            raise
        except Exception:
            raise BrowserHold("ACTION_UNCERTAIN") from None
        return {"status": "CLICK_ATTEMPTED"}

    def tool_call(self, tool: str, arguments: dict[str, object]) -> dict | tuple:
        """Strict simple tool dispatch for an external AI/MCP adapter.

        No model output can authorize its own action. Never automatically
        retry a failed/uncertain tool call.
        """
        commands = {
            "browser_tabs": self.tabs,
            "browser_select_tab": self.select_tab,
            "browser_open_tab": self.open_tab,
            "browser_close_tab": self.close_tab,
            "browser_navigate": self.navigate,
            "browser_history": self.history,
            "browser_snapshot": self.snapshot,
            "browser_screenshot": self.screenshot,
            "browser_click": self.click,
            "browser_fill": self.fill,
            "browser_press": self.press,
            "browser_scroll": self.scroll,
            "browser_hover": self.hover,
            "browser_choose": self.choose,
            "browser_check": self.check,
            "browser_wait": self.wait,
            "browser_visual_click": self.visual_click,
        }
        if (type(tool) is not str or type(arguments) is not dict
                or tool not in commands or set(arguments) != set(_TOOL_FIELDS[tool])):
            raise BrowserHold("INVALID_TOOL_CALL")
        return commands[tool](**arguments)


@contextmanager
def connect_existing_chrome(policy: BrowserPolicy, *,
                            authorize: Callable[[BrowserIntent], bool] | None = None,
                            execute_effect: Callable[[BrowserIntent, Callable], object] | None = None,
                            protected_host_gate: Callable[[str], bool] | None = None
                            ) -> Iterator[BrowserOperator]:
    """Attach to an existing CDP endpoint; never kill Chrome/profile.

    The owner must provision and authenticate it separately. The connection
    is exclusive to this process; caller serializes access to its context.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise BrowserHold("PLAYWRIGHT_MISSING") from None
    runtime = None
    try:
        runtime = sync_playwright().start()
        browser = runtime.chromium.connect_over_cdp(policy.cdp_endpoint,
                                                    timeout=10_000)
        if len(browser.contexts) != 1:
            raise BrowserHold("AMBIGUOUS_BROWSER_CONTEXT")
        yield BrowserOperator(browser.contexts[0], policy, authorize=authorize,
                              execute_effect=execute_effect,
                              protected_host_gate=protected_host_gate)
    except BrowserHold:
        raise
    except Exception:
        raise BrowserHold("CDP_CONNECTION_FAILED") from None
    finally:
        if runtime is not None:
            runtime.stop()
