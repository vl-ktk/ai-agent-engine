"""WEB-18 temporal pair: synthetic evidence only, never a ChatGPT Send."""

from dataclasses import replace
from hashlib import sha256
import unittest

from ai_agent_engine.chatgpt_web_temporal import (
    TemporalFrame, TemporalNode, TemporalSendCorrelation,
)


def digest(label):
    return sha256(label.encode("utf-8")).hexdigest()


PROMPT = digest("authorized prompt")
REPLY = digest("synthetic reply")
CHAT = digest("pinned project conversation")
TASK = digest("one delivery/agent task")
PAGE = digest("one browser page")


def node(label, *, content=None, length=20, kind="message", trusted=True):
    return TemporalNode(digest("node:" + label), digest(content or label),
                        length, kind, trusted)


OLD = node("old-complete-message")
OUT = node("fresh-prompt", content="authorized prompt")
ANSWER = node("fresh-response", content="synthetic reply", length=42)


def frame(*, rev=1, tick=1_000, nodes=(OLD,), composer="filled",
          composer_sha=PROMPT, stop=False, **changes):
    values = dict(conversation_sha256=CHAT, task_sha256=TASK,
                  page_sha256=PAGE,
                  revision=rev, monotonic_ms=tick, nodes=nodes,
                  composer_state=composer, composer_sha256=composer_sha,
                  stop_visible=stop, pins_verified=True,
                  exclusive_lease=True, atomic_capture=True,
                  blocked_ui=False)
    values.update(changes)
    return TemporalFrame(**values)


def after(rev, tick, *, nodes=(OLD, OUT), stop=False, **changes):
    return frame(rev=rev, tick=tick, nodes=nodes, composer="empty",
                 composer_sha=None, stop=stop, **changes)


def started():
    session = TemporalSendCorrelation(frame(), prompt_sha256=PROMPT,
                                      settle_ms=500)
    result = session.begin_send_attempt(monotonic_ms=1_010)
    assert result.status == "PENDING"
    return session


