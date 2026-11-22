"""WEB-18 read-only temporal *change* evidence without message attribution.

This is deliberately a separate, weaker path from TemporalSendCorrelation.
The browser yields ordered hashes of visible transcript paragraph/list leaves,
never text. Positional identity is not a message identity, and OBSERVED is
NEVER provider ACK, assistant-role proof, a Send permission or an integration GO.
There is no browser attach, Send, retry, persistence or TaskInbox bridge here.
"""

from __future__ import annotations

from dataclasses import dataclass

from .chatgpt_web_temporal import TemporalFrame, TemporalNode
from .chatgpt_web_temporal_dom import TemporalCaptureHold, TemporalDOMScope


# Unlike the strict collector, this works without role/turn attributes. It
# intentionally collects *weak* ordered content leaves, not message containers.
# Entire DOM-facing content is frozen before asynchronous hashing begins.
TEMPORAL_DELTA_JS = r"""async (scope) => {
  const hold = reason => ({status: 'HOLD', reason});
  try {
    if (!scope || location.href !== scope.expected_url)
      return hold('BAD_SCOPE');
    if (!crypto || !crypto.subtle || typeof TextEncoder !== 'function')
      return hold('NO_CRYPTO');
    const mains = [...document.querySelectorAll('main')];
    if (mains.length !== 1 || !mains[0].getClientRects().length)
      return hold('NO_MAIN');
    const main = mains[0];
    // The owner UI exposes a role=textbox contenteditable editor without
    // guaranteeing the legacy #prompt-textarea id. Union the two reviewed
    // selectors and require ONE actual element; never guess between drafts.
    const editors = [...new Set([
      ...document.querySelectorAll('#prompt-textarea'),
      ...document.querySelectorAll('[contenteditable="true"][role="textbox"]')
    ])];
    if (editors.length !== 1 || !editors[0].getClientRects().length)
      return hold('NO_COMPOSER');
    const editor = editors[0];
    if (editor.getAttribute('contenteditable') !== 'true')
      return hold('BAD_COMPOSER');
    const visible = el => el.getClientRects().length > 0 &&
      getComputedStyle(el).visibility !== 'hidden';
    const leaves = [...main.querySelectorAll('p,li')];
    if (!leaves.length) return hold('NO_LEAF');
    if (leaves.length > 254) return hold('SIZE_LIMIT');
    const texts = [];
    for (const leaf of leaves) {
      if (!visible(leaf)) return hold('HIDDEN_LEAF');
      for (let ancestor = leaf.parentElement; ancestor; ancestor = ancestor.parentElement) {
        if (ancestor !== main && !visible(ancestor)) return hold('HIDDEN_LEAF');
        const tag = String(ancestor.tagName || ancestor.tag || '').toLowerCase();
        if (['blockquote', 'pre', 'code', 'p', 'li'].includes(tag))
          return hold('NESTED_OR_QUOTED_LEAF');
        if (ancestor === main) break;
      }
      if (leaf.querySelectorAll('blockquote,pre,code,[contenteditable="true"]').length)
        return hold('NESTED_OR_QUOTED_LEAF');
      const value = leaf.innerText;
      if (typeof value !== 'string' || value.length < 1 || value.length > 20000)
        return hold('SIZE_LIMIT');
      texts.push(value);
    }
    const composerText = editor.innerText;
    if (typeof composerText !== 'string' || composerText.length > 20000)
      return hold('BAD_COMPOSER');
    const stops = [...document.querySelectorAll('button[data-testid="stop-button"]')];
    if (stops.length > 1) return hold('STOP_DRIFT');
    const stopVisible = stops.length === 1 && visible(stops[0]);
    const href = location.href;
    const epoch = performance.timeOrigin;
    if (href !== scope.expected_url || !Number.isFinite(epoch) || epoch <= 0)
      return hold('DOCUMENT_DRIFT');
    const encoder = new TextEncoder();
    const hash = async value => {
      const bytes = await crypto.subtle.digest('SHA-256', encoder.encode(value));
      return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, '0')).join('');
    };
    const nodes = [];
    for (let index = 0; index < texts.length; index++) nodes.push({
      identity_sha256: await hash('weak-position:' + scope.task_sha256 + ':' + index),
      content_sha256: await hash(texts[index]),
      content_length: texts[index].length,
    });
    return {status: 'OK', document_sha256: await hash('web18-page:' + epoch + ':' + href),
      nodes, composer_state: composerText ? 'filled' : 'empty',
      composer_sha256: composerText ? await hash(composerText) : null,
      stop_visible: stopVisible};
  } catch (_) { return hold('UNEXPECTED_DOM'); }
}"""


_DELTA_HOLDS = frozenset({
    "BAD_SCOPE", "NO_CRYPTO", "NO_MAIN", "NO_COMPOSER", "BAD_COMPOSER",
    "NO_LEAF", "SIZE_LIMIT", "HIDDEN_LEAF", "NESTED_OR_QUOTED_LEAF",
    "STOP_DRIFT", "DOCUMENT_DRIFT", "UNEXPECTED_DOM",
})


