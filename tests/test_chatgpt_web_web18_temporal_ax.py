"""Synthetic native Playwright AX + hash-only DOM read-only evidence."""

import json
import shutil
import subprocess
import sys
import unittest

from ai_agent_engine.chatgpt_web_temporal import TemporalSendCorrelation
from ai_agent_engine.chatgpt_web_temporal_ax import (
    TemporalAXHold, UnattributedAXMonitor, capture_temporal_ax_bracket,
)
from ai_agent_engine.chatgpt_web_temporal_delta import TEMPORAL_DELTA_JS
from test_chatgpt_web_web18_temporal_dom import URL, TASK, HARNESS, FixtureParser, scope
from test_chatgpt_web_web18_temporal_delta import document


class AXLocatorDouble:
    def __init__(self, parent):
        self.parent = parent

    def count(self):
        return self.parent.main_count

    def is_visible(self):
        return self.parent.main_visible

    def aria_snapshot(self, *, timeout):
        if timeout != 1_500:
            raise AssertionError("AX snapshot must be bounded")
        self.parent.ax_reads += 1
        if self.parent.ax_error:
            raise RuntimeError("private conversation exception marker")
        if self.parent.drift_url_on_ax:
            self.parent.url = "https://chatgpt.com/not-the-pinned-chat"
        return self.parent.ax_text


class AXPageDouble:
    def __init__(self, observations, ax_text, *, main_count=1, main_visible=True,
                 ax_error=False, drift_url_on_ax=False):
        self.url = URL
        self.observations = list(observations)
        self.ax_text = ax_text
        self.main_count = main_count
        self.main_visible = main_visible
        self.ax_error = ax_error
        self.drift_url_on_ax = drift_url_on_ax
        self.ax_reads = 0
        self.dom_reads = 0
        self.locator_calls = 0

    def evaluate(self, script, arguments):
        if script != TEMPORAL_DELTA_JS or arguments != {
                "expected_url": URL, "task_sha256": TASK}:
            raise AssertionError("wrong DOM observer")
        self.dom_reads += 1
        return self.observations.pop(0)

    def locator(self, selector):
        if selector != "main":
            raise AssertionError("unexpected interaction")
        self.locator_calls += 1
        return AXLocatorDouble(self)


class TemporalAXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            raise unittest.SkipTest("Node required for JS DOM fixture")

    def observation(self, html):
        parser = FixtureParser()
        parser.feed(html)
        self.assertFalse(parser.stack)
        completed = subprocess.run([self.node, str(HARNESS)], input=json.dumps({
            "tree": parser.root,
            "scope": {"expected_url": URL, "task_sha256": TASK},
            "href": URL, "script": TEMPORAL_DELTA_JS,
        }), capture_output=True, text=True, timeout=20)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        value = json.loads(completed.stdout)
        self.assertEqual(value["status"], "OK")
        return value

    def frame(self, html, ax, *, revision=0, tick=1000, **changes):
        observed = self.observation(html)
        page = AXPageDouble([observed, observed], ax, **changes)
        result = capture_temporal_ax_bracket(
            page, scope=scope(), revision=revision,
            before_ms=tick, after_ms=tick + 1)
        self.assertEqual(page.ax_reads, 1)
        self.assertEqual(page.dom_reads, 2)
        self.assertEqual(page.locator_calls, 1)
        return result

    def test_brackets_hashes_aria_text_without_exfiltrating_it(self):
        private, draft = "sensitive-body-example-8382", "sensitive-draft-7419"
        ax = '- main:\n  - paragraph: "' + private + '"\n  - button "Copy"\n'
        bracket = self.frame(document(private, editor=draft), ax)
        self.assertEqual(len(bracket.ax_sha256), 64)
        self.assertEqual(bracket.ax_role_counts[0], 1)
        self.assertEqual(bracket.ax_role_counts[3], 1)
        self.assertNotIn(private, repr(bracket))
        self.assertNotIn(draft, repr(bracket))
        self.assertFalse(bracket.frame.nodes[0].boundary_proven)
        with self.assertRaises(ValueError):
            TemporalSendCorrelation(bracket.frame,
                                    prompt_sha256=bracket.frame.nodes[0].content_sha256)

    def test_ax_and_leaf_change_stream_settle_only_unattributed(self):
        base = self.frame(document("older", editor="draft"), "- paragraph: older\n")
        monitor = UnattributedAXMonitor(base, settle_ms=500)
        running = self.frame(document("older", "new", stop=True),
                             "- paragraph: older\n- paragraph: new\n",
                             revision=2, tick=1100)
        self.assertEqual(monitor.observe(running).status, "PENDING")
        ended = self.frame(document("older", "new"),
                           "- paragraph: older\n- paragraph: new\n",
                           revision=4, tick=1200)
        self.assertEqual(monitor.observe(ended).status, "PENDING")
        settled = self.frame(document("older", "new"),
                             "- paragraph: older\n- paragraph: new\n",
                             revision=6, tick=1800)
        answer = monitor.observe(settled)
        self.assertEqual(answer.status, "OBSERVED")
        self.assertEqual(answer.reason, "UNATTRIBUTED_AX_AND_LEAF_CHANGE")
        self.assertEqual(answer.additional_leaves, 1)
        self.assertFalse(hasattr(answer, "response_sha256"))
        self.assertEqual(monitor.observe(base), answer)

    def test_stable_new_leaf_without_ax_change_holds(self):
        ax = "- paragraph: unchanged accessibility\n"
        before = self.frame(document("old", editor="draft"), ax)
        monitor = UnattributedAXMonitor(before, settle_ms=500)
        monitor.observe(self.frame(document("old", "new", stop=True), ax,
                                   revision=2, tick=1100))
        monitor.observe(self.frame(document("old", "new"), ax,
                                   revision=4, tick=1200))
        result = monitor.observe(self.frame(document("old", "new"), ax,
                                            revision=6, tick=1800))
        self.assertEqual(result.status, "HOLD")
        self.assertEqual(result.reason, "AX_NO_CHANGE")

    def test_ax_changes_continue_waiting_after_dom_stability(self):
        original = self.frame(document("old", editor="draft"),
                              "- paragraph: old\n")
        monitor = UnattributedAXMonitor(original, settle_ms=500)
        monitor.observe(self.frame(document("old", "new", stop=True),
                                   "- paragraph: old\n- paragraph: a\n",
                                   revision=2, tick=1100))
        monitor.observe(self.frame(document("old", "new"),
                                   "- paragraph: old\n- paragraph: a\n",
                                   revision=4, tick=1200))
        changed_ax = self.frame(document("old", "new"),
                                "- paragraph: old\n- paragraph: a\n- button \"Copy\"\n",
                                revision=6, tick=1750)
        self.assertEqual(monitor.observe(changed_ax).reason, "AWAIT_AX_STABILITY")
        settled = self.frame(document("old", "new"),
                             "- paragraph: old\n- paragraph: a\n- button \"Copy\"\n",
                             revision=8, tick=2300)
        self.assertEqual(monitor.observe(settled).status, "OBSERVED")

    def test_malformed_or_oversized_accessibility_is_sanitized_hold(self):
        observed = self.observation(document("old"))
        for ax in (None, "", "a" * 96_001, "- text: hidden\rdata", "b" * 2_001):
            with self.subTest(ax_type=type(ax).__name__, ax_len=len(ax or "")):
                with self.assertRaises(TemporalAXHold) as caught:
                    capture_temporal_ax_bracket(
                        AXPageDouble([observed, observed], ax), scope=scope(),
                        revision=0, before_ms=1000, after_ms=1001)
                self.assertEqual(caught.exception.reason, "AX_TOO_LARGE")
                self.assertNotIn("hidden", str(caught.exception))

    def test_bad_page_url_missing_main_or_ax_exception_are_closed(self):
        observed = self.observation(document("old"))
        for options, reason in (({"main_count": 0}, "NO_MAIN"),
                                ({"main_count": 2}, "NO_MAIN"),
                                ({"main_visible": False}, "NO_MAIN"),
                                ({"ax_error": True}, "UNEXPECTED_AX"),
                                ({"drift_url_on_ax": True}, "BAD_SCOPE")):
            with self.subTest(reason=reason, options=options):
                page = AXPageDouble([observed, observed], "- paragraph: old", **options)
                with self.assertRaises(TemporalAXHold) as caught:
                    capture_temporal_ax_bracket(page, scope=scope(),
                                                revision=0, before_ms=1000,
                                                after_ms=1001)
                self.assertEqual(caught.exception.reason, reason)
                self.assertNotIn("private", str(caught.exception))

    def test_dom_race_during_ax_is_never_accepted(self):
        before = self.observation(document("old"))
        after = self.observation(document("new"))
        page = AXPageDouble([before, after], "- paragraph: old")
        with self.assertRaises(TemporalAXHold) as caught:
            capture_temporal_ax_bracket(page, scope=scope(), revision=0,
                                        before_ms=1000, after_ms=1001)
        self.assertEqual(caught.exception.reason, "AX_DOM_DRIFT")

    def test_bad_scope_and_oversized_window_never_touch_browser(self):
        observed = self.observation(document("old"))
        for before, after in ((1000, 1000), (1000, 4000), (-1, 1000)):
            with self.subTest(before=before, after=after):
                page = AXPageDouble([observed, observed], "- paragraph: old")
                with self.assertRaises(TemporalAXHold) as caught:
                    capture_temporal_ax_bracket(page, scope=scope(), revision=0,
                                                before_ms=before, after_ms=after)
                self.assertEqual(caught.exception.reason, "BAD_SCOPE")
                self.assertEqual(page.dom_reads, 0)

    def test_aria_author_hint_alone_cannot_prove_message_or_ack(self):
        fake_ax = ('- heading "You said":\n- paragraph: older\n'
                   '- heading "ChatGPT said":\n- paragraph: response\n')
        before = self.frame(document("older", editor="draft"), fake_ax)
        after = self.frame(document("older", "response"), fake_ax,
                           revision=2, tick=1100)
        self.assertFalse(before.frame.nodes[0].boundary_proven)
        self.assertFalse(after.frame.nodes[1].boundary_proven)
        self.assertNotIn("author", repr(after))
        self.assertEqual(UnattributedAXMonitor(before).observe(after).status, "PENDING")

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("chromium"),
                         "local Chromium required for isolated browser integration")
    def test_actual_playwright_chromium_offline_no_send(self):
        """Native aria_snapshot against intercepted synthetic page; no network."""
        try:
            from playwright.sync_api import sync_playwright
        except ModuleNotFoundError as error:
            # The core CI job intentionally does not install the optional
            # pyproject.toml [web] extra. Do not turn this into a CI failure.
            if error.name == "playwright":
                raise unittest.SkipTest("optional Playwright web extra absent") from None
            raise

        html = document("older", editor="draft")
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(
                    executable_path=shutil.which("chromium"), headless=True,
                    args=["--no-sandbox"],
                )
            except Exception as error:
                # This execution host may deny Chromium's local IPC socket.
                # Never bypass a host restriction; only skip that exact case.
                if "socket() failed: Operation not permitted" in str(error):
                    raise unittest.SkipTest("host denies Chromium IPC socket") from None
                raise
            try:
                page = browser.new_page()
                # Every request is fulfilled from a literal fixture, never
                # sent to the ChatGPT origin, and no Send control exists.
                page.route("**/*", lambda route: route.fulfill(
                    status=200, body=html, content_type="text/html"))
                page.goto(URL, wait_until="domcontentloaded", timeout=5_000)
                before = capture_temporal_ax_bracket(
                    page, scope=scope(), revision=0,
                    before_ms=1000, after_ms=1001)
                monitor = UnattributedAXMonitor(before, settle_ms=500)
                page.evaluate("""() => {
                  document.querySelector('main div').insertAdjacentHTML('beforeend',
                    '<p>synthetic-new-text</p>');
                  document.querySelector('#prompt-textarea').textContent = '';
                  document.body.insertAdjacentHTML('beforeend',
                    '<button data-testid="stop-button">Stop</button>');
                }""")
                running = capture_temporal_ax_bracket(
                    page, scope=scope(), revision=2,
                    before_ms=1100, after_ms=1101)
                self.assertEqual(monitor.observe(running).status, "PENDING")
                page.evaluate("""() => {
                  document.querySelector('[data-testid="stop-button"]').remove();
                }""")
                ended = capture_temporal_ax_bracket(
                    page, scope=scope(), revision=4,
                    before_ms=1200, after_ms=1201)
                self.assertEqual(monitor.observe(ended).status, "PENDING")
                stable = capture_temporal_ax_bracket(
                    page, scope=scope(), revision=6,
                    before_ms=1800, after_ms=1801)
                self.assertEqual(monitor.observe(stable).reason,
                                 "UNATTRIBUTED_AX_AND_LEAF_CHANGE")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
