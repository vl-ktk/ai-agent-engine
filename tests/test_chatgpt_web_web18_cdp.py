"""WEB-18: transport-only UI observations; no browser login or real sends."""

from contextlib import contextmanager
from itertools import count
import unittest
from unittest.mock import patch

from ai_agent_engine.chatgpt_web_cdp import (
    CDPBrowserConfig, CDPBrowserPort, ScopedCDPBrowserFactory,
)
from ai_agent_engine.chatgpt_web import ChatGPTWebConfig
from ai_agent_engine.chatgpt_web_failures import WebFaultCode, WebPortFault
from ai_agent_engine.chatgpt_web_sessions import (
    WebAgentIdentity, WebAgentProfile, WebAgentSessionRegistry,
)
from ai_agent_engine.core import AgentRole, Message


PROJECT = "g-p-1234567890abcdef"
CHAT = "https://chatgpt.com/g/" + PROJECT + "/c/12345678-1234-1234-1234-123456789abc"


def config(**overrides):
    values = {
        "cdp_endpoint": "http://127.0.0.1:9222",
        "conversation_url": CHAT,
        "chatgpt_project_id": PROJECT,
        "model_id": "gpt-test",
        "reasoning_effort": "High",
        "project_label_selector": "[data-testid=project-label]",
        "project_label": "Project One",
        "model_label_selector": "[data-testid=model-label]",
        "model_label": "Test model",
        "effort_label_selector": "[data-testid=effort-label]",
        "effort_label": "High",
        "timeout_seconds": 10,
        "settle_ms": 500,
    }
    values.update(overrides)
    return CDPBrowserConfig(**values)


class Locator:
    def __init__(self, *, text="", visible=True, click_error=None):
        self.text = text
        self.visible = visible
        self.click_error = click_error
        self.clicks = 0
        self.fills = []
        self.node_identity = object()

    def count(self):
        return 1

    def is_visible(self):
        return self.visible

    def inner_text(self, **kwargs):
        return self.text

    def element_handle(self, **kwargs):
        return ElementHandle(self.node_identity)

    def fill(self, text, **kwargs):
        self.fills.append(text)

    def click(self, **kwargs):
        self.clicks += 1
        if self.click_error:
            raise self.click_error

    def wait_for(self, **kwargs):
        return None

    def nth(self, index):
        if index != 1:
            raise AssertionError("expected next assistant turn")
        return self


class ElementHandle:
    def __init__(self, identity):
        self.identity = identity

    def evaluate(self, expression, other):
        if expression != "(model, effort) => model === effort":
            raise AssertionError("unexpected browser DOM query")
        return self.identity is other.identity


class StopLocator(Locator):
    def __init__(self, sequence):
        super().__init__()
        self.sequence = iter(sequence)

    def is_visible(self):
        return next(self.sequence, False)


class SendAfterTyping(Locator):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor

    def is_visible(self):
        return bool(self.editor.fills and self.editor.fills[-1])


class Page:
    def __init__(self, cfg, *, final_url=None, stop=(True, False), reply="Answer",
                 send_after_fill=False):
        self.url = final_url or cfg.conversation_url
        self.project = Locator(text=cfg.project_label)
        self.model = Locator(text=cfg.model_label)
        self.effort = Locator(text=cfg.effort_label)
        self.editor = Locator()
        self.send = SendAfterTyping(self.editor) if send_after_fill else Locator()
        self.reply = Locator(text=reply)
        self.stop = StopLocator(stop)
        self.parts = {
            cfg.project_label_selector: self.project,
            cfg.model_label_selector: self.model,
            cfg.effort_label_selector: self.effort,
            '#prompt-textarea': self.editor,
            '[contenteditable="true"]': self.editor,
            'button[data-testid="send-button"]': self.send,
            '[data-message-author-role="assistant"]': self.reply,
            'button[data-testid="stop-button"]': self.stop,
        }

    def locator(self, selector):
        return self.parts.get(selector, Locator(visible=False))

    def wait_for_timeout(self, ms):
        return None


