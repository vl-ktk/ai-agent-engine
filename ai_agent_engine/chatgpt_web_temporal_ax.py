"""WEB-18 bracketed Playwright accessibility observation: read-only, no ACK.

``locator('main').aria_snapshot()`` is a native Playwright API (no new MCP,
LLM or cloud dependency). Its *raw* accessibility text is transiently read in
the private worker, bounded, reduced to a SHA-256 and public-role counts and
discarded. It is never returned, persisted, printed, used as a prompt, or
interpreted as an authoritative assistant-role / whole-message assertion.

Accessibility is derived from the same page as DOM. Two equal DOM snapshots
around it catch many races, but are NOT atomic proof across the AX call.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re

from .chatgpt_web_temporal import TemporalFrame, _digest
from .chatgpt_web_temporal_delta import (
    UnattributedDeltaDecision, UnattributedDeltaMonitor,
    capture_unattributed_delta,
)
from .chatgpt_web_temporal_dom import TemporalCaptureHold, TemporalDOMScope


_AX_ROLES = ("paragraph", "heading", "listitem", "button", "textbox",
             "text", "generic", "other")
_AX_LINE = re.compile(r"^\s*-\s+([a-z][a-z0-9_-]{0,31})(?=\s|:|$)")
_AX_HOLDS = frozenset({"BAD_SCOPE", "NO_MAIN", "AX_UNAVAILABLE",
                       "AX_TOO_LARGE", "AX_DOM_DRIFT", "AX_WINDOW_DRIFT",
                       "AX_NO_CHANGE", "UNEXPECTED_AX"})


class TemporalAXHold(RuntimeError):
    """Fixed reason only: never include browser exception or private AX text."""

    def __init__(self, reason: str):
        self.reason = (reason if type(reason) is str and reason in _AX_HOLDS
                       else "UNEXPECTED_AX")
        super().__init__("WEB-18 accessibility HOLD: " + self.reason)


@dataclass(frozen=True, slots=True)
class TemporalAXBracket:
    """Sanitized weak leaf frame plus bounded, *unattributed* AX digest."""

    frame: TemporalFrame
    ax_sha256: str
    ax_role_counts: tuple[int, ...]

    def __post_init__(self) -> None:
        if (type(self.frame) is not TemporalFrame
                or not UnattributedDeltaMonitor._valid(self.frame)
                or not _digest(self.ax_sha256)
                or type(self.ax_role_counts) is not tuple
                or len(self.ax_role_counts) != len(_AX_ROLES)
                or any(type(count) is not int or not 0 <= count <= 2_000
                       for count in self.ax_role_counts)):
            raise ValueError("untrusted AX bracket")


def _sanitize_ax(snapshot: object) -> tuple[str, tuple[int, ...]]:
    if (type(snapshot) is not str or not 1 <= len(snapshot) <= 96_000
            or "\x00" in snapshot or "\r" in snapshot):
        raise TemporalAXHold("AX_TOO_LARGE")
    lines = snapshot.split("\n")
    if len(lines) > 2_000 or any(len(line) > 2_000 for line in lines):
        raise TemporalAXHold("AX_TOO_LARGE")
    counts = {role: 0 for role in _AX_ROLES}
    for line in lines:
        matched = _AX_LINE.match(line)
        if matched:
            role = matched.group(1)
            counts[role if role in counts else "other"] += 1
    # No names, prompt, answer, URL or text excerpts escape the local call.
    return sha256(snapshot.encode("utf-8")).hexdigest(), tuple(counts.values())


def capture_temporal_ax_bracket(page: object, *, scope: TemporalDOMScope,
                                revision: int, before_ms: int,
                                after_ms: int) -> TemporalAXBracket:
    """DOM → Playwright AX → DOM; reject changed document/composer/leaves.

    ``page`` is an injected, already-owned Playwright Page; this function
    cannot start a browser, interact with controls, type or Send. The two
    supplied timestamps come from the owner's monotonic clock.
    """
    if (type(scope) is not TemporalDOMScope or not scope.pins_verified
            or not scope.exclusive_lease or type(revision) is not int
            or revision < 0 or type(before_ms) is not int
            or type(after_ms) is not int or before_ms < 0
            or not 0 < after_ms - before_ms <= 2_000):
        raise TemporalAXHold("BAD_SCOPE")
    try:
        if page.url != scope.expected_url:
            raise TemporalAXHold("BAD_SCOPE")
        first = capture_unattributed_delta(page, scope=scope, revision=revision,
                                           monotonic_ms=before_ms)
        locator = page.locator("main")
        if locator.count() != 1 or not locator.is_visible():
            raise TemporalAXHold("NO_MAIN")
        # This method exists in Playwright 1.55, the project's minimum.
        ax_data = locator.aria_snapshot(timeout=1_500)
        ax_sha, role_counts = _sanitize_ax(ax_data)
        if page.url != scope.expected_url:
            raise TemporalAXHold("BAD_SCOPE")
        second = capture_unattributed_delta(page, scope=scope, revision=revision + 1,
                                            monotonic_ms=after_ms)
    except TemporalAXHold:
        raise
    except TemporalCaptureHold:
        raise TemporalAXHold("AX_DOM_DRIFT") from None
    except (AttributeError, TypeError):
        raise TemporalAXHold("AX_UNAVAILABLE") from None
    except Exception:
        raise TemporalAXHold("UNEXPECTED_AX") from None
    if (first.conversation_sha256 != second.conversation_sha256
            or first.task_sha256 != second.task_sha256
            or first.page_sha256 != second.page_sha256
            or first.nodes != second.nodes
            or first.composer_state != second.composer_state
            or first.composer_sha256 != second.composer_sha256
            or first.stop_visible != second.stop_visible):
        raise TemporalAXHold("AX_DOM_DRIFT")
    return TemporalAXBracket(second, ax_sha, role_counts)


class UnattributedAXMonitor:
    """Require both leaf-delta and AX hash stability; still no provider proof.

    Even OBSERVED means only two read-only representations changed during a
    Stop lifecycle. The output contains no response, author or TaskInbox ACK.
    """

    def __init__(self, before: TemporalAXBracket, *, settle_ms: int = 1_200):
        if type(before) is not TemporalAXBracket:
            raise ValueError("untrusted AX baseline")
        self._weak = UnattributedDeltaMonitor(before.frame, settle_ms=settle_ms)
        self._original_ax = before.ax_sha256
        self._last_ax = before.ax_sha256
        self._ax_stable_since = before.frame.monotonic_ms
        self._settle_ms = settle_ms
        self._decision = UnattributedDeltaDecision("PENDING", "AWAIT_CHANGE")

    def observe(self, after: TemporalAXBracket) -> UnattributedDeltaDecision:
        if self._decision.status in ("HOLD", "OBSERVED"):
            return self._decision
        if type(after) is not TemporalAXBracket:
            self._decision = UnattributedDeltaDecision("HOLD", "UNTRUSTED_AX")
            return self._decision
        weak = self._weak.observe(after.frame)
        if weak.status == "HOLD":
            self._decision = weak
            return self._decision
        if after.ax_sha256 != self._last_ax:
            self._last_ax = after.ax_sha256
            self._ax_stable_since = after.frame.monotonic_ms
        if weak.status == "OBSERVED":
            if self._last_ax == self._original_ax:
                self._decision = UnattributedDeltaDecision("HOLD", "AX_NO_CHANGE")
            elif after.frame.monotonic_ms - self._ax_stable_since >= self._settle_ms:
                self._decision = UnattributedDeltaDecision(
                    "OBSERVED", "UNATTRIBUTED_AX_AND_LEAF_CHANGE", weak.additional_leaves)
            else:
                self._decision = UnattributedDeltaDecision("PENDING", "AWAIT_AX_STABILITY")
        else:
            self._decision = weak
        return self._decision
