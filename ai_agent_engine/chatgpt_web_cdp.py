"""Opt-in real-CDP browser transport for WEB-18 (not a live acceptance).

Attaches only to an existing, owner-authenticated Chromium on loopback.
This module never logs in, exports credentials, solves challenges, changes
models, creates projects, retries sends or invokes ChatGPT private APIs.
The exact UI evidence selectors are supplied by the trusted owner and must
be measured against the target UI before any live task is authorized.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import re
from threading import Lock
import time
from typing import Callable, Iterator
from types import MappingProxyType
from urllib.parse import urlsplit

from .chatgpt_web import BrowserTurn
from .chatgpt_web_failures import WebFaultCode, WebPortFault
from .chatgpt_web_sessions import WebAgentProfile
from .core import MAX_PROMPT_CHARS, Message


_PROMPT_SELECTORS = (
    '#prompt-textarea',
    '[data-testid="prompt-textarea"]',
    'div[contenteditable="true"][data-lexical-editor="true"]',
    '[contenteditable="true"][role="textbox"]',
    '[contenteditable="true"]',
)
_SEND_SELECTORS = ('button[data-testid="send-button"]',
                   'button[aria-label="Send prompt"]',
                   'button[aria-label="Send"]')
_ASSISTANT_SELECTOR = '[data-message-author-role="assistant"]'
_STOP_SELECTOR = 'button[data-testid="stop-button"]'
_PORT = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})\Z")
_EXTERNAL_PROJECT = re.compile(r"g-p-[A-Za-z0-9-]{8,100}\Z")
_MODEL_TRIGGER = 'button[aria-label="Select ChatGPT model"]'
_PICKER_ROOT = '[role="menu"],[role="listbox"]'
_THINKING_SLIDER = ('[role="menu"] [role="slider"],'
                    '[role="listbox"] [role="slider"]')
_GPT6_THINKING = {"Instant": "0", "Medium": "1", "High": "2"}


@dataclass(frozen=True, slots=True)
class CDPBrowserConfig:
    """One explicitly pinned existing ChatGPT Project conversation and UI."""

    cdp_endpoint: str
    conversation_url: str
    chatgpt_project_id: str
    model_id: str
    reasoning_effort: str
    project_label_selector: str
    project_label: str
    model_label_selector: str
    model_label: str
    effort_label_selector: str
    effort_label: str
    timeout_seconds: int = 90
    settle_ms: int = 1200
    evidence_mode: str = "static_distinct"

    def __post_init__(self) -> None:
        port = _PORT.fullmatch(self.cdp_endpoint)
        if port is None or not 1024 <= int(port[1]) <= 65535:
            raise ValueError("CDP must be attached to local unprivileged port")
        parsed = urlsplit(self.conversation_url)
        segments = parsed.path.split("/")
        project_segment = segments[2] if len(segments) > 2 and segments[1] == "g" else ""
        project_match = (project_segment == self.chatgpt_project_id or
                         project_segment.startswith(self.chatgpt_project_id + "-"))
        if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment
                or not _EXTERNAL_PROJECT.fullmatch(self.chatgpt_project_id)
                or not project_match
                or not re.search(r"/c/[0-9a-f-]{32,36}\Z", parsed.path)):
            raise ValueError("one exact existing ChatGPT Project chat URL required")
        if (not isinstance(self.model_id, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}", self.model_id)
                or type(self.reasoning_effort) is not str
                or not 1 <= len(self.reasoning_effort) <= 48):
            raise ValueError("invalid trusted UI model/effort pin")
        for selector, label in (
            (self.project_label_selector, self.project_label),
            (self.model_label_selector, self.model_label),
            (self.effort_label_selector, self.effort_label),
        ):
            if (type(selector) is not str or not 1 <= len(selector) <= 200
                    or "\x00" in selector or type(label) is not str
                    or not 1 <= len(label) <= 120 or "\x00" in label):
                raise ValueError("exact trusted browser evidence required")
        if self.model_label_selector == self.effort_label_selector:
            raise ValueError("model and effort need distinct evidence selectors")
        if self.evidence_mode not in ("static_distinct", "gpt6_thinking_picker"):
            raise ValueError("unsupported UI evidence mode")
        if self.model_id == "gpt-6" and self.evidence_mode != "gpt6_thinking_picker":
            raise ValueError("GPT-6 must use independently verified picker evidence")
        if self.evidence_mode == "gpt6_thinking_picker" and (
                self.model_id != "gpt-6" or self.model_label != "GPT-6"
                or self.reasoning_effort not in _GPT6_THINKING
                or self.effort_label != self.reasoning_effort
                or self.model_label_selector != _MODEL_TRIGGER
                or self.effort_label_selector != _THINKING_SLIDER):
            raise ValueError("GPT-6 picker requires exact owner-verified UI pins")
        if (type(self.timeout_seconds) is not int
                or not 10 <= self.timeout_seconds <= 180
                or type(self.settle_ms) is not int
                or not 500 <= self.settle_ms <= 5000):
            raise ValueError("invalid browser observation bounds")


@contextmanager
def _attached_page(config: CDPBrowserConfig) -> Iterator[object]:
    """Disconnect from a user-run Chrome without closing its process/profile."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise WebPortFault(WebFaultCode.AUTH_REQUIRED) from None
    try:
        runtime = sync_playwright().start()
    except Exception:
        raise WebPortFault(WebFaultCode.AUTH_REQUIRED) from None
    page = None
    try:
        browser = runtime.chromium.connect_over_cdp(
            config.cdp_endpoint, timeout=10_000)
        if len(browser.contexts) != 1:
            raise WebPortFault(WebFaultCode.UI_DRIFT)
        page = browser.contexts[0].new_page()
        page.goto(config.conversation_url, wait_until="domcontentloaded",
                  timeout=25_000)
    except WebPortFault:
        runtime.stop()
        raise
    except Exception:
        runtime.stop()
        # Never include browser diagnostics, paths, URLs, page text or cookies.
        raise WebPortFault(WebFaultCode.AUTH_REQUIRED) from None
    try:
        yield page
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass
        runtime.stop()