class TemporalCorrelationTests(unittest.TestCase):
    def test_full_single_send_temporal_pair_is_candidate_not_ack(self):
        session = started()
        self.assertEqual(session.observe(after(2, 1_100)).reason,
                         "WAITING_FOR_TURN")
        self.assertEqual(session.observe(after(3, 1_200, stop=True)).status,
                         "PENDING")
        partial = replace(ANSWER, content_sha256=digest("partial"),
                          content_length=7)
        self.assertEqual(session.observe(after(4, 1_300, nodes=(OLD, OUT, partial),
                                               stop=True)).status, "PENDING")
        self.assertEqual(session.observe(after(5, 1_500, nodes=(OLD, OUT, ANSWER)))
                         .reason, "WAITING_FOR_STABILITY")
        self.assertEqual(session.observe(after(6, 2_001, nodes=(OLD, OUT, ANSWER)))
                         .status, "CANDIDATE")
        done = session.snapshot()
        self.assertEqual(done.reason, "TEMPORAL_PAIR_ONLY")
        self.assertEqual(done.response_sha256, REPLY)
        self.assertEqual(done.response_length, 42)

    def test_absent_stream_stop_never_grants_candidate(self):
        session = started()
        session.observe(after(2, 1_200, nodes=(OLD, OUT, ANSWER)))
        result = session.observe(after(3, 5_000, nodes=(OLD, OUT, ANSWER)))
        self.assertEqual(result.status, "PENDING")
        self.assertEqual(result.reason, "WAITING_FOR_STABILITY")

    def test_no_new_prompt_does_not_replay_old_answer(self):
        session = started()
        self.assertEqual(session.observe(after(2, 1_200, nodes=(OLD,))).status,
                         "PENDING")
        self.assertEqual(session.observe(after(3, 182_000, nodes=(OLD,))).reason,
                         "TIMEOUT_UNKNOWN_SEND")

    def test_click_exception_is_sticky_unknown_not_retry(self):
        session = started()
        self.assertEqual(session.snapshot().reason, "UNKNOWN_SEND")
        self.assertEqual(session.begin_send_attempt(monotonic_ms=1_050).reason,
                         "REPEAT_SEND")
        self.assertEqual(session.observe(after(2, 1_100)).status, "HOLD")

    def test_pre_send_draft_wrong_hash_or_stream_blocks_arm(self):
        for before in (frame(composer_sha=digest("other draft")),
                       frame(stop=True),
                       frame(nodes=(OLD, node("duplicate", content="authorized prompt"))),
                       frame(pins_verified=False),
                       frame(exclusive_lease=False),
                       frame(atomic_capture=False),
                       frame(blocked_ui=True),
                       frame(nodes=(node("untrusted", trusted=False),))):
            with self.subTest(before=before):
                with self.assertRaises(ValueError):
                    TemporalSendCorrelation(before, prompt_sha256=PROMPT)

    def test_frame_must_be_fresh_and_baseline_send_within_two_seconds(self):
        session = TemporalSendCorrelation(frame(), prompt_sha256=PROMPT)
        self.assertEqual(session.begin_send_attempt(monotonic_ms=3_001).reason,
                         "STALE_BASELINE")
        for changed in (dict(rev=1, tick=1_500), dict(rev=2, tick=900),
                        dict(rev=2, tick=1_005)):
            with self.subTest(changed=changed):
                self.assertEqual(started().observe(after(**changed)).reason,
                                 "STALE_FRAME")

    def test_route_project_or_page_switch_holds(self):
        for changes in (dict(conversation_sha256=digest("other chat")),
                        dict(task_sha256=digest("other task")),
                        dict(page_sha256=digest("new page"))):
            with self.subTest(changes=changes):
                self.assertEqual(started().observe(after(2, 1_100, **changes)).reason,
                                 "ROUTE_DRIFT")

    def test_baseline_history_edit_remove_reorder_or_insert_holds(self):
        for nodes, reason in (
            ((), "HISTORY_DRIFT"),
            ((node("edited old"), OUT), "HISTORY_DRIFT"),
            ((OUT, OLD), "HISTORY_DRIFT"),
            ((OLD, node("unexpected addition"), OUT), "PROMPT_MISMATCH"),
            ((OLD, OUT, ANSWER, node("extra response")), "HISTORY_DRIFT"),
        ):
            with self.subTest(nodes=nodes):
                self.assertEqual(started().observe(after(2, 1_100, nodes=nodes)).reason,
                                 reason)

    def test_wrong_prompt_or_duplicate_ack_never_succeeds(self):
        for nodes, reason in (
            ((OLD, node("changed prompt")), "PROMPT_MISMATCH"),
            ((OLD, OUT, node("duplicate prompt", content="authorized prompt")),
             "AMBIGUOUS_RESPONSE"),
            ((OLD, OUT, replace(OUT, identity_sha256=OUT.identity_sha256)),
             "UNTRUSTED_FRAME"),
        ):
            with self.subTest(nodes=nodes):
                self.assertEqual(started().observe(after(2, 1_100, nodes=nodes)).reason,
                                 reason)

    def test_quotes_code_editors_and_unproven_boundaries_fail_closed(self):
        for candidate in (node("quote", kind="quote"),
                          node("code", kind="code"),
                          node("editor", kind="editor"),
                          node("untrusted", trusted=False)):
            with self.subTest(kind=candidate.kind):
                self.assertEqual(started().observe(after(2, 1_100,
                                  nodes=(OLD, OUT, candidate))).reason,
                                 "UNTRUSTED_FRAME")

    def test_duplicate_container_identity_rejected(self):
        repeated = replace(ANSWER, identity_sha256=OUT.identity_sha256)
        self.assertEqual(started().observe(after(2, 1_100,
                          nodes=(OLD, OUT, repeated))).reason, "UNTRUSTED_FRAME")

    def test_snapshot_lease_or_model_pin_drift_holds(self):
        for key in ("pins_verified", "exclusive_lease", "atomic_capture"):
            with self.subTest(key=key):
                self.assertEqual(started().observe(after(2, 1_100, **{key: False}))
                                 .reason, "UNTRUSTED_FRAME")
        self.assertEqual(started().observe(after(2, 1_100, blocked_ui=True))
                         .reason, "UNTRUSTED_FRAME")

    def test_composer_drift_or_unacknowledged_draft_holds(self):
        session = started()
        result = session.observe(after(2, 1_100, composer_state="filled",
                                       composer_sha256=digest("other draft")))
        self.assertEqual(result.reason, "COMPOSER_DRIFT")
        session = started()
        self.assertEqual(session.observe(after(2, 1_100, nodes=(OLD, OUT, ANSWER),
                                               composer_state="filled",
                                               composer_sha256=PROMPT)).reason,
                         "COMPOSER_NOT_CLEARED")

    def test_orphan_stream_and_restart_holds(self):
        self.assertEqual(started().observe(after(2, 1_100, nodes=(OLD,),
                                               stop=True)).reason, "ORPHAN_STREAM")
        session = started()
        session.observe(after(2, 1_100, stop=True))
        session.observe(after(3, 1_300))
        self.assertEqual(session.observe(after(4, 1_400, stop=True)).reason,
                         "STREAM_RESTART")

    def test_response_hash_change_resets_settle_window(self):
        session = started()
        session.observe(after(2, 1_100, stop=True))
        session.observe(after(3, 1_150, nodes=(OLD, OUT, ANSWER), stop=True))
        changed = replace(ANSWER, content_sha256=digest("new answer"))
        session.observe(after(4, 1_350, nodes=(OLD, OUT, changed)))
        self.assertEqual(session.observe(after(5, 1_800,
                                               nodes=(OLD, OUT, changed))).status,
                         "PENDING")
        self.assertEqual(session.observe(after(6, 1_851,
                                               nodes=(OLD, OUT, changed))).status,
                         "CANDIDATE")

    def test_mutating_content_without_hash_change_rejected(self):
        session = started()
        session.observe(after(2, 1_100, stop=True))
        session.observe(after(3, 1_150, nodes=(OLD, OUT, ANSWER)))
        tampered = replace(ANSWER, content_length=ANSWER.content_length + 1)
        self.assertEqual(session.observe(after(4, 1_800,
                                               nodes=(OLD, OUT, tampered))).reason,
                         "RESPONSE_HASH_COLLISION")

    def test_no_send_attempt_and_terminal_hold_are_sticky(self):
        session = TemporalSendCorrelation(frame(), prompt_sha256=PROMPT)
        self.assertEqual(session.observe(after(2, 1_100)).reason,
                         "NO_SEND_ATTEMPT")
        self.assertEqual(session.observe(after(3, 1_200)).reason,
                         "NO_SEND_ATTEMPT")

    def test_invalid_observations_are_rejected_without_raw_content(self):
        for data in (dict(nodes=[OLD]), dict(composer="filled", composer_sha=None),
                     dict(stop_visible="false"), dict(revision=-1),
                     dict(nodes=(OLD,) * 257)):
            renamed = {"composer": "composer_state", "composer_sha": "composer_sha256"}
            overrides = {renamed.get(k, k): v for k, v in data.items()}
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    frame(**overrides)
        self.assertEqual(started().observe(None).reason, "UNTRUSTED_FRAME")

    def test_no_response_text_or_auth_is_in_public_decision(self):
        session = started()
        session.observe(after(2, 1_100, stop=True))
        session.observe(after(3, 1_500, nodes=(OLD, OUT, ANSWER)))
        done = session.observe(after(4, 2_100, nodes=(OLD, OUT, ANSWER)))
        self.assertEqual(done.status, "CANDIDATE")
        self.assertEqual(set(done.__dataclass_fields__),
                         {"status", "reason", "response_sha256", "response_length"})
        self.assertNotIn("synthetic reply", repr(done))


if __name__ == "__main__":
    unittest.main()