def capture_unattributed_delta(page: object, *, scope: TemporalDOMScope,
                               revision: int, monotonic_ms: int) -> TemporalFrame:
    """One sanitized read-only evaluation; output has no proven boundaries."""
    if (type(scope) is not TemporalDOMScope or not scope.pins_verified
            or not scope.exclusive_lease or type(revision) is not int
            or revision < 0 or type(monotonic_ms) is not int
            or monotonic_ms < 0):
        raise TemporalCaptureHold("BAD_SCOPE")
    try:
        value = page.evaluate(TEMPORAL_DELTA_JS, {
            "expected_url": scope.expected_url, "task_sha256": scope.task_sha256,
        })
    except Exception:
        raise TemporalCaptureHold("UNEXPECTED_DOM") from None
    if type(value) is not dict or value.get("status") not in ("OK", "HOLD"):
        raise TemporalCaptureHold("UNEXPECTED_DOM")
    if value["status"] == "HOLD":
        if set(value) != {"status", "reason"}:
            raise TemporalCaptureHold("UNEXPECTED_DOM")
        reason = value["reason"]
        raise TemporalCaptureHold(reason if type(reason) is str
                                  and reason in _DELTA_HOLDS else "UNEXPECTED_DOM")
    if set(value) != {"status", "document_sha256", "nodes", "composer_state",
                       "composer_sha256", "stop_visible"}:
        raise TemporalCaptureHold("UNEXPECTED_DOM")
    entries = value["nodes"]
    if type(entries) is not list or not 1 <= len(entries) <= 254:
        raise TemporalCaptureHold("NO_LEAF")
    try:
        nodes = []
        for entry in entries:
            if type(entry) is not dict or set(entry) != {
                    "identity_sha256", "content_sha256", "content_length"}:
                raise ValueError("invalid weak node")
            nodes.append(TemporalNode(entry["identity_sha256"],
                                      entry["content_sha256"],
                                      entry["content_length"],
                                      kind="unattributed", boundary_proven=False))
        return TemporalFrame(
            conversation_sha256=scope.conversation_sha256,
            task_sha256=scope.task_sha256,
            page_sha256=value["document_sha256"], revision=revision,
            monotonic_ms=monotonic_ms, nodes=tuple(nodes),
            composer_state=value["composer_state"],
            composer_sha256=value["composer_sha256"],
            stop_visible=value["stop_visible"],
            pins_verified=True, exclusive_lease=True, atomic_capture=True,
        )
    except (ValueError, TypeError, KeyError):
        raise TemporalCaptureHold("UNEXPECTED_DOM") from None


@dataclass(frozen=True, slots=True)
class UnattributedDeltaDecision:
    status: str  # PENDING / OBSERVED / HOLD
    reason: str  # fixed enum; never carries response bytes/hash/role
    additional_leaves: int = 0


class UnattributedDeltaMonitor:
    """Track strictly appended, stable paragraph leaves; NO send/ACK method.

    The caller must supply an actual pre-event baseline; this observer cannot
    assert that a Send occurred, or that a changed leaf belongs to ChatGPT.
    """

    def __init__(self, before: TemporalFrame, *, settle_ms: int = 1_200):
        if (not self._valid(before) or before.stop_visible
                or type(settle_ms) is not int or not 500 <= settle_ms <= 5_000):
            raise ValueError("invalid unattributed baseline")
        self._before = before
        self._last = before
        self._settle_ms = settle_ms
        self._saw_stop = False
        self._saw_end = False
        self._current_tail: tuple[TemporalNode, ...] | None = None
        self._stable_since: int | None = None
        self._decision = UnattributedDeltaDecision("PENDING", "AWAIT_CHANGE")

    @staticmethod
    def _valid(frame: TemporalFrame) -> bool:
        return (type(frame) is TemporalFrame and frame.pins_verified
                and frame.exclusive_lease and frame.atomic_capture
                and not frame.blocked_ui and len(frame.nodes) > 0
                and all(node.kind == "unattributed" and not node.boundary_proven
                        for node in frame.nodes)
                and len({node.identity_sha256 for node in frame.nodes})
                    == len(frame.nodes))

    def observe(self, frame: TemporalFrame) -> UnattributedDeltaDecision:
        if self._decision.status in ("OBSERVED", "HOLD"):
            return self._decision

        def hold(reason: str) -> UnattributedDeltaDecision:
            self._decision = UnattributedDeltaDecision("HOLD", reason)
            return self._decision

        if not self._valid(frame):
            return hold("UNTRUSTED_FRAME")
        if ((frame.conversation_sha256, frame.task_sha256, frame.page_sha256) !=
                (self._before.conversation_sha256, self._before.task_sha256,
                 self._before.page_sha256)):
            return hold("ROUTE_DRIFT")
        if frame.revision <= self._last.revision or frame.monotonic_ms <= self._last.monotonic_ms:
            return hold("STALE_FRAME")
        if frame.monotonic_ms - self._before.monotonic_ms > 180_000:
            return hold("TIMEOUT")
        self._last = frame
        old = self._before.nodes
        if len(frame.nodes) < len(old) or frame.nodes[:len(old)] != old:
            return hold("HISTORY_DRIFT")
        tail = frame.nodes[len(old):]
        if self._saw_end and frame.stop_visible:
            return hold("STREAM_RESTART")
        if frame.stop_visible:
            self._saw_stop = True
        elif self._saw_stop:
            self._saw_end = True
        if frame.composer_state == "unknown":
            return hold("COMPOSER_UNKNOWN")
        if not tail:
            self._decision = UnattributedDeltaDecision("PENDING", "AWAIT_CHANGE")
            return self._decision
        if tail != self._current_tail:
            self._current_tail = tail
            self._stable_since = frame.monotonic_ms
        if (self._saw_stop and self._saw_end and frame.composer_state == "empty"
                and frame.monotonic_ms - self._stable_since >= self._settle_ms):
            self._decision = UnattributedDeltaDecision(
                "OBSERVED", "UNATTRIBUTED_STABLE_APPEND", len(tail))
        else:
            self._decision = UnattributedDeltaDecision("PENDING", "AWAIT_STABILITY")
        return self._decision
