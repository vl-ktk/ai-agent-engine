"""Source-only WEB-18 GPT-6 model/Thinking picker attestation tests."""

from contextlib import contextmanager
from itertools import count
import unittest
from unittest.mock import patch

from ai_agent_engine.chatgpt_web_cdp import CDPBrowserConfig, CDPBrowserPort
from ai_agent_engine.chatgpt_web_failures import WebFaultCode, WebPortFault
from ai_agent_engine.chatgpt_web_sessions import WebAgentProfile
from ai_agent_engine.core import Message


PROJECT = "g-p-1234567890abcdef"
CHAT = ("https://chatgpt.com/g/" + PROJECT +
        "/c/12345678-1234-1234-1234-123456789abc")
TRIGGER = 'button[aria-label="Select ChatGPT model"]'
SLIDER = ('[role="menu"] [role="slider"],'
          '[role="listbox"] [role="slider"]')
ROOT = '[role="menu"],[role="listbox"]'


def settings(**extra):
    values = dict(
        cdp_endpoint="http://127.0.0.1:9222", conversation_url=CHAT,
        chatgpt_project_id=PROJECT, model_id="gpt-6", reasoning_effort="Instant",
        project_label_selector="[data-testid=project-label]",
        project_label="Project One", model_label_selector=TRIGGER,
        model_label="GPT-6", effort_label_selector=SLIDER,
        effort_label="Instant", evidence_mode="gpt6_thinking_picker",
        timeout_seconds=10, settle_ms=500,
    )
    values.update(extra)
    return CDPBrowserConfig(**values)


class Element:
    def __init__(self, *, text="", attrs=None, visible=True):
        self.text = text
        self.attrs = attrs or {}
        self.visible = visible
        self.clicks = 0
        self.fills = []

    def count(self):
        return 1

    def nth(self, index):
        assert index == 0
        return self

    def is_visible(self):
        return self.visible

    def inner_text(self, **kwargs):
        return self.text

    def get_attribute(self, attr):
        return self.attrs.get(attr)

    def fill(self, text, **kwargs):
        self.fills.append(text)

    def click(self, **kwargs):
        self.clicks += 1

    def wait_for(self, **kwargs):
        pass


class Radios:
    def __init__(self, items):
        self.items = items

    def count(self):
        return len(self.items)

    def nth(self, index):
        return self.items[index]


class Assistant(Element):
    def nth(self, index):
        assert index == 1
        return self


class Popup(Element):
    def __init__(self, page):
        super().__init__()
        self.page = page

    def is_visible(self):
        return self.page.picker_open

    def locator(self, selector):
        assert selector == '[role="menuitemradio"]'
        return self.page.radios


class Trigger(Element):
    def __init__(self, page, label):
        super().__init__(text=label, attrs={"aria-haspopup": "menu",
                                             "aria-expanded": "false"})
        self.page = page

    def click(self, **kwargs):
        super().click(**kwargs)
        self.page.picker_open = True
        self.attrs["aria-expanded"] = "true"


class Keyboard:
    def __init__(self, page):
        self.page = page
        self.presses = []

    def press(self, key):
        self.presses.append(key)
        assert key == "Escape"
        if not self.page.escape_broken:
            self.page.picker_open = False
            self.page.trigger.attrs["aria-expanded"] = "false"


class FakePage:
    def __init__(self, cfg):
        self.url = cfg.conversation_url
        self.picker_open = False
        self.escape_broken = False
        self.keyboard = Keyboard(self)
        self.trigger = Trigger(self, cfg.reasoning_effort)
        self.popup = Popup(self)
        self.radios = Radios([
            Element(text="GPT-6", attrs={"aria-checked": "true"}),
            Element(text="GPT-5.6", attrs={"aria-checked": "false"}),
        ])
        self.slider = Element(attrs={"aria-valuemin": "0", "aria-valuemax": "2",
                                     "aria-valuenow": "0",
                                     "aria-orientation": "horizontal"})
        self.project = Element(text=cfg.project_label)
        self.editor = Element(text="")
        self.send = Element()
        self.assistant = Assistant(text="Verified assistant result")
        self.stop = Element()
        self.stop_reads = iter((True, False, False))

    def locator(self, selector):
        if selector == ROOT:
            return self.popup
        if selector == SLIDER:
            self.slider.visible = self.picker_open
            return self.slider
        mapping = {
            TRIGGER: self.trigger,
            "[data-testid=project-label]": self.project,
            '#prompt-textarea': self.editor,
            'button[data-testid="send-button"]': self.send,
            '[data-message-author-role="assistant"]': self.assistant,
            'button[data-testid="stop-button"]': self.stop,
        }
        if selector == 'button[data-testid="stop-button"]':
            self.stop.visible = next(self.stop_reads, False)
        return mapping.get(selector, Element(visible=False))

    def wait_for_timeout(self, ms):
        pass


class PickerEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings()
        self.page = FakePage(self.cfg)
        profile = WebAgentProfile("vl-ktk", "engine", "agent", "profile", "mailbox")

        @contextmanager
        def open_page(config):
            self.assertEqual(config, self.cfg)
            yield self.page

        self.port = CDPBrowserPort(profile, self.cfg, open_page=open_page)

    def send(self):
        return self.port.complete(model_id="gpt-6",
                                  messages=(Message("user", "Ping"),))

    def test_strict_config_disallows_unverified_picker_and_effort(self):
        for override in (
            {"model_id": "gpt-5.6"}, {"model_label": "GPT-5.6"},
            {"reasoning_effort": "Extra High", "effort_label": "Extra High"},
            {"effort_label": "High"}, {"model_label_selector": "button"},
            {"effort_label_selector": '[role="slider"]'},
            {"evidence_mode": "unknown"},
            {"evidence_mode": "static_distinct"},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                settings(**override)

    def test_model_and_slider_attested_separately_without_send(self):
        self.port._assert_page(self.page, "gpt-6")
        self.assertEqual(self.page.trigger.clicks, 1)
        self.assertEqual(self.page.keyboard.presses, ["Escape"])
        self.assertFalse(self.page.picker_open)
        self.assertEqual(self.page.send.clicks, 0)
        self.assertEqual(self.page.editor.fills, [])

    def test_all_verified_slider_values_have_exact_closed_labels(self):
        profile = WebAgentProfile("vl-ktk", "engine", "agent", "profile", "mailbox")
        for label, value in (("Instant", "0"), ("Medium", "1"), ("High", "2")):
            with self.subTest(label=label):
                cfg = settings(reasoning_effort=label, effort_label=label)
                page = FakePage(cfg)
                page.slider.attrs["aria-valuenow"] = value
                CDPBrowserPort(profile, cfg)._assert_page(page, "gpt-6")
                self.assertEqual(page.trigger.clicks, 1)
                self.assertFalse(page.picker_open)

    def test_one_send_after_two_clean_attestations(self):
        ticks = count(0)
        with patch("ai_agent_engine.chatgpt_web_cdp.time.monotonic",
                   side_effect=lambda: next(ticks) * 0.3):
            result = self.send()
        self.assertEqual(result.text, "Verified assistant result")
        self.assertEqual(self.page.trigger.clicks, 2)
        self.assertEqual(self.page.keyboard.presses, ["Escape", "Escape"])
        self.assertEqual(self.page.send.clicks, 1)
        self.assertEqual(self.page.editor.fills, ["Ping"])

    def test_wrong_model_or_slider_holds_before_composer_and_send(self):
        alterations = (
            lambda page: setattr(page.radios.items[0], "text", "GPT-5.6"),
            lambda page: page.radios.items[1].attrs.update({"aria-checked": "true"}),
            lambda page: page.slider.attrs.update({"aria-valuenow": "1"}),
            lambda page: page.slider.attrs.update({"aria-valuemax": "3"}),
            lambda page: setattr(page.trigger, "text", "High"),
            lambda page: setattr(page, "escape_broken", True),
        )
        for alter in alterations:
            with self.subTest(alter=alter):
                self.setUp()
                alter(self.page)
                with self.assertRaises(WebPortFault) as error:
                    self.send()
                self.assertIn(error.exception.code,
                              (WebFaultCode.WRONG_MODEL, WebFaultCode.UI_DRIFT))
                self.assertEqual(self.page.send.clicks, 0)
                self.assertEqual(self.page.editor.fills, [])

    def test_preexisting_conversation_draft_cannot_be_overwritten(self):
        self.page.editor.text = "An owner's private draft"
        with self.assertRaises(WebPortFault) as refused:
            self.send()
        self.assertEqual(refused.exception.code, WebFaultCode.UI_DRIFT)
        self.assertEqual(self.page.send.clicks, 0)
        self.assertEqual(self.page.editor.fills, [])


if __name__ == "__main__":
    unittest.main()
