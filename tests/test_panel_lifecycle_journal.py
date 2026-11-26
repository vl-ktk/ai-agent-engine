"""Diagnostic evidence stays bounded and cannot assert chat identity."""
import unittest
from ai_agent_engine.panel_lifecycle_journal import PanelLifecycleJournal


class PanelLifecycleJournalTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.journal = PanelLifecycleJournal(clock=lambda:self.now,monotonic=lambda:self.now)
        self.run = "a"*32

    def test_three_samples_and_independent_readback(self):
        for seq, offset in ((1,0),(2,10),(3,30)):
            self.now = 1000+offset
            record = self.journal.sample(self.run,seq,"hidden" if seq==2 else "visible")
            self.assertEqual(record["server_elapsed_ms"],offset*1000)
        status=self.journal.status()
        self.assertFalse(status["identity_verified"])
        self.assertEqual(status["runs"][0]["status"],"THREE_RECEIVED")
        status["runs"][0]["samples"].clear()
        self.assertEqual(len(self.journal.status()["runs"][0]["samples"]),3)

    def test_invalid_early_duplicate_and_expired_samples(self):
        for args in (("bad",1,"visible"),(self.run,True,"visible"),(self.run,1,"private"),(self.run,2,"visible")):
            with self.assertRaises(ValueError):
                self.journal.sample(*args)
        self.journal.sample(self.run,1,"visible")
        for seq in (1,2,3):
            with self.assertRaises(ValueError):
                self.journal.sample(self.run,seq,"visible")
        self.now+=61
        with self.assertRaises(ValueError):
            self.journal.sample(self.run,2,"visible")
        self.assertEqual(self.journal.status()["runs"][0]["status"],"INCOMPLETE")

    def test_capacity_and_run_separation(self):
        for i in range(32):
            self.journal.sample(f"{i:032x}",1,"visible")
        with self.assertRaises(ValueError):
            self.journal.sample("f"*32,1,"visible")
        self.now+=301
        self.journal.sample("f"*32,1,"hidden")
        self.assertEqual(len(self.journal.status()["runs"]),32)
        self.assertEqual(self.journal.status()["runs"][0]["run_id"],"f"*32)