class CDPBrowserPort:
    """One text turn in a pinned project chat; no implicit or repeated send.

    The caller must maintain a distinct authenticated Chrome profile/CDP port
    per agent and run existing WEB-04/06/07/08/13 gates. This transport never
    grants permission or treats a DOM label as independent provider attestation.
    """

    def __init__(self, profile: WebAgentProfile, config: CDPBrowserConfig, *,
                 open_page: Callable[[CDPBrowserConfig], object] = _attached_page):
        if (type(profile) is not WebAgentProfile
                or type(config) is not CDPBrowserConfig
                or not callable(open_page)):
            raise ValueError("trusted scoped CDP browser configuration required")
        self.profile_key = profile.profile_key
        self.mailbox_key = profile.mailbox_key
        self._config = config
        self._open_page = open_page
        self._in_flight = Lock()

    @staticmethod
    def _one_visible(page, selector: str):
        try:
            locator = page.locator(selector)
            if locator.count() != 1 or not locator.is_visible():
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            return locator
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UI_DRIFT) from None

    @staticmethod
    def _visible_picker(page):
        """Select exactly one visible picker, rejecting ambiguous overlays."""
        try:
            roots = page.locator(_PICKER_ROOT)
            count = roots.count()
            if count > 8:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            visible = [roots.nth(index) for index in range(count)
                       if roots.nth(index).is_visible()]
            if len(visible) > 1:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            return visible[0] if visible else None
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UI_DRIFT) from None

    def _assert_gpt6_picker(self, page) -> None:
        """Independently prove checked model radio and the Thinking slider.

        Only opens the existing picker and closes it with Escape. Never
        selects an option or moves the slider. This proves *UI selection*,
        not the hidden provider execution mode or permission to send.
        """
        expected = self._config.reasoning_effort
        trigger = self._one_visible(page, _MODEL_TRIGGER)
        try:
            if trigger.inner_text(timeout=1500).strip() != expected:
                raise WebPortFault(WebFaultCode.WRONG_MODEL)
            if (trigger.get_attribute("aria-haspopup") not in ("menu", "listbox", "true")
                    or trigger.get_attribute("aria-expanded") not in (None, "false")
                    or self._visible_picker(page) is not None):
                raise WebPortFault(WebFaultCode.UI_DRIFT)
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UI_DRIFT) from None

        opened = False
        try:
            trigger.click(timeout=3500)
            opened = True
            popup = self._visible_picker(page)
            if popup is None:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            radios = popup.locator('[role="menuitemradio"]')
            if not 1 <= radios.count() <= 8:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            selected = [radios.nth(index) for index in range(radios.count())
                        if radios.nth(index).is_visible()
                        and radios.nth(index).get_attribute("aria-checked") == "true"]
            if len(selected) != 1:
                raise WebPortFault(WebFaultCode.WRONG_MODEL)
            if selected[0].inner_text(timeout=1500).strip() != "GPT-6":
                raise WebPortFault(WebFaultCode.WRONG_MODEL)
            slider = self._one_visible(page, _THINKING_SLIDER)
            if (slider.get_attribute("aria-valuemin") != "0"
                    or slider.get_attribute("aria-valuemax") != "2"
                    or slider.get_attribute("aria-valuenow") != _GPT6_THINKING[expected]
                    or slider.get_attribute("aria-orientation") != "horizontal"):
                raise WebPortFault(WebFaultCode.WRONG_MODEL)
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UI_DRIFT) from None
        finally:
            if opened:
                try:
                    page.keyboard.press("Escape")
                    if (self._visible_picker(page) is not None
                            or page.url != self._config.conversation_url
                            or trigger.inner_text(timeout=1500).strip() != expected
                            or trigger.get_attribute("aria-expanded") not in (None, "false")):
                        raise WebPortFault(WebFaultCode.UI_DRIFT)
                except WebPortFault:
                    raise
                except Exception:
                    raise WebPortFault(WebFaultCode.UI_DRIFT) from None

    def _assert_page(self, page, model_id: str) -> None:
        if page.url != self._config.conversation_url:
            raise WebPortFault(WebFaultCode.WRONG_PROJECT)
        if model_id != self._config.model_id:
            raise WebPortFault(WebFaultCode.WRONG_MODEL)
        try:
            project_label = self._one_visible(
                page, self._config.project_label_selector).inner_text(timeout=1500).strip()
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.WRONG_PROJECT) from None
        if project_label != self._config.project_label:
            raise WebPortFault(WebFaultCode.WRONG_PROJECT)
        if self._config.evidence_mode == "gpt6_thinking_picker":
            self._assert_gpt6_picker(page)
            return
        # Two selectors can resolve to *one* DOM button, as the ChatGPT
        # unified Instant/Medium/High picker does. Never count it as two
        # independent attestations of model identity and reasoning effort.
        model = self._one_visible(page, self._config.model_label_selector)
        effort = self._one_visible(page, self._config.effort_label_selector)
        try:
            model_node = model.element_handle(timeout=1500)
            effort_node = effort.element_handle(timeout=1500)
            if model_node is None or effort_node is None:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
            same_node = model_node.evaluate(
                "(model, effort) => model === effort", effort_node)
            if type(same_node) is not bool:
                raise WebPortFault(WebFaultCode.UI_DRIFT)
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UI_DRIFT) from None
        if same_node:
            raise WebPortFault(WebFaultCode.WRONG_MODEL)
        for selector, expected, code in (
            (self._config.project_label_selector, self._config.project_label,
             WebFaultCode.WRONG_PROJECT),
            (self._config.model_label_selector, self._config.model_label,
             WebFaultCode.WRONG_MODEL),
            (self._config.effort_label_selector, self._config.effort_label,
             WebFaultCode.WRONG_MODEL),
        ):
            try:
                label = self._one_visible(page, selector).inner_text(timeout=1500).strip()
            except WebPortFault:
                raise
            except Exception:
                raise WebPortFault(code) from None
            if label != expected:
                raise WebPortFault(code)
        if model_id != self._config.model_id:
            raise WebPortFault(WebFaultCode.WRONG_MODEL)

    def _composer(self, page):
        for selector in _PROMPT_SELECTORS:
            candidate = page.locator(selector)
            try:
                count = candidate.count()
                if count == 1 and candidate.is_visible():
                    return candidate
            except Exception:
                raise WebPortFault(WebFaultCode.UI_DRIFT) from None
        raise WebPortFault(WebFaultCode.AUTH_REQUIRED)

    @staticmethod
    def _send_control(page):
        for selector in _SEND_SELECTORS:
            try:
                candidate = page.locator(selector)
                if candidate.count() == 1 and candidate.is_visible():
                    return candidate
            except Exception:
                raise WebPortFault(WebFaultCode.UI_DRIFT) from None
        raise WebPortFault(WebFaultCode.UI_DRIFT)

    @staticmethod
    def _prompt(messages: tuple[Message, ...]) -> str:
        if (type(messages) is not tuple or len(messages) not in (1, 2)
                or any(type(m) is not Message or type(m.content) is not str
                       or not m.content.strip() or "\x00" in m.content
                       for m in messages)
                or messages[-1].role != "user"
                or (len(messages) == 2 and messages[0].role != "system")
                or sum(len(m.content) for m in messages) > MAX_PROMPT_CHARS):
            raise WebPortFault(WebFaultCode.INVALID_RESPONSE)
        if len(messages) == 1:
            return messages[0].content
        # ChatGPT's composer accepts a user message, not a true system role.
        # Keep a visible, unambiguous distinction, never claim system authority.
        return ("[Approved agent context, text only]\n"
                + messages[0].content + "\n[End context]\n"
                + messages[1].content)

    def complete(self, *, model_id: str,
                 messages: tuple[Message, ...]) -> BrowserTurn:
        if not self._in_flight.acquire(blocking=False):
            raise WebPortFault(WebFaultCode.UNKNOWN_SEND)
        try:
            return self._complete_once(model_id=model_id, messages=messages)
        finally:
            self._in_flight.release()

    def _complete_once(self, *, model_id: str,
                       messages: tuple[Message, ...]) -> BrowserTurn:
        payload = self._prompt(messages)
        if model_id != self._config.model_id:
            raise WebPortFault(WebFaultCode.WRONG_MODEL)
        try:
            with self._open_page(self._config) as page:
                self._assert_page(page, model_id)
                assistant = page.locator(_ASSISTANT_SELECTOR)
                before = assistant.count()
                composer = self._composer(page)
                # Never overwrite a draft left in this exact conversation.
                try:
                    if composer.inner_text(timeout=1500).strip():
                        raise WebPortFault(WebFaultCode.UI_DRIFT)
                except WebPortFault:
                    raise
                except Exception:
                    raise WebPortFault(WebFaultCode.UI_DRIFT) from None
                # Recent ChatGPT UI renders/enables send only *after* typing.
                # A pre-send failure is safe to classify as UI_DRIFT, and any
                # unsubmitted draft is cleared before returning HOLD.
                try:
                    composer.fill(payload, timeout=5000)
                    self._assert_page(page, model_id)
                    send = self._send_control(page)
                except Exception as error:
                    try:
                        composer.fill("", timeout=3000)
                    except Exception:
                        pass
                    if isinstance(error, WebPortFault):
                        raise
                    raise WebPortFault(WebFaultCode.UI_DRIFT) from None
                # No fallback to Enter and no second click under any outcome.
                try:
                    send.click(timeout=5000)
                except Exception:
                    raise WebPortFault(WebFaultCode.UNKNOWN_SEND) from None
                # From this point, an exception means an *uncertain* external
                # effect. Return HOLD to WEB-13/15, never a resend.
                try:
                    reply = assistant.nth(before)
                    reply.wait_for(state="visible", timeout=self._config.timeout_seconds * 1000)
                    deadline = time.monotonic() + self._config.timeout_seconds
                    last = ""
                    stable_since = time.monotonic()
                    saw_running = False
                    while time.monotonic() < deadline:
                        content = reply.inner_text(timeout=2500).strip()
                        if len(content) > 20_000 or "\x00" in content:
                            raise WebPortFault(WebFaultCode.INVALID_RESPONSE)
                        if content != last:
                            last = content
                            stable_since = time.monotonic()
                        running = page.locator(_STOP_SELECTOR)
                        is_running = bool(running.count() and running.is_visible())
                        saw_running |= is_running
                        if (last and saw_running and not is_running
                                and (time.monotonic() - stable_since) * 1000
                                >= self._config.settle_ms):
                            return BrowserTurn(model_id, last)
                        page.wait_for_timeout(250)
                    raise WebPortFault(WebFaultCode.UNKNOWN_SEND)
                except WebPortFault:
                    raise
                except Exception:
                    raise WebPortFault(WebFaultCode.UNKNOWN_SEND) from None
        except WebPortFault:
            raise
        except Exception:
            raise WebPortFault(WebFaultCode.UNKNOWN_SEND) from None


