"""WEB-18 durable pre-click gate: offline SQLite and real fork/crash tests."""

from hashlib import sha256
import multiprocessing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ai_agent_engine.chatgpt_web_temporal import (
    TemporalDecision, TemporalFrame, TemporalNode,
)
from ai_agent_engine.chatgpt_web_temporal_journal import (
    SQLiteTemporalSendJournal, TemporalJournalHold, TemporalJournalScope,
)


def digest(text):
    return sha256(text.encode()).hexdigest()


TASK = "task_" + "a" * 32
TASK2 = "task_" + "b" * 32
PROMPT = digest("private one-shot prompt")
ATTEMPT = digest("trusted-attempt-once")
ANSWER = digest("private reply")


def scope(task=TASK, **changed):
    values = dict(owner_id="owner", project_id="project", agent_id="worker",
                  task_id=task)
    values.update(changed)
    return TemporalJournalScope(**values)


def baseline(task=TASK, **changed):
    values = dict(conversation_sha256=digest("only approved conversation"),
                  task_sha256=digest(task), page_sha256=digest("stable page"),
                  revision=1, monotonic_ms=1_000,
                  nodes=(TemporalNode(digest("old node"), digest("old reply"),
                                      9, boundary_proven=True),),
                  composer_state="filled", composer_sha256=PROMPT,
                  stop_visible=False, pins_verified=True, exclusive_lease=True,
                  atomic_capture=True)
    values.update(changed)
    return TemporalFrame(**values)


def _crash_after_commit(path):
    with SQLiteTemporalSendJournal(path) as journal:
        journal.arm_once(scope(), baseline=baseline(),
                         prompt_sha256=PROMPT, attempt_sha256=ATTEMPT)
        journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
        os._exit(37)


@unittest.skipUnless(os.name == "posix" and hasattr(os, "geteuid"),
                     "Linux private journal requires POSIX")
class TemporalJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "web18.sqlite"

    def arm(self, journal, *, sc=None, before=None):
        return journal.arm_once(sc or scope(), baseline=before or baseline(),
                                prompt_sha256=PROMPT, attempt_sha256=ATTEMPT)

    def test_arm_commit_before_click_and_recover_unknown_send(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            ready = self.arm(journal)
            self.assertEqual(ready.state, "ARMED")
            self.assertEqual(ready.baseline_sha256,
                             journal.snapshot(scope()).baseline_sha256)
            attempted = journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            self.assertEqual(attempted.state, "UNKNOWN_SEND")
            self.assertIsNone(attempted.response_sha256)
        with SQLiteTemporalSendJournal(self.db) as restarted:
            self.assertEqual(restarted.snapshot(scope()).state, "UNKNOWN_SEND")
            with self.assertRaises(TemporalJournalHold):
                self.arm(restarted)
            with self.assertRaises(TemporalJournalHold):
                restarted.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)

    def test_crash_after_durable_preclick_transition_does_not_rearm(self):
        context = multiprocessing.get_context("fork")
        child = context.Process(target=_crash_after_commit, args=(self.db,))
        child.start()
        child.join(15)
        self.assertEqual(child.exitcode, 37)
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.assertEqual(journal.snapshot(scope()).state, "UNKNOWN_SEND")
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)

    def test_crash_during_armed_state_cannot_auto_rearm(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
        with SQLiteTemporalSendJournal(self.db) as recovered:
            self.assertEqual(recovered.snapshot(scope()).state, "ARMED")
            with self.assertRaises(TemporalJournalHold):
                self.arm(recovered)
            self.assertEqual(recovered.snapshot(scope()).state, "ARMED")

    def test_one_conversation_cannot_be_shared_by_two_scoped_tasks(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            with self.assertRaises(TemporalJournalHold):
                self.arm(journal, sc=scope(TASK2), before=baseline(TASK2))
            self.assertIsNone(journal.snapshot(scope(TASK2)))

    def test_wrong_scope_or_attempt_never_advances(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            for sc in (scope(owner_id="attacker"), scope(project_id="other"),
                       scope(agent_id="different"), scope(TASK2)):
                with self.subTest(scope=sc):
                    self.assertIsNone(journal.snapshot(sc))
                    with self.assertRaises(TemporalJournalHold):
                        journal.begin_send_attempt(sc, attempt_sha256=ATTEMPT)
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=digest("wrong"))
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_duplicate_send_attempt_and_hold_are_irreversible(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            self.assertEqual(journal.hold(scope(), attempt_sha256=ATTEMPT).state,
                             "HOLD")
            with self.assertRaises(TemporalJournalHold):
                journal.hold(scope(), attempt_sha256=ATTEMPT)
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)

    def test_arm_denies_invalid_or_stale_baseline_and_does_not_write(self):
        invalid = (baseline(pins_verified=False),
                   baseline(exclusive_lease=False),
                   baseline(atomic_capture=False),
                   baseline(composer_sha256=digest("wrong draft")),
                   baseline(task_sha256=digest("other task")),
                   baseline(stop_visible=True))
        with SQLiteTemporalSendJournal(self.db) as journal:
            for snapshot in invalid:
                with self.subTest(frame=snapshot):
                    with self.assertRaises(TemporalJournalHold):
                        self.arm(journal, before=snapshot)
            self.assertIsNone(journal.snapshot(scope()))

    def test_candidate_receipt_never_claims_ack(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            candidate = TemporalDecision("CANDIDATE", "TEMPORAL_PAIR_ONLY",
                                         ANSWER, 15)
            result = journal.record_candidate(scope(), attempt_sha256=ATTEMPT,
                                              decision=candidate)
            self.assertEqual(result.state, "CANDIDATE")
            self.assertEqual(result.response_sha256, ANSWER)
            with self.assertRaises(TemporalJournalHold):
                journal.record_candidate(scope(), attempt_sha256=ATTEMPT,
                                         decision=candidate)
        with SQLiteTemporalSendJournal(self.db) as recovered:
            self.assertEqual(recovered.snapshot(scope()).state, "CANDIDATE")
            with self.assertRaises(TemporalJournalHold):
                recovered.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)

    def test_candidate_rejects_forged_status_or_matching_prompt(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            examples = (
                TemporalDecision("PENDING", "UNKNOWN_SEND", ANSWER, 10),
                TemporalDecision("CANDIDATE", "OTHER", ANSWER, 10),
                TemporalDecision("CANDIDATE", "TEMPORAL_PAIR_ONLY", "bad", 10),
                TemporalDecision("CANDIDATE", "TEMPORAL_PAIR_ONLY", ANSWER, 0),
                TemporalDecision("CANDIDATE", "TEMPORAL_PAIR_ONLY", PROMPT, 10),
            )
            for decision in examples:
                with self.subTest(decision=decision):
                    with self.assertRaises(TemporalJournalHold):
                        journal.record_candidate(scope(), attempt_sha256=ATTEMPT,
                                                 decision=decision)
            self.assertEqual(journal.snapshot(scope()).state, "UNKNOWN_SEND")

    def test_private_directory_symlink_hardlink_and_permissions(self):
        public_dir = Path(self.temp.name) / "public"
        public_dir.mkdir(mode=0o755)
        with self.assertRaises(TemporalJournalHold):
            SQLiteTemporalSendJournal(public_dir / "web18.db")
        wrong = Path(self.temp.name) / "wrong.sqlite"
        wrong.touch(mode=0o600)
        wrong.chmod(0o644)
        with self.assertRaises(TemporalJournalHold):
            SQLiteTemporalSendJournal(wrong)
        original = Path(self.temp.name) / "original"
        original.touch(mode=0o600)
        linked = Path(self.temp.name) / "linked"
        os.link(original, linked)
        with self.assertRaises(TemporalJournalHold):
            SQLiteTemporalSendJournal(linked)
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(original)
        with self.assertRaises(TemporalJournalHold):
            SQLiteTemporalSendJournal(alias)

    def test_exclusive_file_lock_and_closed_journal(self):
        with SQLiteTemporalSendJournal(self.db) as first:
            with self.assertRaises(TemporalJournalHold):
                SQLiteTemporalSendJournal(self.db)
            self.arm(first)
        with SQLiteTemporalSendJournal(self.db) as recovered:
            self.assertEqual(recovered.snapshot(scope()).state, "ARMED")
            recovered.close()
            with self.assertRaises(TemporalJournalHold):
                recovered.snapshot(scope())

    def test_inherited_fd_after_fork_cannot_modify_parent_journal(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            pid = os.fork()
            if pid == 0:
                try:
                    journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
                except TemporalJournalHold:
                    os._exit(0)
                os._exit(17)
            _, status = os.waitpid(pid, 0)
            self.assertEqual(os.waitstatus_to_exitcode(status), 0)
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_second_process_cannot_acquire_existing_journal_lock(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            pid = os.fork()
            if pid == 0:
                try:
                    SQLiteTemporalSendJournal(self.db)
                except TemporalJournalHold:
                    os._exit(0)
                os._exit(19)
            _, status = os.waitpid(pid, 0)
            self.assertEqual(os.waitstatus_to_exitcode(status), 0)
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_schema_revision_changed_after_open_stops_attempt(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            with sqlite3.connect(self.db) as other:
                other.execute("PRAGMA user_version=2")
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            with sqlite3.connect(self.db) as other:
                other.execute("PRAGMA user_version=1")
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_permissions_changed_after_open_stop_all_operations(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            self.db.chmod(0o644)
            with self.assertRaises(TemporalJournalHold):
                journal.snapshot(scope())
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            self.db.chmod(0o600)
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_directory_permissions_changed_after_open_stop_operations(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            Path(self.temp.name).chmod(0o755)
            with self.assertRaises(TemporalJournalHold):
                journal.snapshot(scope())
            Path(self.temp.name).chmod(0o700)
            self.assertEqual(journal.snapshot(scope()).state, "ARMED")

    def test_file_swap_after_open_cannot_retarget_sqlite_writes(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            original = Path(self.temp.name) / "preserved-original.sqlite"
            self.db.rename(original)
            self.db.touch(mode=0o600)
            with self.assertRaises(TemporalJournalHold):
                journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
            self.assertEqual(self.db.stat().st_size, 0)

    def test_unknown_schema_is_not_overwritten(self):
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE foreign_app (x TEXT)")
            db.execute("INSERT INTO foreign_app VALUES ('keep')")
        with self.assertRaises(TemporalJournalHold):
            SQLiteTemporalSendJournal(self.db)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT x FROM foreign_app").fetchone(),
                             ("keep",))

    def test_new_journal_contains_no_raw_prompt_or_answer(self):
        with SQLiteTemporalSendJournal(self.db) as journal:
            self.arm(journal)
            journal.begin_send_attempt(scope(), attempt_sha256=ATTEMPT)
        raw = self.db.read_bytes()
        self.assertNotIn(b"private one-shot prompt", raw)
        self.assertNotIn(b"private reply", raw)
        self.assertEqual(oct(self.db.stat().st_mode & 0o777), "0o600")


if __name__ == "__main__":
    unittest.main()
