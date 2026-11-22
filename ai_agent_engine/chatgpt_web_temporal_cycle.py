"""WEB-18 source-only correlation cycle; no browser click, provider or ACK.

The caller must independently establish policy permission, real message
boundaries, task ownership and a live transport before any future integration.
This object cannot send: it only commits an UNKNOWN_SEND intent and observes
sanitized synthetic DOM frames. A candidate is never an assistant-role proof.
"""

from __future__ import annotations

from hashlib import sha256
from urllib.parse import urlsplit

from .chatgpt_web_temporal import TemporalDecision, TemporalSendCorrelation, _digest
from .chatgpt_web_temporal_dom import (
    TemporalCaptureHold, TemporalDOMScope, capture_temporal_dom,
)
from .chatgpt_web_temporal_journal import (
    SQLiteTemporalSendJournal, TemporalJournalHold, TemporalJournalScope,
)


class TemporalCycleHold(RuntimeError):
    """Fixed, privacy-preserving refusal; never includes browser data."""


class TemporalJournaledCycle:
    """One-shot offline test-double pipeline for capture/correlation/journal.

    ``mark_send_intent`` commits UNKNOWN_SEND before an external caller could
    click. It intentionally returns no click token and has no Send callback.
    A crash from then onward is permanently UNKNOWN_SEND, not an opportunity
    to re-arm, recover a reply or retry. No TaskInbox ACK is ever produced.
    """

    def __init__(self, *, journal: SQLiteTemporalSendJournal,
                 task_scope: TemporalJournalScope, dom_scope: TemporalDOMScope,
                 page: object, prompt_sha256: str, attempt_sha256: str,
                 baseline_ms: int):
        if (type(journal) is not SQLiteTemporalSendJournal
                or type(task_scope) is not TemporalJournalScope
                or type(dom_scope) is not TemporalDOMScope
                or dom_scope.task_sha256 != sha256(task_scope.task_id.encode()).hexdigest()
                or urlsplit(dom_scope.expected_url).path.split("/")[2]
                    != task_scope.project_id
                or not _digest(prompt_sha256) or not _digest(attempt_sha256)):
            raise TemporalCycleHold("untrusted cycle scope")
        try:
            before = capture_temporal_dom(page, scope=dom_scope, revision=0,
                                          monotonic_ms=baseline_ms)
            correlation = TemporalSendCorrelation(before,
                                                   prompt_sha256=prompt_sha256)
            journal.arm_once(task_scope, baseline=before,
                             prompt_sha256=prompt_sha256,
                             attempt_sha256=attempt_sha256)
        except (TemporalCaptureHold, TemporalJournalHold, ValueError):
            raise TemporalCycleHold("cannot arm verified temporal cycle") from None
        self._journal = journal
        self._scope = task_scope
        self._dom_scope = dom_scope
        self._page = page
        self._attempt = attempt_sha256
        self._correlation = correlation
        self._revision = 0
        self._state = "ARMED"
        self._last = correlation.snapshot()

    @property
    def state(self) -> str:
        return self._state

    def _hold(self, reason: str) -> TemporalDecision:
        if self._state in ("HOLD", "CANDIDATE"):
            return self._last
        if self._state in ("ARMED", "PENDING"):
            self._state = "HOLD"
            self._last = TemporalDecision("HOLD", reason)
            try:
                self._journal.hold(self._scope, attempt_sha256=self._attempt)
            except TemporalJournalHold:
                raise TemporalCycleHold("cannot persist temporal HOLD") from None
        return self._last

    def mark_send_intent(self, *, monotonic_ms: int) -> TemporalDecision:
        """Durably mark uncertainty; caller MUST wait for return before click."""
        if self._state != "ARMED":
            return self._hold("REPEAT_SEND")
        decision = self._correlation.begin_send_attempt(monotonic_ms=monotonic_ms)
        if decision.status != "PENDING":
            return self._hold(decision.reason)
        try:
            receipt = self._journal.begin_send_attempt(
                self._scope, attempt_sha256=self._attempt)
        except TemporalJournalHold:
            self._state = "HOLD"
            self._last = TemporalDecision("HOLD", "PERSISTENCE_UNKNOWN")
            raise TemporalCycleHold("send intent not durably verified") from None
        if receipt.state != "UNKNOWN_SEND":
            self._state = "HOLD"
            self._last = TemporalDecision("HOLD", "PERSISTENCE_UNKNOWN")
            raise TemporalCycleHold("send intent not durably verified")
        self._state = "PENDING"
        self._last = decision
        return self._last

    def observe(self, *, monotonic_ms: int) -> TemporalDecision:
        """Consume exactly one synthetic atomic snapshot; never fetch text."""
        if self._state != "PENDING":
            return self._hold("NOT_PENDING")
        self._revision += 1
        try:
            frame = capture_temporal_dom(self._page, scope=self._dom_scope,
                                         revision=self._revision,
                                         monotonic_ms=monotonic_ms)
        except TemporalCaptureHold:
            return self._hold("UNTRUSTED_FRAME")
        decision = self._correlation.observe(frame)
        if decision.status == "HOLD":
            return self._hold(decision.reason)
        if decision.status == "CANDIDATE":
            try:
                receipt = self._journal.record_candidate(
                    self._scope, attempt_sha256=self._attempt, decision=decision)
            except TemporalJournalHold:
                self._state = "HOLD"
                self._last = TemporalDecision("HOLD", "PERSISTENCE_UNKNOWN")
                raise TemporalCycleHold("candidate persistence not verified") from None
            if receipt.state != "CANDIDATE":
                self._state = "HOLD"
                self._last = TemporalDecision("HOLD", "PERSISTENCE_UNKNOWN")
                raise TemporalCycleHold("candidate persistence not verified")
            self._state = "CANDIDATE"
        self._last = decision
        return self._last
