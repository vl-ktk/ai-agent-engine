"""Offline DOM snapshot ↔ temporal state-machine contract; never a live Send."""

from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from ai_agent_engine.chatgpt_web_temporal import TemporalSendCorrelation
from ai_agent_engine.chatgpt_web_temporal_dom import (
    TEMPORAL_DOM_JS, TemporalCaptureHold, TemporalDOMScope,
    capture_temporal_dom,
)


PROJECT = "g-p-1234567890abcdef"
URL = "https://chatgpt.com/g/" + PROJECT + "/c/12345678-1234-1234-1234-123456789abc"
TASK = sha256(b"synthetic-task").hexdigest()
CHAT = sha256(URL.encode()).hexdigest()
HARNESS = Path(__file__).resolve().parent / "fixtures/web18_temporal_dom_harness.js"


class FixtureParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = None
        self.stack = []

    def handle_starttag(self, tag, attrs):
        item = {"tag": tag, "attributes": dict(attrs), "children": []}
        if self.stack:
            self.stack[-1]["children"].append(item)
        else:
            if self.root is not None:
                raise ValueError("multiple fixture roots")
            self.root = item
        self.stack.append(item)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1]["tag"] != tag:
            raise ValueError("invalid fixture")
        self.stack.pop()

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]["children"].append({"tag": "#text", "text": data})


def turn(number, role, value, *, body_tag="p", testid=None, extra="",
         turn_style="", body_style="", body=True):
    ident = testid if testid is not None else "conversation-turn-" + str(number)
    author = ' data-message-author-role="' + escape(role) + '"' if role else ""
    center = ('<div data-testid="message-body" style="' + escape(body_style) + '">'
              + f'<{body_tag}>{escape(value)}</{body_tag}></div>') if body else ""
    return (f'<section data-testid="{escape(ident)}" style="{escape(turn_style)}" {extra}>'
            + f'<div{author}>' + center + '</div></section>')


def markup(contents, *, editor="", stop=False, second_composer=False,
           extra_turn_sibling="", main=True):
    inner = ('<main><div data-transcript="verified">' + contents
             + extra_turn_sibling + '</div></main>') if main else ""
    editor_markup = ('<div id="prompt-textarea" contenteditable="true">'
                     + escape(editor) + '</div>')
    return ('<html><body>' + inner + editor_markup
            + (editor_markup if second_composer else "")
            + ('<button data-testid="stop-button">Stop</button>' if stop else "")
            + '</body></html>')


def scope(**changes):
    options = dict(expected_url=URL, conversation_sha256=CHAT,
                   task_sha256=TASK, pins_verified=True, exclusive_lease=True)
    options.update(changes)
    return TemporalDOMScope(**options)


class FakePage:
    def __init__(self, observation):
        self.observation = observation
        self.calls = 0

    def evaluate(self, script, arguments):
        self.calls += 1
        if script != TEMPORAL_DOM_JS or set(arguments) != {"expected_url", "task_sha256"}:
            raise AssertionError("unexpected DOM probe")
        return self.observation


class TemporalDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            raise unittest.SkipTest("Node required for JS DOM source-only scenarios")

    def observe_js(self, body, *, href=URL):
        parser = FixtureParser()
        parser.feed(body)
        self.assertIsNotNone(parser.root)
        self.assertFalse(parser.stack)
        result = subprocess.run([self.node, str(HARNESS)],
                                input=json.dumps({"tree": parser.root,
                                                  "scope": {"expected_url": URL,
                                                            "task_sha256": TASK},
                                                  "href": href,
                                                  "script": TEMPORAL_DOM_JS}),
                                text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def capture(self, body, *, rev=1, tick=1_000):
        page = FakePage(self.observe_js(body))
        frame = capture_temporal_dom(page, scope=scope(),
                                     revision=rev, monotonic_ms=tick)
        self.assertEqual(page.calls, 1)
        return frame

    def assert_hold(self, body, reason, *, href=URL):
        observation = self.observe_js(body, href=href)
        self.assertEqual(observation, {"status": "HOLD", "reason": reason})
        with self.assertRaises(TemporalCaptureHold) as caught:
            capture_temporal_dom(FakePage(observation), scope=scope(),
                                 revision=1, monotonic_ms=1_000)
        self.assertEqual(caught.exception.reason, reason)

    def test_atomic_snapshot_contains_only_hashes_and_fixed_keys(self):
        private = "synthetic-private-content-112233"
        doc = markup(turn(1, "user", private), editor="draft")
        observation = self.observe_js(doc)
        self.assertEqual(observation["status"], "OK")
        self.assertEqual(set(observation), {"status", "document_sha256", "nodes",
                                            "composer_state", "composer_sha256",
                                            "stop_visible"})
        self.assertEqual(set(observation["nodes"][0]), {"identity_sha256",
                                                           "content_sha256",
                                                           "content_length"})
        self.assertNotIn(private, json.dumps(observation))
        self.assertNotIn("draft", json.dumps(observation))
        self.assertNotIn(URL, json.dumps(observation))
        self.assertEqual(observation["nodes"][0]["content_sha256"],
                         sha256(private.encode()).hexdigest())
        frame = self.capture(doc)
        self.assertEqual(frame.composer_state, "filled")
        self.assertTrue(frame.nodes[0].boundary_proven)

    def test_attested_role_textbox_editor_id_fallback_requires_uniqueness(self):
        baseline = markup(turn(1, "user", "old"), editor="draft")
        role_only = baseline.replace('id="prompt-textarea"', 'role="textbox"')
        observed = self.observe_js(role_only)
        self.assertEqual(observed["status"], "OK")
        self.assertEqual(observed["composer_state"], "filled")
        same_element = baseline.replace(
            'id="prompt-textarea"', 'id="prompt-textarea" role="textbox"')
        self.assertEqual(self.observe_js(same_element)["status"], "OK")
        two_editors = role_only.replace(
            "</body>", '<div id="prompt-textarea" contenteditable="true">'
                       'other</div></body>')
        self.assert_hold(two_editors, "NO_COMPOSER")

    def test_evaluations_are_stable_and_change_only_with_new_content(self):
        before_doc = markup(turn(1, "user", "older"), editor="new prompt")
        once, twice = self.capture(before_doc), self.capture(before_doc, rev=2, tick=2_000)
        self.assertEqual(once.nodes, twice.nodes)
        self.assertEqual(once.page_sha256, twice.page_sha256)
        changed = self.capture(markup(turn(1, "user", "older") +
                                      turn(2, "user", "new prompt")), rev=3, tick=3_000)
        self.assertEqual(changed.nodes[0], once.nodes[0])
        self.assertEqual(changed.nodes[1].content_sha256,
                         sha256(b"new prompt").hexdigest())

    def test_role_change_is_detected_even_when_text_is_identical(self):
        first = self.capture(markup(turn(1, "user", "same")))
        second = self.capture(markup(turn(1, "assistant", "same")),
                              rev=2, tick=2_000)
        self.assertEqual(first.nodes[0].content_sha256,
                         second.nodes[0].content_sha256)
        self.assertNotEqual(first.nodes[0].identity_sha256,
                            second.nodes[0].identity_sha256)

    def test_end_to_end_synthetic_baseline_stream_stop_settle(self):
        old = turn(1, "user", "older")
        prompt = "new prompt"
        reply = "simulated response"
        baseline = self.capture(markup(old, editor=prompt))
        session = TemporalSendCorrelation(baseline,
                                          prompt_sha256=sha256(prompt.encode()).hexdigest(),
                                          settle_ms=500)
        self.assertEqual(session.begin_send_attempt(monotonic_ms=1_010).status,
                         "PENDING")
        during = self.capture(markup(old + turn(2, "user", prompt), stop=True),
                              rev=2, tick=1_100)
        self.assertEqual(session.observe(during).status, "PENDING")
        progress = self.capture(markup(old + turn(2, "user", prompt) +
                                       turn(3, "assistant", reply), stop=True),
                                rev=3, tick=1_200)
        self.assertEqual(session.observe(progress).status, "PENDING")
        finished_doc = markup(old + turn(2, "user", prompt) +
                              turn(3, "assistant", reply))
        self.assertEqual(session.observe(self.capture(finished_doc, rev=4,
                                                       tick=1_300)).status, "PENDING")
        result = session.observe(self.capture(finished_doc, rev=5, tick=1_850))
        self.assertEqual(result.status, "CANDIDATE")
        self.assertEqual(result.reason, "TEMPORAL_PAIR_ONLY")
        self.assertEqual(result.response_sha256, sha256(reply.encode()).hexdigest())

    def test_unattributed_real_style_css_hints_rejected(self):
        original = turn(1, "", "hello")
        self.assert_hold(markup(original), "NO_AUTHOR")

    def test_quotes_and_code_are_not_whole_message_boundaries(self):
        for kind in ("blockquote", "pre", "code"):
            with self.subTest(kind=kind):
                self.assert_hold(markup(turn(1, "assistant", "quoted", body_tag=kind)),
                                 "NON_MESSAGE_CONTENT")

    def test_no_transcript_or_composer_holds(self):
        self.assert_hold(markup(""), "NO_BOUNDARY")
        self.assert_hold(markup(turn(1, "user", "a"), main=False), "NO_MAIN")
        self.assert_hold(markup(turn(1, "user", "a"), second_composer=True),
                         "NO_COMPOSER")

    def test_duplicate_or_bad_turn_identity_holds(self):
        duplicate = turn(1, "user", "a") + turn(1, "assistant", "b")
        self.assert_hold(markup(duplicate), "DUPLICATE_TURN")
        self.assert_hold(markup(turn(1, "user", "a", testid="message-1")),
                         "NO_BOUNDARY")

    def test_nested_unknown_sibling_or_missing_body_holds(self):
        self.assert_hold(markup(turn(1, "user", "x") +
                                '<section data-testid="conversation-turn-2">'
                                + turn(3, "assistant", "y") + '</section>'),
                         "NESTED_TURNS")
        self.assert_hold(markup(turn(1, "user", "x"),
                                extra_turn_sibling="<div>unknown</div>"),
                         "NESTED_TURNS")
        self.assert_hold(markup(turn(1, "user", "x", body=False)), "NO_BODY")

    def test_hidden_or_oversized_messages_hold(self):
        self.assert_hold(markup(turn(1, "user", "x", turn_style="display:none")),
                         "HIDDEN_NODE")
        self.assert_hold(markup(turn(1, "user", "x", body_style="display:none")),
                         "HIDDEN_NODE")
        self.assert_hold(markup(turn(1, "user", "x" * 20_001)), "SIZE_LIMIT")

    def test_wrong_url_never_returns_any_message_hashes(self):
        self.assert_hold(markup(turn(1, "user", "sensitive")), "BAD_SCOPE",
                         href="https://chatgpt.com/g/other/c/00000000-0000-0000-0000-000000000000")

    def test_scope_and_unsupported_result_rejected_before_dispatch(self):
        with self.assertRaises(ValueError):
            scope(expected_url="https://example.org/invalid")
        page = FakePage({"status": "OK", "raw_message": "private"})
        with self.assertRaises(TemporalCaptureHold) as caught:
            capture_temporal_dom(page, scope=scope(), revision=1, monotonic_ms=1)
        self.assertEqual(caught.exception.reason, "UNEXPECTED_DOM")
        self.assertNotIn("private", str(caught.exception))
        with self.assertRaises(TemporalCaptureHold):
            capture_temporal_dom(page, scope=scope(exclusive_lease=False),
                                 revision=1, monotonic_ms=1)
        self.assertEqual(page.calls, 1)
        with self.assertRaises(TemporalCaptureHold) as malformed:
            capture_temporal_dom(FakePage({"status": "HOLD", "reason": {"raw": "secret"}}),
                                 scope=scope(), revision=1, monotonic_ms=1)
        self.assertEqual(malformed.exception.reason, "UNEXPECTED_DOM")

    def test_unsanitized_browser_exception_is_never_leaked(self):
        class FailingPage:
            def evaluate(self, *_):
                raise RuntimeError("private cookie or raw ChatGPT output")

        with self.assertRaises(TemporalCaptureHold) as caught:
            capture_temporal_dom(FailingPage(), scope=scope(),
                                 revision=1, monotonic_ms=1)
        self.assertEqual(caught.exception.reason, "UNEXPECTED_DOM")
        self.assertNotIn("private", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