class CDPBrowserTests(unittest.TestCase):
    def setUp(self):
        self.profile = WebAgentProfile("vl-ktk", "engine", "agent", "profile", "mailbox")
        self.cfg = config()
        self.page = Page(self.cfg)
        self.open_calls = []

        @contextmanager
        def open_page(cfg):
            self.open_calls.append(cfg)
            yield self.page

        self.port = CDPBrowserPort(self.profile, self.cfg, open_page=open_page)

    def send(self):
        return self.port.complete(model_id="gpt-test", messages=(Message("user", "Ping"),))

    def test_invalid_endpoint_project_and_timeouts(self):
        for kwargs in (
            {"cdp_endpoint": "file:///tmp/browser"},
            {"cdp_endpoint": "http://remote.example:65536"},
            {"cdp_endpoint": "http://remote.example:invalid"},
            {"conversation_url": "https://example.org/c/1234"},
            {"conversation_url": "https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc"},
            {"chatgpt_project_id": "g-p-wrongprojectid"},
            {"project_label_selector": ""},
            {"effort_label_selector": "[data-testid=model-label]"},
            {"timeout_seconds": 0},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                config(**kwargs)

    def test_remote_cdp_transports_keep_exact_conversation_pin(self):
        for endpoint in ("http://192.168.1.2:9222", "http://localhost:80",
                         "https://browser.example", "wss://browser.example/devtools/browser/id"):
            with self.subTest(endpoint=endpoint):
                cfg = config(cdp_endpoint=endpoint)
                self.assertEqual(cfg.cdp_endpoint, endpoint)
                self.assertEqual(cfg.conversation_url, CHAT)

    def test_one_verified_page_and_one_send_without_login_or_api(self):
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            result = self.send()
        self.assertEqual((result.model_id, result.text), ("gpt-test", "Answer"))
        self.assertEqual(self.page.send.clicks, 1)
        self.assertEqual(self.page.editor.fills, ["Ping"])
        self.assertEqual(self.open_calls, [self.cfg])

    def test_wrong_project_or_model_or_effort_refuses_before_send(self):
        for field in ("url", "project", "model", "effort"):
            with self.subTest(field=field):
                page = Page(self.cfg)
                if field == "url":
                    page.url = "https://chatgpt.com/"
                else:
                    getattr(page, field).text = "wrong"
                self.page = page
                with self.assertRaises(WebPortFault) as refused:
                    self.send()
                self.assertIn(refused.exception.code,
                              (WebFaultCode.WRONG_PROJECT, WebFaultCode.WRONG_MODEL))
                self.assertEqual(page.send.clicks, 0)

    def test_two_selectors_alias_same_dom_button_never_send(self):
        self.cfg = config(model_label="Instant", effort_label="Instant")
        self.page = Page(self.cfg)
        # The selectors differ, but the underlying element is identical.
        # This is what the live ChatGPT project showed for its model picker.
        self.page.effort.node_identity = self.page.model.node_identity
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.WRONG_MODEL)
        self.assertEqual(self.page.send.clicks, 0)
        self.assertEqual(self.page.editor.fills, [])

    def test_unproven_dom_identity_holds_before_send(self):
        self.page.model.element_handle = lambda **kwargs: None
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.UI_DRIFT)
        self.assertEqual(self.page.send.clicks, 0)

    def test_send_button_must_be_confirmed_and_never_falls_back_to_enter(self):
        self.page.send.visible = False
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.UI_DRIFT)
        self.assertEqual(self.page.editor.fills, ["Ping", ""])
        self.assertEqual(self.page.send.clicks, 0)

    def test_unique_generic_editable_and_send_control_after_typing(self):
        self.page = Page(self.cfg, send_after_fill=True)
        self.page.parts['#prompt-textarea'] = Locator(visible=False)
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            result = self.send()
        self.assertEqual(result.text, "Answer")
        self.assertEqual(self.page.editor.fills, ["Ping"])
        self.assertEqual(self.page.send.clicks, 1)

    def test_live_project_slug_and_aria_send_without_second_click(self):
        self.cfg = config(conversation_url=CHAT.replace(
            PROJECT + "/c/", PROJECT + "-ai-agent-engine/c/"))
        self.page = Page(self.cfg, send_after_fill=True)
        self.page.parts['button[data-testid="send-button"]'] = Locator(visible=False)
        self.page.parts['button[aria-label="Send"]'] = self.page.send

        @contextmanager
        def open_page(cfg):
            self.assertEqual(cfg, self.cfg)
            yield self.page

        port = CDPBrowserPort(self.profile, self.cfg, open_page=open_page)
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            result = port.complete(model_id="gpt-test",
                                   messages=(Message("user", "Ping"),))
        self.assertEqual(result.text, "Answer")
        self.assertEqual(self.page.send.clicks, 1)

    def test_ambiguous_generic_editables_never_send(self):
        self.page.parts['#prompt-textarea'] = Locator(visible=False)
        self.page.parts['[contenteditable="true"]'] = Locator(visible=True)
        self.page.parts['[contenteditable="true"]'].count = lambda: 2
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.AUTH_REQUIRED)
        self.assertEqual(self.page.send.clicks, 0)

    def test_failed_click_is_unknown_send_no_retry(self):
        self.page.send.click_error = TimeoutError("private UI details")
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.UNKNOWN_SEND)
        self.assertEqual(self.page.send.clicks, 1)
        self.assertNotIn("private", str(refused.exception))

    def test_no_finish_evidence_is_unknown_not_partial_response(self):
        self.page.stop = StopLocator((False,) * 100)
        self.page.parts['button[data-testid="stop-button"]'] = self.page.stop
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.7):
            with self.assertRaises(WebPortFault) as refused:
                self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.UNKNOWN_SEND)
        self.assertEqual(self.page.send.clicks, 1)

    def test_reject_wrong_model_without_even_opening_browser(self):
        with self.assertRaises(WebPortFault) as refused:
            self.port.complete(model_id="other", messages=(Message("user", "Ping"),))
        self.assertEqual(refused.exception.code, WebFaultCode.WRONG_MODEL)
        self.assertEqual(self.open_calls, [])

    def test_agents_share_endpoint_with_separate_chats_and_one_inflight_lock(self):
        second = config(conversation_url=CHAT.replace(
            "12345678-1234-1234-1234-123456789abc",
            "abcdefab-abcd-abcd-abcd-abcdefabcdef"))
        opened = []
        @contextmanager
        def open_page(cfg):
            opened.append(cfg.conversation_url)
            yield Page(cfg)
        factory = ScopedCDPBrowserFactory({
            ("vl-ktk", "engine", "agent"): self.cfg,
            ("vl-ktk", "engine", "other"): second,
        }, open_page=open_page)
        first = factory(self.profile)
        other = factory(WebAgentProfile("vl-ktk", "engine", "other", "p2", "m2"))
        self.assertTrue(first._in_flight.acquire(blocking=False))
        try:
            with self.assertRaises(WebPortFault):
                other.complete(model_id="gpt-test", messages=(Message("user", "Ping"),))
            self.assertEqual(opened, [])
        finally:
            first._in_flight.release()
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            answer = other.complete(model_id="gpt-test", messages=(Message("user", "Ping"),))
        self.assertEqual(answer.text, "Answer")
        self.assertEqual(opened, [second.conversation_url])

    def test_agent_conversations_and_registrations_stay_exclusive(self):
        second = config(
            cdp_endpoint="http://127.0.0.1:9223",
            conversation_url=CHAT.replace("12345678-1234-1234-1234-123456789abc",
                                          "abcdefab-abcd-abcd-abcd-abcdefabcdef"))
        key = ("vl-ktk", "engine", "agent")
        key2 = ("vl-ktk", "engine", "other")
        for duplicate in (config(), config(cdp_endpoint="http://127.0.0.1:9224")):
            with self.assertRaises(ValueError):
                ScopedCDPBrowserFactory({key: self.cfg, key2: duplicate})
        factory = ScopedCDPBrowserFactory({key: self.cfg, key2: second})
        self.assertEqual(factory(self.profile).profile_key, "profile")
        with self.assertRaises(ValueError):
            factory(self.profile)
        another = WebAgentProfile("vl-ktk", "engine", "other", "p2", "m2")
        self.assertEqual(factory(another).mailbox_key, "m2")
        with self.assertRaises(ValueError):
            factory(WebAgentProfile("vl-ktk", "else", "unknown", "p3", "m3"))

    def test_scoped_session_registry_reaches_cdp_browser_port(self):
        @contextmanager
        def open_page(cfg):
            self.assertEqual(cfg, self.cfg)
            yield self.page

        factory = ScopedCDPBrowserFactory({
            ("vl-ktk", "engine", "agent"): self.cfg,
        }, open_page=open_page)
        sessions = WebAgentSessionRegistry(
            ChatGPTWebConfig(enabled=True, models=("gpt-test",)),
            browser_factory=factory)
        sessions.register(WebAgentIdentity(
            "vl-ktk", "engine", "agent", AgentRole.EXECUTOR,
            instructions="Use only approved input"))
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            answer = sessions.run(owner_id="vl-ktk", project_id="engine",
                                  agent_id="agent", model_id="gpt-test",
                                  prompt="Ping")
        self.assertEqual(answer.status, "done")
        self.assertEqual(answer.answer, "Answer")
        self.assertEqual(self.page.send.clicks, 1)
        self.assertIn("Ping", self.page.editor.fills[0])


if __name__ == "__main__":
    unittest.main()