class ScopedCDPBrowserFactory:
    """Pin each agent to one exclusive owner-provisioned Chrome CDP port.

    The trusted owner process provisions one manually authenticated browser
    *profile/process* per scope. It must never reuse ports, project chats or
    browser profiles between agents. No login/profile creation happens here.
    """

    def __init__(self, configs: dict[tuple[str, str, str], CDPBrowserConfig], *,
                 open_page: Callable[[CDPBrowserConfig], object] = _attached_page):
        if (type(configs) is not dict or not configs or not callable(open_page)
                or any(type(key) is not tuple or len(key) != 3
                       or any(type(item) is not str or not item for item in key)
                       or type(value) is not CDPBrowserConfig
                       for key, value in configs.items())):
            raise ValueError("explicit per-agent CDP allocation required")
        if (len({value.cdp_endpoint for value in configs.values()}) != len(configs)
                or len({value.conversation_url for value in configs.values()}) != len(configs)):
            raise ValueError("agent CDP ports and project conversations must be exclusive")
        self._configs = MappingProxyType(dict(configs))
        self._open_page = open_page
        self._registered: set[tuple[str, str, str]] = set()
        self._lock = Lock()

    def __call__(self, profile: WebAgentProfile) -> CDPBrowserPort:
        if type(profile) is not WebAgentProfile:
            raise ValueError("trusted WebAgentProfile required")
        identity = (profile.owner_id, profile.project_id, profile.agent_id)
        with self._lock:
            config = self._configs.get(identity)
            if config is None or identity in self._registered:
                raise ValueError("unknown or already assigned CDP agent scope")
            port = CDPBrowserPort(profile, config, open_page=self._open_page)
            self._registered.add(identity)
            return port
