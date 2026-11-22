"""WEB-18 source-only temporal correlation contract.

No browser access, Send, response text extraction, persistence or provider ACK.
The caller must independently attest that each observed node is one complete,
top-level message container. No such attestor exists for the live ChatGPT DOM.
Even a successful result is only a *candidate*, never role proof or POLICY_GO.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


_SHA = re.compile(r"[0-9a-f]{64}\Z")
_MAX_NODES = 256
_MAX_RESPONSE_CHARS = 20_000
_MAX_PRE_SEND_AGE_MS = 2_000
_MAX_WAIT_MS = 180_000


def _digest(value: str) -> bool:
    return type(value) is str and _SHA.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class TemporalNode:
    """Opaque, stable DOM identity and whole-message hash; never raw content.

    `boundary_proven` requires a separately verified top-level container
    contract. CSS alignment, `markdown/prose`, a quote, and the DOM order do
    not independently establish this property.
    """

    identity_sha256: str
    content_sha256: str
    content_length: int
    kind: str = "message"
    boundary_proven: bool = False

    def __post_init__(self) -> None:
        if (not _digest(self.identity_sha256)
                or not _digest(self.content_sha256)
                or type(self.content_length) is not int
                or not 1 <= self.content_length <= _MAX_RESPONSE_CHARS
                or self.kind not in ("message", "quote", "code", "editor",
                                     "unattributed")
                or type(self.boundary_proven) is not bool):
            raise ValueError("invalid sanitized DOM node")


@dataclass(frozen=True, slots=True)
class TemporalFrame:
    """Single atomic browser-side snapshot of a pinned conversation.

    A future collector must capture all fields in one bounded DOM evaluation.
    Synthetic frames in tests do not verify any real third-party page.
    """

    conversation_sha256: str
    task_sha256: str
    page_sha256: str
    revision: int
    monotonic_ms: int
    nodes: tuple[TemporalNode, ...]
    composer_state: str
    composer_sha256: str | None
    stop_visible: bool
    pins_verified: bool
    exclusive_lease: bool
    atomic_capture: bool
    blocked_ui: bool = False

    def __post_init__(self) -> None:
        if (not _digest(self.conversation_sha256) or not _digest(self.task_sha256)
                or not _digest(self.page_sha256)
                or type(self.revision) is not int or self.revision < 0
                or type(self.monotonic_ms) is not int or self.monotonic_ms < 0
                or type(self.nodes) is not tuple
                or len(self.nodes) > _MAX_NODES
                or any(type(node) is not TemporalNode for node in self.nodes)
                or self.composer_state not in ("empty", "filled", "unknown")
                or (self.composer_sha256 is not None
                    and not _digest(self.composer_sha256))
                or (self.composer_state == "filled") != (self.composer_sha256 is not None)
                or any(type(value) is not bool for value in (
                    self.stop_visible, self.pins_verified, self.exclusive_lease,
                    self.atomic_capture, self.blocked_ui))):
            raise ValueError("invalid sanitized temporal frame")


@dataclass(frozen=True, slots=True)
class TemporalDecision:
    status: str  # ARMED / PENDING / CANDIDATE / HOLD
    reason: str  # fixed enum only
    response_sha256: str | None = None
    response_length: int | None = None


class TemporalSendCorrelation:
    """Fail-closed, single-use simulated Send/response correlation.

    `begin_send_attempt` MUST be durably journaled *before* a real click by
    any future integration. A click exception is UNKNOWN_SEND, not permission
    to call it again. This source-only class deliberately has no click method.
    """

    def __init__(self, before: TemporalFrame, *, prompt_sha256: str,
                 settle_ms: int = 1_200):
        if (type(before) is not TemporalFrame or not _digest(prompt_sha256)
                or type(settle_ms) is not int or not 500 <= settle_ms <= 5_000):
            raise ValueError("invalid temporal arm request")
        if (not self._trusted_frame(before)
                or before.composer_state != "filled"
                or before.composer_sha256 != prompt_sha256
                or before.stop_visible or len(before.nodes) >= _MAX_NODES - 2
                or any(node.content_sha256 == prompt_sha256
                       for node in before.nodes)):
            raise ValueError("pre-Send evidence not uniquely attested")
        self._before = before
        self._prompt_sha256 = prompt_sha256
        self._settle_ms = settle_ms
        self._phase = "ARMED"
        self._last = before
        self._click_at_ms: int | None = None
        self._saw_stop = False
        self._saw_stop_end = False
        self._response_sha256: str | None = None
        self._stable_since_ms: int | None = None
        self._reason = "AWAIT_SEND"
        self._response_length: int | None = None

    @staticmethod
    def _trusted_frame(frame: TemporalFrame) -> bool:
        identifiers = [node.identity_sha256 for node in frame.nodes]
        return (frame.pins_verified and frame.exclusive_lease
                and frame.atomic_capture and not frame.blocked_ui
                and len(identifiers) == len(set(identifiers))
                and all(node.kind == "message" and node.boundary_proven
                        for node in frame.nodes))

    def _decision(self) -> TemporalDecision:
        return TemporalDecision(self._phase, self._reason,
                                self._response_sha256 if self._phase == "CANDIDATE" else None,
                                self._response_length if self._phase == "CANDIDATE" else None)

    def _hold(self, reason: str) -> TemporalDecision:
        self._phase = "HOLD"
        self._reason = reason
        self._response_sha256 = None
        self._response_length = None
        return self._decision()

    def snapshot(self) -> TemporalDecision:
        return self._decision()

    def begin_send_attempt(self, *, monotonic_ms: int) -> TemporalDecision:
        """One-way state transition: never retries and never performs Send."""
        if self._phase != "ARMED":
            return self._hold("REPEAT_SEND")
        if (type(monotonic_ms) is not int
                or not self._before.monotonic_ms <= monotonic_ms
                <= self._before.monotonic_ms + _MAX_PRE_SEND_AGE_MS):
            return self._hold("STALE_BASELINE")
        self._phase = "PENDING"
        self._reason = "UNKNOWN_SEND"
        self._click_at_ms = monotonic_ms
        return self._decision()

    def observe(self, frame: TemporalFrame) -> TemporalDecision:
        if self._phase in ("HOLD", "CANDIDATE"):
            return self._decision()
        if self._phase != "PENDING":
            return self._hold("NO_SEND_ATTEMPT")
        if type(frame) is not TemporalFrame or not self._trusted_frame(frame):
            return self._hold("UNTRUSTED_FRAME")
        if (frame.conversation_sha256 != self._before.conversation_sha256
                or frame.task_sha256 != self._before.task_sha256
                or frame.page_sha256 != self._before.page_sha256):
            return self._hold("ROUTE_DRIFT")
        if (frame.revision <= self._last.revision
                or frame.monotonic_ms <= self._last.monotonic_ms
                or frame.monotonic_ms < self._click_at_ms):
            return self._hold("STALE_FRAME")
        if frame.monotonic_ms - self._click_at_ms > _MAX_WAIT_MS:
            return self._hold("TIMEOUT_UNKNOWN_SEND")
        self._last = frame
        old = self._before.nodes
        if (len(frame.nodes) < len(old) or len(frame.nodes) > len(old) + 2
                or frame.nodes[:len(old)] != old):
            return self._hold("HISTORY_DRIFT")
        new = frame.nodes[len(old):]
        if new and (new[0].content_sha256 != self._prompt_sha256
                    or new[0].content_length < 1):
            return self._hold("PROMPT_MISMATCH")
        if len(new) == 2 and (new[1].content_sha256 == self._prompt_sha256
                              or new[1].identity_sha256 == new[0].identity_sha256):
            return self._hold("AMBIGUOUS_RESPONSE")
        if self._saw_stop_end and frame.stop_visible:
            return self._hold("STREAM_RESTART")
        if frame.stop_visible:
            if not new:
                return self._hold("ORPHAN_STREAM")
            self._saw_stop = True
        elif self._saw_stop:
            self._saw_stop_end = True
        if frame.composer_state == "filled" and (
                frame.composer_sha256 != self._prompt_sha256):
            return self._hold("COMPOSER_DRIFT")
        if len(new) < 2:
            self._reason = "WAITING_FOR_TURN"
            return self._decision()
        if frame.composer_state != "empty":
            return self._hold("COMPOSER_NOT_CLEARED")
        response = new[1]
        if response.content_sha256 != self._response_sha256:
            self._response_sha256 = response.content_sha256
            self._response_length = response.content_length
            self._stable_since_ms = frame.monotonic_ms
        elif response.content_length != self._response_length:
            return self._hold("RESPONSE_HASH_COLLISION")
        if (self._saw_stop and self._saw_stop_end
                and frame.monotonic_ms - self._stable_since_ms >= self._settle_ms):
            self._phase = "CANDIDATE"
            self._reason = "TEMPORAL_PAIR_ONLY"
        else:
            self._reason = "WAITING_FOR_STABILITY"
        return self._decision()
