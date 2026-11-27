"""Offline checks of the residual draft recovery of the capability port.

No VPS, no browser, no chat and no grant is touched here. The recovery may
only remove the engine's own dispatch prompt when the task of that prompt
provably never reached the conversation.
"""
from __future__ import annotations

import unittest

from ai_agent_engine.chatgpt_web_residual_draft import (
    CLEAR_RESIDUAL_DRAFT, HOLD_BUSY, HOLD_DELIVERED, HOLD_UNVERIFIED,
    HOLD_UNKNOWN, PROMPT_PREFIX, PROMPT_TAIL, classify_draft,
    decide_residual_draft, dispatch_prompt, inspect_residual_draft,
    residual_draft_expression,
)
from ai_agent_engine.task_capability_browser_port import LeasedCapabilityPort


TASK = "msg_" + "a" * 32
OTHER_TASK = "msg_" + "b" * 32


def page_facts(**overrides):
    facts = {
        "editor_count": 1,
        "draft_starts_with_prefix": True,
        "draft_has_middle": True,
        "draft_ends_with_tail": True,
        "draft_task_id": TASK,
        "draft_length": 481,
        "generating": False,
        "transcript_has_task_id": False,
        "transcript_scanned": 120,
        "transcript_editor_only": True,
        "origin_valid": True,
    }
    facts.update(overrides)
    return facts


class FakePage:
    def __init__(self, value):
        self.value = value

    def evaluate(self, _expression):
        return self.value


class FakeBrowser:
    def __init__(self, value):
        self.page = FakePage(value)
        self.filled = []

    def _current(self):
        return ("tab", self.page, "chatgpt.com")

    def fill(self, role, name, value):
        self.filled.append((role, name, value))
        return {"status": "FILL_ATTEMPTED"}


class FakeStore:
    def __init__(self, assignment=True):
        self._lock = __import__("threading").Lock()
        self.assignment = assignment

    def _assignment(self, task_id):
        if not self.assignment or task_id != TASK:
            return None
        return ("gpt1", "gpt2", "task", "body", task_id, 1.0)

    def _now(self):
        return 1.0


class FakeRoute:
    agent_id = "gpt1"
    direct_url = "https://chatgpt.com/g/p/c/1"
    conversation_id = "1"
    chatgpt_project_id = "p"
    owner_id = "vl-ktk"
    project_id = "ai-agent-engine"
    revision = 1


class FakeRequest:
    route = FakeRoute()
    grant = type("Grant", (), {"task_id": TASK, "token": "t" * 16,
                                "generation": 1})()
    attempt_id = "attempt-1"


class ResidualDraftRecognitionTests(unittest.TestCase):
    def test_only_the_engine_prompt_is_recognised(self):
        prompt = dispatch_prompt("gpt1", TASK, "t" * 16)
        verdict = classify_draft(prompt)
        self.assertTrue(verdict.ours)
        self.assertEqual(verdict.task_id, TASK)
        self.assertTrue(prompt.startswith(PROMPT_PREFIX))
        self.assertTrue(prompt.endswith(PROMPT_TAIL))

    def test_foreign_or_modified_drafts_are_not_ours(self):
        self.assertFalse(classify_draft("Привет, это мой черновик").ours)
        self.assertFalse(classify_draft("").ours)
        self.assertFalse(classify_draft(None).ours)
        truncated = dispatch_prompt("gpt1", TASK, "t" * 16)[:-5]
        self.assertFalse(classify_draft(truncated).ours)
        extended = dispatch_prompt("gpt1", TASK, "t" * 16) + " дописано"
        self.assertFalse(classify_draft(extended).ours)

    def test_the_prompt_of_the_port_is_the_shared_one(self):
        self.assertIn("Используй именно подключённый AI Agent Engine Workers.",
                      dispatch_prompt("gpt1", TASK, "t" * 16))


