"""Offline read-only pre/post diff without real ChatGPT, Send or ACK."""

from hashlib import sha256
import json
import shutil
import subprocess
import unittest

from ai_agent_engine.chatgpt_web_temporal import TemporalSendCorrelation
from ai_agent_engine.chatgpt_web_temporal_delta import (
    TEMPORAL_DELTA_JS, UnattributedDeltaMonitor, capture_unattributed_delta,
)
from ai_agent_engine.chatgpt_web_temporal_dom import TemporalCaptureHold
from test_chatgpt_web_web18_temporal_dom import (
    URL, TASK, HARNESS, FakePage as StrictPage, FixtureParser, scope,
)


def document(*paragraphs, editor="", stop=False, extra=""):
    items = "".join("<p>" + value + "</p>" for value in paragraphs)
    return ("<html><body><main><div>" + items + extra + "</div></main>"
            '<div id="prompt-textarea" contenteditable="true">' + editor + "</div>"
            + ('<button data-testid="stop-button">Stop</button>' if stop else "")
            + "</body></html>")


class DeltaFakePage:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def evaluate(self, script, arguments):
        self.calls += 1
        if script != TEMPORAL_DELTA_JS or arguments != {
                "expected_url": URL, "task_sha256": TASK}:
            raise AssertionError("unexpected read-only evaluation")
        return self.result


class UnattributedDeltaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            raise unittest.SkipTest("Node required for source-only DOM tests")

    def js(self, markup, *, href=URL):
        parser = FixtureParser()
        parser.feed(markup)
        self.assertFalse(parser.stack)
        completed = subprocess.run(
            [self.node, str(HARNESS)], input=json.dumps({
                "tree": parser.root, "scope": {"expected_url": URL,
                                               "task_sha256": TASK},
                "href": href, "script": TEMPORAL_DELTA_JS,
            }), text=True, capture_output=True, timeout=5,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    def frame(self, markup, *, rev=0, tick=1000):
        page = DeltaFakePage(self.js(markup))
        value = capture_unattributed_delta(
            page, scope=scope(), revision=rev, monotonic_ms=tick)
        self.assertEqual(page.calls, 1)
        return value

    def assert_js_hold(self, markup, reason, *, href=URL):
        response = self.js(markup, href=href)
        self.assertEqual(response, {"status": "HOLD", "reason": reason})
        with self.assertRaises(TemporalCaptureHold) as caught:
            capture_unattributed_delta(DeltaFakePage(response), scope=scope(),
                                       revision=0, monotonic_ms=1)
        self.assertEqual(caught.exception.reason, reason)

    def test_hashes_only_without_message_role_or_boundary(self):
        text, draft = "private-prompt-test-29386", "unsent-draft-70105"
        response = self.js(document(text, editor=draft))
        self.assertEqual(response["status"], "OK")
        self.assertEqual(set(response), {"status", "document_sha256", "nodes",
                                         "composer_state", "composer_sha256",
                                         "stop_visible"})
        self.assertEqual(response["nodes"][0]["content_sha256"],
                         sha256(text.encode()).hexdigest())
        self.assertNotIn(text, json.dumps(response))
        self.assertNotIn(draft, json.dumps(response))
        self.assertNotIn(URL, json.dumps(response))
        baseline = self.frame(document(text, editor=draft))
        self.assertFalse(baseline.nodes[0].boundary_proven)
        self.assertEqual(baseline.nodes[0].kind, "unattributed")
        with self.assertRaises(ValueError):
            TemporalSendCorrelation(baseline, prompt_sha256=sha256(draft.encode()).hexdigest())

    def test_unique_role_textbox_editor_without_legacy_id(self):
        fallback = document("known-answer", editor="unsent-draft").replace(
            'id="prompt-textarea"', 'role="textbox"')
        data = self.js(fallback)
        self.assertEqual(data["status"], "OK")
        self.assertEqual(data["composer_state"], "filled")
        self.assertEqual(data["composer_sha256"],
                         sha256(b"unsent-draft").hexdigest())
        self.assertNotIn("unsent-draft", json.dumps(data))
        # A second, distinct editor is ambiguous even if both are visible.
        duplicate = fallback.replace(
            "</body>", '<div id="prompt-textarea" contenteditable="true">'
                       'other-draft</div></body>')
        self.assert_js_hold(duplicate, "NO_COMPOSER")

    def test_both_editor_markers_on_same_element_are_not_ambiguous(self):
        combined = document("old", editor="draft").replace(
            'id="prompt-textarea"', 'id="prompt-textarea" role="textbox"')
        self.assertEqual(self.js(combined)["status"], "OK")

    def test_pre_post_stream_settle_only_observed_not_candidate(self):
        before = self.frame(document("old", editor="draft"))
        monitor = UnattributedDeltaMonitor(before, settle_ms=500)
        started = self.frame(document("old", "draft", "a", stop=True), rev=1, tick=1100)
        self.assertEqual(monitor.observe(started).reason, "AWAIT_STABILITY")
        streaming = self.frame(document("old", "draft", "answer", stop=True),
                               rev=2, tick=1200)
        self.assertEqual(monitor.observe(streaming).status, "PENDING")
        finished = document("old", "draft", "answer")
        self.assertEqual(monitor.observe(self.frame(finished, rev=3, tick=1300)).status,
                         "PENDING")
        result = monitor.observe(self.frame(finished, rev=4, tick=1750))
        self.assertEqual(result.status, "OBSERVED")
        self.assertEqual(result.reason, "UNATTRIBUTED_STABLE_APPEND")
        self.assertEqual(result.additional_leaves, 2)
        self.assertFalse(hasattr(result, "response_sha256"))
        self.assertEqual(monitor.observe(started), result)  # terminal, never reopens

    def test_changed_history_or_route_fails_closed(self):
        baseline = self.frame(document("old", editor="draft"))
        changed = self.frame(document("mutated", "new", stop=True), rev=1, tick=1100)
        monitor = UnattributedDeltaMonitor(baseline)
        self.assertEqual(monitor.observe(changed).reason, "HISTORY_DRIFT")
        self.assertEqual(monitor.observe(baseline).status, "HOLD")
        monitor = UnattributedDeltaMonitor(baseline)
        wrong_page = self.frame(document("old", "new"), rev=1, tick=1100)
        from dataclasses import replace
        wrong_page = replace(wrong_page, page_sha256=sha256(b"other-page").hexdigest())
        self.assertEqual(monitor.observe(wrong_page).reason, "ROUTE_DRIFT")

    def test_without_stop_or_empty_composer_never_observed(self):
        initial = self.frame(document("old", editor="draft"))
        no_stop = UnattributedDeltaMonitor(initial, settle_ms=500)
        for revision, tick in ((1, 1100), (2, 2000), (3, 4000)):
            self.assertEqual(no_stop.observe(self.frame(document("old", "new"),
                                                       rev=revision, tick=tick)).status,
                             "PENDING")
        uncleared = UnattributedDeltaMonitor(initial, settle_ms=500)
        uncleared.observe(self.frame(document("old", "new", editor="draft", stop=True),
                                    rev=1, tick=1100))
        self.assertEqual(uncleared.observe(self.frame(document("old", "new", editor="draft"),
                                                        rev=2, tick=2000)).status,
                         "PENDING")

    def test_stream_restart_stale_and_timeout_fail_closed(self):
        initial = self.frame(document("old", editor="draft"))
        monitor = UnattributedDeltaMonitor(initial)
        self.assertEqual(monitor.observe(initial).reason, "STALE_FRAME")
        monitor = UnattributedDeltaMonitor(initial)
        self.assertEqual(monitor.observe(self.frame(document("old", "new"),
                                                    rev=1, tick=182001)).reason, "TIMEOUT")
        monitor = UnattributedDeltaMonitor(initial)
        monitor.observe(self.frame(document("old", "new", stop=True), rev=1, tick=1100))
        monitor.observe(self.frame(document("old", "new"), rev=2, tick=1200))
        self.assertEqual(monitor.observe(self.frame(document("old", "new", stop=True),
                                                    rev=3, tick=1300)).reason, "STREAM_RESTART")

    def test_quote_nested_hidden_drift_and_missing_leaf_hold(self):
        self.assert_js_hold(document("old", extra="<blockquote><p>quoted</p></blockquote>"),
                            "NESTED_OR_QUOTED_LEAF")
        self.assert_js_hold(document("old", extra="<li><p>nested</p></li>"),
                            "NESTED_OR_QUOTED_LEAF")
        self.assert_js_hold(document("old", extra='<p style="display:none">secret</p>'),
                            "HIDDEN_LEAF")
        self.assert_js_hold(document(editor="draft"), "NO_LEAF")
        self.assert_js_hold(document("old"), "BAD_SCOPE",
                            href="https://chatgpt.com/not-the-pinned-chat")

    def test_malformed_node_cannot_set_boundary_or_produce_ack(self):
        response = self.js(document("old"))
        response["nodes"][0]["boundary_proven"] = True
        with self.assertRaises(TemporalCaptureHold):
            capture_unattributed_delta(DeltaFakePage(response), scope=scope(),
                                       revision=1, monotonic_ms=1000)
        with self.assertRaises(TemporalCaptureHold):
            capture_unattributed_delta(StrictPage({"status": "OK"}),
                                       scope=scope(), revision=1,
                                       monotonic_ms=1000)


if __name__ == "__main__":
    unittest.main()
