"""WEB-18 pinned real-UI route capture contract; synthetic browser only."""
from dataclasses import replace
import sqlite3
from threading import RLock
import unittest
from uuid import uuid4

from ai_agent_engine.chatgpt_web_route_capture import (
    BrowserVerifiedRouteCapture, PinnedProjectChat,
    BrowserRouteCaptureHold,
)
from ai_agent_engine.chatgpt_web_routes import (
    ChatGPTProjectRouteRegistry, ChatRouteHold,
)


PROJECT = "g-p-6afb16c6a7e4819188b93bda33bccf59"
SLUG = PROJECT + "-ai-agent-engine"
PROJECT_URL = "https://chatgpt.com/g/" + SLUG + "/project?utm_source=chatgpt.com"


class FakeLocator:
    def __init__(self, flags):
        self.flags = flags

    def count(self):
        return len(self.flags)

    def is_visible(self):
        return len(self.flags) == 1 and self.flags[0]

    def nth(self, index):
        return FakeLocator([self.flags[index]])


class FakePage:
    def __init__(self, url, *, main=True, editor=True, login=False,
                 challenge=False, editors=1, root_override=None,
                 special_editors=None, generic_editors=None):
        self.url = url
        self.main, self.editor = main, editor
        self.login, self.challenge, self.editors = login, challenge, editors
        self.root_override = root_override
        self.special_editors = special_editors
        self.generic_editors = generic_editors
        self.read_calls = 0

    def locator(self, selector):
        self.read_calls += 1
        if selector == "main":
            return FakeLocator([self.main])
        if selector == "#__next, #root, #app":
            root = self.main if self.root_override is None else self.root_override
            return FakeLocator([True] if root else [])
        if selector.startswith("#prompt-textarea"):
            count = self.editors if self.special_editors is None else self.special_editors
            return FakeLocator([self.editor] * count)
        if selector.startswith('[contenteditable="true"]'):
            count = self.editors if self.generic_editors is None else self.generic_editors
            return FakeLocator([self.editor] * count)
        if selector.startswith("#challenge-running"):
            return FakeLocator([self.login, self.challenge])
        raise AssertionError("unexpected browser selector")


class FakeContext:
    def __init__(self, pages):
        self.pages = pages


class FakeBrowser:
    def __init__(self, pages):
        self.contexts = [FakeContext(pages)]


def chat_pin(agent="gpt1", chat_id=None):
    chat_id = chat_id or str(uuid4())
    return PinnedProjectChat(
        "ownerA", "engine", agent, PROJECT,
        "https://chatgpt.com/g/" + SLUG + "/c/" + chat_id,
    )


class LiveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.lock = RLock()
        self.routes = ChatGPTProjectRouteRegistry(
            self.connection, self.lock,
            owner_id="ownerA", project_id="engine",
            chatgpt_project_id=PROJECT,
            allowed_agents=frozenset(("gpt1", "gpt2")),
        )
        self.pin = chat_pin()
        self.project = FakePage(PROJECT_URL)
        self.chat = FakePage(self.pin.direct_url)
        self.browser = FakeBrowser([self.project, self.chat])
        self.capture = BrowserVerifiedRouteCapture(self.routes, self.browser)

    def tearDown(self):
        self.connection.close()

    def assert_no_binding(self, agent="gpt1"):
        self.assertEqual(self.routes.history(agent_id=agent), ())

    def test_exact_project_chat_and_editor_bind_once(self):
        result = self.capture.bind_initial(self.pin)
        self.assertEqual(result.agent_id, "gpt1")
        self.assertEqual(result.revision, 1)
        self.assertEqual(result.direct_url, self.pin.direct_url)
        self.assertEqual(result.chatgpt_project_id, PROJECT)
        self.assertEqual(self.routes.active(agent_id="gpt1"), result)
        self.assertEqual(self.capture.bind_initial(self.pin), result)
        self.assertGreater(self.project.read_calls, 0)
        self.assertGreater(self.chat.read_calls, 0)

    def test_visible_app_root_without_unique_main_is_accepted(self):
        self.project.main = False
        self.project.root_override = True
        result = self.capture.bind_initial(self.pin)
        self.assertEqual(result.revision, 1)

    def test_single_generic_editor_without_legacy_prompt_selector(self):
        self.chat.special_editors = 0
        self.chat.generic_editors = 1
        result = self.capture.bind_initial(self.pin)
        self.assertEqual(result.revision, 1)

    def test_generic_editor_ambiguity_or_missing_app_root_holds(self):
        self.chat.special_editors = 0
        self.chat.generic_editors = 2
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PROJECT_CHAT_EDITOR_UNVERIFIED"):
            self.capture.bind_initial(self.pin)
        self.assert_no_binding()
        self.chat.generic_editors = 1
        self.chat.main = False
        self.chat.root_override = False
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PROJECT_CHAT_EDITOR_UNVERIFIED"):
            self.capture.bind_initial(self.pin)
        self.assert_no_binding()

    def test_project_root_route_supported(self):
        self.project.url = "https://chatgpt.com/g/" + SLUG
        self.assertEqual(self.capture.bind_initial(self.pin).revision, 1)

    def test_no_project_tab_does_not_bind(self):
        self.browser.contexts[0].pages = [self.chat]
        with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                    "PROJECT_CHAT_EDITOR_UNVERIFIED"):
            self.capture.bind_initial(self.pin)
        self.assert_no_binding()

    def test_duplicate_project_tab_does_not_bind(self):
        self.browser.contexts[0].pages.append(FakePage(PROJECT_URL))
        with self.assertRaises(BrowserRouteCaptureHold):
            self.capture.bind_initial(self.pin)
        self.assert_no_binding()

    def test_wrong_project_or_external_chat_does_not_bind(self):
        for url in (
            "https://chatgpt.com/g/g-p-foreign/project",
            "https://chatgpt.com/g/" + SLUG + "/c/" + str(uuid4()),
            "https://chatgpt.com/share/" + str(uuid4()),
            "https://evil.example/g/" + SLUG + "/project",
        ):
            with self.subTest(url=url):
                old = self.project.url
                self.project.url = url
                with self.assertRaises(BrowserRouteCaptureHold):
                    self.capture.bind_initial(self.pin)
                self.project.url = old
                self.assert_no_binding()

    def test_wrong_chat_url_and_shared_snapshot_pin_refused(self):
        for url in (
            "https://chatgpt.com/share/" + str(uuid4()),
            "https://chatgpt.com/c/" + str(uuid4()),
            "https://evil.example/g/" + SLUG + "/c/" + str(uuid4()),
            self.pin.direct_url + "?source=unknown",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(
                        BrowserRouteCaptureHold, "CHAT_URL_PIN_INVALID"):
                    self.capture.bind_initial(replace(self.pin, direct_url=url))
                self.assert_no_binding()

    def test_fake_untrusted_scope_rejected_before_browser_access(self):
        for new in (
            replace(self.pin, owner_id="other"),
            replace(self.pin, project_id="other"),
            replace(self.pin, chatgpt_project_id="g-p-foreign"),
        ):
            with self.subTest(new=new):
                before = self.chat.read_calls
                with self.assertRaisesRegex(BrowserRouteCaptureHold,
                                            "UNTRUSTED_PROJECT_PIN"):
                    self.capture.bind_initial(new)
                self.assertEqual(self.chat.read_calls, before)
                self.assert_no_binding()

    def test_no_login_or_challenge_or_ambiguous_editor(self):
        for field, value in (
            ("login", True), ("challenge", True),
            ("editor", False), ("main", False), ("editors", 2),
        ):
            with self.subTest(field=field):
                original = getattr(self.chat, field)
                setattr(self.chat, field, value)
                with self.assertRaises(BrowserRouteCaptureHold):
                    self.capture.bind_initial(self.pin)
                setattr(self.chat, field, original)
                self.assert_no_binding()

    def test_missing_extra_or_invalid_contexts_refuse(self):
        for contexts in ([], [FakeContext([self.project, self.chat])] * 2):
            with self.subTest(context_count=len(contexts)):
                old = self.browser.contexts
                self.browser.contexts = contexts
                with self.assertRaisesRegex(
                        BrowserRouteCaptureHold, "OWNER_BROWSER_CONTEXT_UNVERIFIED"):
                    self.capture.bind_initial(self.pin)
                self.browser.contexts = old
                self.assert_no_binding()

    def test_already_verified_new_tab_rotates_with_lineage(self):
        old = self.capture.bind_initial(self.pin)
        replacement = chat_pin()
        self.browser.contexts[0].pages.append(FakePage(replacement.direct_url))
        new = self.capture.rotate(
            replacement, expected_conversation_id=old.conversation_id,
            expected_revision=1, rotation_key="rotation_browser_00001",
        )
        self.assertEqual(new.revision, 2)
        self.assertEqual(new.predecessor_id, old.conversation_id)
        self.assertEqual(self.routes.history(agent_id="gpt1"), (old, new))
        self.assertEqual(
            self.capture.rotate(
                replacement, expected_conversation_id=old.conversation_id,
                expected_revision=1, rotation_key="rotation_browser_00001"),
            new,
        )

    def test_rotation_refused_if_new_chat_not_yet_visible(self):
        old = self.capture.bind_initial(self.pin)
        replacement = chat_pin()
        with self.assertRaises(BrowserRouteCaptureHold):
            self.capture.rotate(
                replacement, expected_conversation_id=old.conversation_id,
                expected_revision=1, rotation_key="rotation_browser_00002")
        self.assertEqual(self.routes.active(agent_id="gpt1"), old)

    def test_stale_rotation_never_overwrites_current_route(self):
        old = self.capture.bind_initial(self.pin)
        replacement = chat_pin()
        self.browser.contexts[0].pages.append(FakePage(replacement.direct_url))
        new = self.capture.rotate(
            replacement, expected_conversation_id=old.conversation_id,
            expected_revision=1, rotation_key="rotation_browser_00003")
        another = chat_pin()
        self.browser.contexts[0].pages.append(FakePage(another.direct_url))
        with self.assertRaisesRegex(ChatRouteHold, "ROUTE_REVISION_CHANGED"):
            self.capture.rotate(
                another, expected_conversation_id=old.conversation_id,
                expected_revision=1, rotation_key="rotation_browser_00004")
        self.assertEqual(self.routes.active(agent_id="gpt1"), new)


if __name__ == "__main__":
    unittest.main()
