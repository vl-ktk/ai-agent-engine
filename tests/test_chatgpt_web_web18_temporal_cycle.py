"""WEB-18 journal + DOM + correlation, only synthetic test-double pages."""

from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import tempfile
import unittest

from ai_agent_engine.chatgpt_web_temporal_cycle import (
    TemporalCycleHold, TemporalJournaledCycle,
)
from ai_agent_engine.chatgpt_web_temporal_dom import TemporalDOMScope
from ai_agent_engine.chatgpt_web_temporal_journal import (
    SQLiteTemporalSendJournal, TemporalJournalHold, TemporalJournalScope,
)


def digest(value):
    return sha256(value.encode()).hexdigest()


TASK = "task_" + "a" * 32
PROJECT = "g-p-test123456789"
CHAT = "123e4567-e89b-12d3-a456-426614174000"
URL = f"https://chatgpt.com/g/{PROJECT}/c/{CHAT}"
PROMPT = digest("prompt")
REPLY = digest("response")
ATTEMPT = digest("only attempt")


def scopes(**changed):
    opts = dict(expected_url=URL, task_sha256=digest(TASK),
                conversation_sha256=digest("conversation"),
                pins_verified=True, exclusive_lease=True)
    opts.update(changed)
    return TemporalDOMScope(**opts)


def task_scope(**changed):
    opts = dict(owner_id="owner", project_id=PROJECT, agent_id="agent",
                task_id=TASK)
    opts.update(changed)
    return TemporalJournalScope(**opts)


def node(identity, content):
    return dict(identity_sha256=digest("identity:" + identity),
                content_sha256=digest(content), content_length=len(content))


OLD = node("old", "old response")
SENT = node("sent", "prompt")
NEW = node("new", "response")


def observation(*, nodes=(OLD,), composer="prompt", stop=False,
                page="original page", **changed):
    obs = dict(status="OK", document_sha256=digest(page), nodes=list(nodes),
               composer_state="filled" if composer else "empty",
               composer_sha256=digest(composer) if composer else None,
               stop_visible=stop)
    obs.update(changed)
    return obs


class SyntheticPage:
    """Consumes prebuilt sanitized frames; has no Send or network methods."""

    def __init__(self, *frames):
        self.frames = list(frames)
        self.evaluations = 0

    def evaluate(self, script, scope):
        assert "crypto.subtle" in script and scope["expected_url"] == URL
        self.evaluations += 1
        item = self.frames.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


@unittest.skipUnless(os.name == "posix" and hasattr(os, "geteuid"),
                     "Linux private journal requires POSIX")
class JournaledCycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "one-shot.sqlite"
        self.journal = SQLiteTemporalSendJournal(self.path)
        self.addCleanup(self.journal.close)

    def cycle(self, page, **changes):
        opts = dict(journal=self.journal, task_scope=task_scope(),
                    dom_scope=scopes(), page=page, prompt_sha256=PROMPT,
                    attempt_sha256=ATTEMPT, baseline_ms=1000)
        opts.update(changes)
        return TemporalJournaledCycle(**opts)

    def test_single_attempt_settle_persists_candidate_but_not_ack(self):
        page = SyntheticPage(
            observation(),
            observation(nodes=(OLD, SENT), composer="", stop=True),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=True),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=False),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=False))
        cycle = self.cycle(page)
        self.assertEqual(cycle.state, "ARMED")
        self.assertEqual(self.journal.snapshot(task_scope()).state, "ARMED")
        self.assertEqual(cycle.mark_send_intent(monotonic_ms=1200).status, "PENDING")
        # A future caller could click only AFTER this durable commit returned.
        self.assertEqual(self.journal.snapshot(task_scope()).state, "UNKNOWN_SEND")
        for ms in (1300, 1500, 1600):
            self.assertEqual(cycle.observe(monotonic_ms=ms).status, "PENDING")
        decision = cycle.observe(monotonic_ms=2900)
        self.assertEqual((decision.status, decision.reason),
                         ("CANDIDATE", "TEMPORAL_PAIR_ONLY"))
        self.assertEqual(decision.response_sha256, REPLY)
        self.assertEqual(self.journal.snapshot(task_scope()).state, "CANDIDATE")
        self.assertEqual(cycle.observe(monotonic_ms=3100), decision)
        self.assertEqual(cycle.mark_send_intent(monotonic_ms=3200), decision)
        self.assertEqual(page.evaluations, 5)

    def test_preclick_commit_remains_unknown_after_restart(self):
        cycle = self.cycle(SyntheticPage(observation()))
        cycle.mark_send_intent(monotonic_ms=1200)
        self.journal.close()
        with SQLiteTemporalSendJournal(self.path) as reopened:
            self.assertEqual(reopened.snapshot(task_scope()).state, "UNKNOWN_SEND")
            with self.assertRaises(TemporalCycleHold):
                self.cycle(SyntheticPage(observation()), journal=reopened)
            with self.assertRaises(TemporalJournalHold):
                reopened.begin_send_attempt(task_scope(), attempt_sha256=ATTEMPT)

    def test_duplicate_preclick_call_sticks_hold_without_second_click(self):
        cycle = self.cycle(SyntheticPage(observation()))
        cycle.mark_send_intent(monotonic_ms=1200)
        self.assertEqual(cycle.mark_send_intent(monotonic_ms=1300).status, "HOLD")
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")
        self.assertEqual(cycle.mark_send_intent(monotonic_ms=1400).status, "HOLD")

    def test_stale_preclick_clock_sticks_hold_without_unknown_send(self):
        cycle = self.cycle(SyntheticPage(observation()))
        result = cycle.mark_send_intent(monotonic_ms=9000)
        self.assertEqual((result.status, result.reason), ("HOLD", "STALE_BASELINE"))
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")

    def test_untrusted_baseline_does_not_arm_or_persist(self):
        page = SyntheticPage(observation(composer="unrelated prompt"))
        with self.assertRaises(TemporalCycleHold):
            self.cycle(page)
        self.assertIsNone(self.journal.snapshot(task_scope()))

    def test_wrong_project_or_task_is_denied_before_dom_evaluate(self):
        for mismatch in (
            dict(task_scope=task_scope(project_id="another-project")),
            dict(dom_scope=scopes(task_sha256=digest("wrong task"))),
            dict(dom_scope=scopes(pins_verified=False)),
        ):
            with self.subTest(mismatch=mismatch):
                page = SyntheticPage(observation())
                with self.assertRaises(TemporalCycleHold):
                    self.cycle(page, **mismatch)
                self.assertEqual(page.evaluations, 0)
        self.assertIsNone(self.journal.snapshot(task_scope()))

    def test_dom_capture_fail_after_unknown_send_persists_hold(self):
        page = SyntheticPage(observation(), RuntimeError("secret exception text"))
        cycle = self.cycle(page)
        cycle.mark_send_intent(monotonic_ms=1200)
        result = cycle.observe(monotonic_ms=1400)
        self.assertEqual((result.status, result.reason),
                         ("HOLD", "UNTRUSTED_FRAME"))
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")
        self.assertNotIn("secret", repr(result))

    def test_prearm_browser_exception_does_not_persist_private_details(self):
        with self.assertRaises(TemporalCycleHold) as caught:
            self.cycle(SyntheticPage(RuntimeError("private browser secret")))
        self.assertNotIn("secret", str(caught.exception))
        self.assertIsNone(self.journal.snapshot(task_scope()))

    def test_wrong_new_prompt_sticks_hold(self):
        page = SyntheticPage(observation(), observation(
            nodes=(OLD, node("wrong-sent", "someone else's prompt")),
            composer="", stop=True))
        cycle = self.cycle(page)
        cycle.mark_send_intent(monotonic_ms=1200)
        result = cycle.observe(monotonic_ms=1300)
        self.assertEqual((result.status, result.reason),
                         ("HOLD", "PROMPT_MISMATCH"))
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")

    def test_old_history_change_sticks_hold(self):
        page = SyntheticPage(observation(), observation(
            nodes=(node("old", "edited original"), SENT),
            composer="", stop=True))
        cycle = self.cycle(page)
        cycle.mark_send_intent(monotonic_ms=1200)
        self.assertEqual(cycle.observe(monotonic_ms=1300).reason,
                         "HISTORY_DRIFT")
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")

    def test_no_stop_finish_cannot_become_candidate_then_times_out(self):
        page = SyntheticPage(observation(), observation(
            nodes=(OLD, SENT, NEW), composer="", stop=False),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=False))
        cycle = self.cycle(page)
        cycle.mark_send_intent(monotonic_ms=1200)
        self.assertEqual(cycle.observe(monotonic_ms=1600).status, "PENDING")
        result = cycle.observe(monotonic_ms=181201)
        self.assertEqual((result.status, result.reason),
                         ("HOLD", "TIMEOUT_UNKNOWN_SEND"))
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")

    def test_route_drift_or_duplicate_turn_persists_hold(self):
        for bad in (
            observation(page="redirected document"),
            observation(nodes=(OLD, OLD)),
            dict(status="HOLD", reason="NO_BOUNDARY"),
        ):
            with self.subTest(bad=bad):
                # A new private DB for each negative scenario.
                with tempfile.TemporaryDirectory() as directory:
                    with SQLiteTemporalSendJournal(Path(directory) / "case.db") as journal:
                        cycle = self.cycle(SyntheticPage(observation(), bad),
                                           journal=journal)
                        cycle.mark_send_intent(monotonic_ms=1200)
                        self.assertEqual(cycle.observe(monotonic_ms=1300).status,
                                         "HOLD")
                        self.assertEqual(journal.snapshot(task_scope()).state,
                                         "HOLD")

    def test_attempt_before_arm_is_not_a_send(self):
        cycle = self.cycle(SyntheticPage(observation()))
        result = cycle.observe(monotonic_ms=1100)
        self.assertEqual((result.status, result.reason),
                         ("HOLD", "NOT_PENDING"))
        self.assertEqual(self.journal.snapshot(task_scope()).state, "HOLD")

    def test_preclick_journal_close_never_authorizes_send(self):
        cycle = self.cycle(SyntheticPage(observation()))
        self.journal.close()
        with self.assertRaises(TemporalCycleHold):
            cycle.mark_send_intent(monotonic_ms=1200)
        self.assertEqual(cycle.state, "HOLD")
        self.assertEqual(cycle.observe(monotonic_ms=1400).status, "HOLD")

    def test_exhaustive_short_event_sequences_never_retry_or_claim_ack(self):
        """Enumerate 8³ ambiguous event trails, including post-crash reopen."""
        events = (
            observation(nodes=(OLD,), composer="prompt", stop=False),
            observation(nodes=(OLD, SENT), composer="", stop=True),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=True),
            observation(nodes=(OLD, SENT, NEW), composer="", stop=False),
            observation(nodes=(node("old", "changed history"), SENT),
                        composer="", stop=True),
            observation(nodes=(OLD, node("other", "wrong prompt")),
                        composer="", stop=True),
            dict(status="HOLD", reason="NO_BOUNDARY"),
            observation(nodes=(OLD, SENT), composer="", stop=True,
                        page="other browser epoch"),
        )
        candidates = 0
        for trail in product(range(len(events)), repeat=3):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "enumerated.sqlite"
                page = SyntheticPage(observation(), *(events[i] for i in trail))
                with SQLiteTemporalSendJournal(path) as journal:
                    cycle = self.cycle(page, journal=journal)
                    self.assertEqual(cycle.mark_send_intent(monotonic_ms=1200).status,
                                     "PENDING")
                    for ms in (1300, 1600, 3000):
                        decision = cycle.observe(monotonic_ms=ms)
                        self.assertIn(decision.status, ("PENDING", "HOLD", "CANDIDATE"))
                        record = journal.snapshot(task_scope())
                        self.assertEqual(record.state, {
                            "PENDING": "UNKNOWN_SEND", "HOLD": "HOLD",
                            "CANDIDATE": "CANDIDATE",
                        }[decision.status])
                        if decision.status != "PENDING":
                            break
                    if decision.status == "CANDIDATE":
                        candidates += 1
                        self.assertEqual(decision.response_sha256, REPLY)
                        self.assertEqual(decision.reason, "TEMPORAL_PAIR_ONLY")
                        self.assertEqual(trail[2], 3)  # stable stopped response
                        self.assertTrue(any(events[i].get("stop_visible")
                                            for i in trail[:2]))
                        self.assertTrue(any(len(events[i].get("nodes", [])) == 3
                                            for i in trail[:2]))
                    retry = cycle.mark_send_intent(monotonic_ms=3100)
                    self.assertNotEqual(retry.status, "PENDING")
                with SQLiteTemporalSendJournal(path) as reopened:
                    with self.assertRaises(TemporalCycleHold):
                        self.cycle(SyntheticPage(observation()), journal=reopened)
                    with self.assertRaises(TemporalJournalHold):
                        reopened.begin_send_attempt(task_scope(), attempt_sha256=ATTEMPT)
        self.assertGreater(candidates, 0)


if __name__ == "__main__":
    unittest.main()
