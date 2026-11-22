"""WEB-18 synthetic DOM collector for temporal correlation.

One bounded DOM evaluation returns *only* sanitized hashes and counts.
There is deliberately no browser attach, Send, output-text API, TaskInbox
bridge or live enablement. Current real ChatGPT DOM lacks the independently
attested message boundaries required by this strict source-only prototype.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import urlsplit

from .chatgpt_web_temporal import TemporalFrame, TemporalNode, _digest


_PROJECT = re.compile(r"g-p-[A-Za-z0-9-]{8,100}\Z")
_CHAT = re.compile(r"[0-9a-f-]{32,36}\Z")
_HOLD_REASONS = frozenset({
    "BAD_SCOPE", "NO_CRYPTO", "NO_MAIN", "NO_COMPOSER", "BAD_COMPOSER",
    "NO_BOUNDARY", "NESTED_TURNS", "DUPLICATE_TURN", "NO_AUTHOR",
    "NO_BODY", "NON_MESSAGE_CONTENT", "HIDDEN_NODE", "SIZE_LIMIT",
    "STOP_DRIFT", "DOCUMENT_DRIFT", "UNEXPECTED_DOM", "NO_LEAF",
    "HIDDEN_LEAF", "NESTED_OR_QUOTED_LEAF",
})


class TemporalCaptureHold(RuntimeError):
    """Closed, sanitized failure; browser exception text never propagated."""

    def __init__(self, reason: str):
        self.reason = (reason if type(reason) is str and reason in _HOLD_REASONS
                       else "UNEXPECTED_DOM")
        super().__init__("temporal DOM HOLD: " + self.reason)


@dataclass(frozen=True, slots=True)
class TemporalDOMScope:
    """Trusted coordinator-provided pins, not derived from browser text."""

    expected_url: str
    conversation_sha256: str
    task_sha256: str
    pins_verified: bool
    exclusive_lease: bool

    def __post_init__(self) -> None:
        if type(self.expected_url) is not str:
            raise ValueError("exact existing project conversation required")
        parsed = urlsplit(self.expected_url)
        pieces = parsed.path.split("/")
        if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                or parsed.query or parsed.fragment
                or parsed.username is not None or parsed.password is not None
                or len(pieces) != 5 or pieces[1] != "g" or pieces[3] != "c"
                or not _PROJECT.fullmatch(pieces[2])
                or not _CHAT.fullmatch(pieces[4])
                or not _digest(self.conversation_sha256)
                or not _digest(self.task_sha256)
                or type(self.pins_verified) is not bool
                or type(self.exclusive_lease) is not bool):
            raise ValueError("invalid trusted temporal DOM scope")


# This is intentionally strict. The live DOM seen on Netcup does not expose
# these top-level turn/body markers, so this probe MUST HOLD there. Future
# alternate boundary evidence needs its own independently reviewed adapter.
# The synchronous section collects an internally immutable snapshot before
# the first await; asynchronous SHA-256 never reads the changing DOM again.
TEMPORAL_DOM_JS = r"""async (scope) => {
  const hold = (reason) => ({status: 'HOLD', reason});
  try {
    if (!scope || typeof scope.expected_url !== 'string' ||
        location.href !== scope.expected_url) return hold('BAD_SCOPE');
    if (!crypto || !crypto.subtle || typeof TextEncoder !== 'function')
      return hold('NO_CRYPTO');
    const mains = [...document.querySelectorAll('main')];
    if (mains.length !== 1 || mains[0].getClientRects().length === 0)
      return hold('NO_MAIN');
    const main = mains[0];
    // Two attested selectors refer to one editor, not two independent drafts.
    // Multiple distinct matches remain a hard HOLD, never select the first.
    const composers = [...new Set([
      ...document.querySelectorAll('#prompt-textarea'),
      ...document.querySelectorAll('[contenteditable="true"][role="textbox"]')
    ])];
    if (composers.length !== 1 || composers[0].getClientRects().length === 0)
      return hold('NO_COMPOSER');
    const composer = composers[0];
    if (composer.getAttribute('contenteditable') !== 'true')
      return hold('BAD_COMPOSER');
    const visible = (element) => element.getClientRects().length > 0 &&
      getComputedStyle(element).visibility !== 'hidden';
    const turns = [...main.querySelectorAll('[data-testid^="conversation-turn"]')];
    if (!turns.length || turns.length > 254) return hold('NO_BOUNDARY');
    const commonParent = turns[0].parentElement;
    if (!commonParent || turns.some(t => t.parentElement !== commonParent) ||
        commonParent.children.length !== turns.length ||
        turns.some(t => turns.some(other => t !== other && t.contains(other))))
      return hold('NESTED_TURNS');
    const names = new Set();
    const captured = [];
    for (const turn of turns) {
      const name = turn.getAttribute('data-testid');
      if (typeof name !== 'string' ||
          !/^conversation-turn-[A-Za-z0-9_-]{1,80}$/.test(name) ||
          names.has(name)) return hold('DUPLICATE_TURN');
      names.add(name);
      if (!visible(turn)) return hold('HIDDEN_NODE');
      const roles = [...turn.querySelectorAll('[data-message-author-role]')];
      if (roles.length !== 1 ||
          !['user', 'assistant'].includes(roles[0].getAttribute('data-message-author-role')))
        return hold('NO_AUTHOR');
      const role = roles[0].getAttribute('data-message-author-role');
      const bodies = [...roles[0].querySelectorAll('[data-testid="message-body"]')];
      if (bodies.length !== 1) return hold('NO_BODY');
      const body = bodies[0];
      if (!visible(body)) return hold('HIDDEN_NODE');
      if (body.querySelectorAll('blockquote,pre,code,[contenteditable="true"]').length)
        return hold('NON_MESSAGE_CONTENT');
      const value = body.innerText;
      if (typeof value !== 'string' || value.length < 1 || value.length > 20000)
        return hold('SIZE_LIMIT');
      captured.push({identity: name, role, text: value, length: value.length});
    }
    const controls = [...document.querySelectorAll('button[data-testid="stop-button"]')];
    if (controls.length > 1) return hold('STOP_DRIFT');
    const stopVisible = controls.length === 1 && visible(controls[0]);
    const composerText = composer.innerText;
    if (typeof composerText !== 'string' || composerText.length > 20000)
      return hold('BAD_COMPOSER');
    // Freeze every DOM-derived string and the page epoch before any await.
    const hrefAtCapture = location.href;
    const epoch = performance.timeOrigin;
    if (!Number.isFinite(epoch) || epoch <= 0 || hrefAtCapture !== scope.expected_url)
      return hold('DOCUMENT_DRIFT');
    const encode = new TextEncoder();
    const hash = async value => {
      const bytes = await crypto.subtle.digest('SHA-256', encode.encode(value));
      return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, '0')).join('');
    };
    const nodes = [];
    for (const item of captured) nodes.push({
      identity_sha256: await hash('web18-id:' + scope.task_sha256 + ':' +
                                 item.identity + ':' + item.role),
      content_sha256: await hash(item.text),
      content_length: item.length,
    });
    const composerState = composerText.length ? 'filled' : 'empty';
    const composerSha = composerState === 'filled' ? await hash(composerText) : null;
    const documentSha = await hash('web18-page:' + epoch + ':' + hrefAtCapture);
    return {status: 'OK', document_sha256: documentSha, nodes,
      composer_state: composerState, composer_sha256: composerSha,
      stop_visible: stopVisible};
  } catch (_) { return hold('UNEXPECTED_DOM'); }
}"""


def capture_temporal_dom(page: object, *, scope: TemporalDOMScope,
                         revision: int, monotonic_ms: int) -> TemporalFrame:
    """Capture one source-only test-double frame; no browser creation or Send.

    A future live wrapper must *first* prove legal access, scope, independent
    turn boundaries and a durable exclusive lease. None is provided here.
    """
    if (type(scope) is not TemporalDOMScope or not scope.pins_verified
            or not scope.exclusive_lease or type(revision) is not int
            or revision < 0 or type(monotonic_ms) is not int
            or monotonic_ms < 0):
        raise TemporalCaptureHold("BAD_SCOPE")
    try:
        observation = page.evaluate(TEMPORAL_DOM_JS, {
            "expected_url": scope.expected_url,
            "task_sha256": scope.task_sha256,
        })
    except Exception:
        raise TemporalCaptureHold("UNEXPECTED_DOM") from None
    if type(observation) is not dict or observation.get("status") not in ("OK", "HOLD"):
        raise TemporalCaptureHold("UNEXPECTED_DOM")
    if observation["status"] == "HOLD":
        if set(observation) != {"status", "reason"}:
            raise TemporalCaptureHold("UNEXPECTED_DOM")
        raise TemporalCaptureHold(observation.get("reason"))
    if set(observation) != {"status", "document_sha256", "nodes",
                             "composer_state", "composer_sha256", "stop_visible"}:
        raise TemporalCaptureHold("UNEXPECTED_DOM")
    entries = observation["nodes"]
    if type(entries) is not list or not 1 <= len(entries) <= 254:
        raise TemporalCaptureHold("NO_BOUNDARY")
    try:
        parsed = []
        for item in entries:
            if type(item) is not dict or set(item) != {
                "identity_sha256", "content_sha256", "content_length"
            }:
                raise ValueError("unexpected node fields")
            parsed.append(TemporalNode(item["identity_sha256"],
                                       item["content_sha256"],
                                       item["content_length"],
                                       kind="message", boundary_proven=True))
        return TemporalFrame(
            conversation_sha256=scope.conversation_sha256,
            task_sha256=scope.task_sha256,
            page_sha256=observation["document_sha256"],
            revision=revision, monotonic_ms=monotonic_ms,
            nodes=tuple(parsed),
            composer_state=observation["composer_state"],
            composer_sha256=observation["composer_sha256"],
            stop_visible=observation["stop_visible"],
            pins_verified=scope.pins_verified,
            exclusive_lease=scope.exclusive_lease,
            atomic_capture=True,
        )
    except (ValueError, TypeError, KeyError):
        raise TemporalCaptureHold("UNEXPECTED_DOM") from None