class ResidualDraftDecisionTests(unittest.TestCase):
    def decide(self, **overrides):
        arguments = {"ours": True, "task_id": TASK, "known_task": True,
                     "transcript_has_task_id": False,
                     "transcript_scanned": 120, "generating": False}
        arguments.update(overrides)
        return decide_residual_draft(**arguments)

    def test_only_a_proved_undelivered_own_draft_is_cleared(self):
        self.assertEqual(self.decide(), CLEAR_RESIDUAL_DRAFT)

    def test_a_delivered_or_unverified_draft_is_kept(self):
        self.assertEqual(self.decide(transcript_has_task_id=True),
                         HOLD_DELIVERED)
        self.assertEqual(self.decide(transcript_scanned=0), HOLD_UNVERIFIED)
        self.assertEqual(self.decide(known_task=False), HOLD_UNKNOWN)
        self.assertEqual(self.decide(ours=False), HOLD_UNKNOWN)
        self.assertEqual(self.decide(task_id=None), HOLD_UNKNOWN)
        self.assertEqual(self.decide(task_id=OTHER_TASK, known_task=False),
                         HOLD_UNKNOWN)

    def test_a_generating_chat_is_never_cleared(self):
        self.assertEqual(self.decide(generating=True), HOLD_BUSY)


class ResidualDraftInspectionTests(unittest.TestCase):
    def test_inspection_returns_bounded_facts_only(self):
        facts = inspect_residual_draft(FakePage(page_facts()))
        self.assertTrue(facts["ours"])
        self.assertEqual(facts["draft_task_id"], TASK)
        self.assertNotIn("draft_text", facts)
        for value in facts.values():
            self.assertTrue(value is None or isinstance(value, (bool, int))
                            or (isinstance(value, str) and value == TASK))

    def test_inspection_refuses_an_unverified_shape(self):
        with self.assertRaises(ValueError):
            inspect_residual_draft(FakePage({"editor_count": "one"}))
        with self.assertRaises(ValueError):
            inspect_residual_draft(FakePage("text"))

    def test_the_expression_is_bound_to_the_shared_constants(self):
        expression = residual_draft_expression()
        self.assertIn(PROMPT_PREFIX, expression)
        self.assertIn(PROMPT_TAIL, expression)
        self.assertNotIn("draft_text", expression)


class ResidualDraftPortTests(unittest.TestCase):
    def port(self, facts, assignment=True):
        browser = FakeBrowser(facts)
        store = FakeStore(assignment=assignment)
        port = LeasedCapabilityPort.__new__(LeasedCapabilityPort)
        port._tools = type("Tools", (), {"_browser": browser,
                                         "_assert_running": lambda self: None})()
        port._browser = browser
        port._store = store
        port._routes = type("Routes", (), {
            "active": lambda self, agent_id: FakeRoute()})()
        port._check_grant = lambda request: None
        return port

    def test_our_own_undelivered_draft_is_recognised_and_never_cleared(self):
        port = self.port(page_facts())
        self.assertTrue(port._recover_residual_draft(FakeRequest()))
        # The draft is never cleared or re-filled here: the fill of this
        # dispatch replaces it and the exact content is verified again.
        self.assertEqual(port._browser.filled, [])

    def test_a_foreign_draft_is_never_cleared(self):
        from ai_agent_engine.browser_operator import BrowserHold
        port = self.port(page_facts(draft_starts_with_prefix=False,
                                    draft_has_middle=False,
                                    draft_ends_with_tail=False))
        with self.assertRaises(BrowserHold) as caught:
            port._recover_residual_draft(FakeRequest())
        self.assertIn("RESIDUAL_DRAFT", str(caught.exception))
        self.assertEqual(port._browser.filled, [])

    def test_a_delivered_draft_is_never_cleared(self):
        from ai_agent_engine.browser_operator import BrowserHold
        port = self.port(page_facts(transcript_has_task_id=True))
        with self.assertRaises(BrowserHold):
            port._recover_residual_draft(FakeRequest())
        self.assertEqual(port._browser.filled, [])

    def test_a_foreign_task_id_is_never_cleared(self):
        from ai_agent_engine.browser_operator import BrowserHold
        port = self.port(page_facts(draft_task_id=OTHER_TASK))
        with self.assertRaises(BrowserHold):
            port._recover_residual_draft(FakeRequest())
        self.assertEqual(port._browser.filled, [])

    def test_an_empty_composer_is_left_alone(self):
        port = self.port(page_facts(editor_count=0))
        self.assertFalse(port._recover_residual_draft(FakeRequest()))
        port = self.port(page_facts(draft_length=0))
        self.assertFalse(port._recover_residual_draft(FakeRequest()))
        self.assertEqual(port._browser.filled, [])


if __name__ == "__main__":
    unittest.main()
