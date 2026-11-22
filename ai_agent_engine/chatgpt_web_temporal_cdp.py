"""WEB-18 native Chromium CDP DOMSnapshot ↔ accessibility linkage.

Source-only diagnostic. Uses an already-owned Playwright Page and only
``Accessibility.getFullAXTree`` / ``DOMSnapshot.captureSnapshot``. Joins
``backendDOMNodeId`` inside the private worker, discarding all names, text,
URLs, attributes and raw protocol responses. No browser attach, interaction,
transport ACK, inferred author, TaskInbox write or production enablement.

The browser's DOM and accessibility views are derived from the same page;
their agreement is *not* independent proof of a message's sender. A bounded
DOM → CDP → DOM bracket detects many races but is not an atomic transaction.
This opt-in diagnostic requires Playwright >=1.65 for CDPSession.send timeout.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from .chatgpt_web_temporal import TemporalFrame, _digest
from .chatgpt_web_temporal_delta import UnattributedDeltaMonitor, capture_unattributed_delta
from .chatgpt_web_temporal_dom import TemporalCaptureHold, TemporalDOMScope


_ROLES = ("paragraph", "heading", "listitem", "button", "textbox", "text",
          "generic", "other")
_HOLD_REASONS = frozenset({
    "BAD_SCOPE", "CDP_UNAVAILABLE", "CDP_SIZE_LIMIT", "CDP_BAD_AX",
    "CDP_BAD_DOM", "CDP_NO_MAIN", "CDP_NO_LINK", "CDP_DOM_DRIFT",
    "CDP_DETACH_FAILED", "CDP_UNEXPECTED",
})
_CDP_LIMIT = 12_000


class TemporalCDPHold(RuntimeError):
    """One whitelisted reason; never propagate private browser exceptions."""

    def __init__(self, reason: str):
        self.reason = (reason if type(reason) is str and reason in _HOLD_REASONS
                       else "CDP_UNEXPECTED")
        super().__init__("WEB-18 CDP linkage HOLD: " + self.reason)


@dataclass(frozen=True, slots=True)
class CDPLinkageEvidence:
    """Weak, unattributed structure metrics; no browser content or IDs."""

    frame: TemporalFrame
    structure_sha256: str
    dom_nodes: int
    ax_nodes: int
    main_elements: int
    leaf_elements: int
    linked_ax_nodes: int
    linked_leaf_elements: int
    ax_role_counts: tuple[int, ...]
    boundary_proven: bool = False
    message_role_proven: bool = False
    task_inbox_ack: bool = False

    def __post_init__(self) -> None:
        counts = (self.dom_nodes, self.ax_nodes, self.main_elements,
                  self.leaf_elements, self.linked_ax_nodes,
                  self.linked_leaf_elements)
        if (type(self.frame) is not TemporalFrame
                or not UnattributedDeltaMonitor._valid(self.frame)
                or not _digest(self.structure_sha256)
                or any(type(count) is not int or not 0 <= count <= _CDP_LIMIT
                       for count in counts)
                or not 0 < self.linked_ax_nodes <= self.ax_nodes
                or not 0 < self.linked_leaf_elements <= self.leaf_elements
                or self.linked_ax_nodes < self.linked_leaf_elements
                or not 0 < self.main_elements <= self.dom_nodes
                or type(self.ax_role_counts) is not tuple
                or len(self.ax_role_counts) != len(_ROLES)
                or any(type(count) is not int or not 0 <= count <= _CDP_LIMIT
                       for count in self.ax_role_counts)
                or sum(self.ax_role_counts) != self.linked_ax_nodes
                or any(flag is not False for flag in (
                    self.boundary_proven, self.message_role_proven,
                    self.task_inbox_ack))):
            raise ValueError("untrusted CDP linkage metadata")


def _shape(ax_response: object, dom_response: object, *, expected_url: str
           ) -> tuple[str, tuple[int, int, int, int, int, int], tuple[int, ...]]:
    """Validate and join browser-native tree IDs, never inspect AX names."""
    if type(ax_response) is not dict or set(ax_response) != {"nodes"}:
        raise TemporalCDPHold("CDP_BAD_AX")
    ax_nodes = ax_response["nodes"]
    if type(ax_nodes) is not list or not 1 <= len(ax_nodes) <= _CDP_LIMIT:
        raise TemporalCDPHold("CDP_SIZE_LIMIT")
    if type(dom_response) is not dict or set(dom_response) != {"documents", "strings"}:
        raise TemporalCDPHold("CDP_BAD_DOM")
    documents, strings = dom_response["documents"], dom_response["strings"]
    if (type(documents) is not list or not 1 <= len(documents) <= 16
            or type(strings) is not list or not 1 <= len(strings) <= 30_000
            or any(type(string) is not str or len(string) > 120_000
                   for string in strings)
            or sum(len(string) for string in strings) > 1_500_000):
        raise TemporalCDPHold("CDP_SIZE_LIMIT")

    matches = []
    for doc in documents:
        if type(doc) is not dict or type(doc.get("documentURL")) is not int:
            raise TemporalCDPHold("CDP_BAD_DOM")
        index = doc["documentURL"]
        if not 0 <= index < len(strings):
            raise TemporalCDPHold("CDP_BAD_DOM")
        if strings[index] == expected_url:
            matches.append(doc)
    if len(matches) != 1:
        raise TemporalCDPHold("CDP_NO_MAIN")
    tree = matches[0].get("nodes")
    if type(tree) is not dict:
        raise TemporalCDPHold("CDP_BAD_DOM")
    columns = ("parentIndex", "nodeType", "nodeName", "backendNodeId")
    values = [tree.get(column) for column in columns]
    if any(type(value) is not list for value in values):
        raise TemporalCDPHold("CDP_BAD_DOM")
    parents, types, names, backends = values
    n = len(parents)
    if (not 1 <= n <= _CDP_LIMIT or any(len(value) != n for value in values)
            or any(type(value) is not int for value in parents + types + names + backends)
            or any(parent != -1 if index == 0 else not 0 <= parent < index
                   for index, parent in enumerate(parents))
            or any(not 0 <= name < len(strings) for name in names)
            or any(backend < 0 for backend in backends)):
        raise TemporalCDPHold("CDP_BAD_DOM")
    nonzero_backends = [backend for backend in backends if backend]
    if len(set(nonzero_backends)) != len(nonzero_backends):
        raise TemporalCDPHold("CDP_BAD_DOM")

    main = [index for index in range(n)
            if types[index] == 1 and strings[names[index]].lower() == "main"]
    if len(main) != 1:
        raise TemporalCDPHold("CDP_NO_MAIN")
    main_index = main[0]

    def under_main(index: int) -> bool:
        for _ in range(128):
            if index == main_index:
                return True
            if index < 0:
                return False
            index = parents[index]
        raise TemporalCDPHold("CDP_SIZE_LIMIT")

    included = {index for index in range(n) if under_main(index)}
    leaves = {index for index in included if types[index] == 1
              and strings[names[index]].lower() in ("p", "li")}
    elements = sum(types[index] == 1 for index in included)
    if not leaves or not elements:
        raise TemporalCDPHold("CDP_NO_LINK")
    backend_index = {backend: index for index, backend in enumerate(backends)
                     if backend and index in included}

    role_counts = {role: 0 for role in _ROLES}
    linked = []
    seen_ax_ids = set()
    for node in ax_nodes:
        if type(node) is not dict or type(node.get("nodeId")) is not str:
            raise TemporalCDPHold("CDP_BAD_AX")
        node_id = node["nodeId"]
        if not 1 <= len(node_id) <= 256 or node_id in seen_ax_ids:
            raise TemporalCDPHold("CDP_BAD_AX")
        seen_ax_ids.add(node_id)
        backend = node.get("backendDOMNodeId", 0)
        if type(backend) is not int or backend < 0:
            raise TemporalCDPHold("CDP_BAD_AX")
        role = node.get("role", {})
        if (type(role) is not dict or ("value" in role and
                                     type(role["value"]) is not str)):
            raise TemporalCDPHold("CDP_BAD_AX")
        ignored = node.get("ignored", False)
        if type(ignored) is not bool:
            raise TemporalCDPHold("CDP_BAD_AX")
        if ignored:
            continue
        if backend not in backend_index:
            continue
        kind = role.get("value", "other")
        kind = kind if kind in role_counts else "other"
        index = backend_index[backend]
        role_counts[kind] += 1
        linked.append((index, kind))
    linked_leaves = len({index for index, _ in linked if index in leaves})
    if not linked or not linked_leaves:
        raise TemporalCDPHold("CDP_NO_LINK")
    if any(count > _CDP_LIMIT for count in role_counts.values()):
        raise TemporalCDPHold("CDP_SIZE_LIMIT")
    # This digest is of index+role topology only: no AX name, text, document
    # URL, attributes, backend node ID, selectors or user content.
    canonical = "web18-cdp-v1|" + "|".join(
        f"{index}:{kind}" for index, kind in sorted(linked))
    digest = sha256(canonical.encode("ascii")).hexdigest()
    metrics = (n, len(ax_nodes), elements, len(leaves), len(linked), linked_leaves)
    return digest, metrics, tuple(role_counts.values())


def capture_temporal_cdp_linkage(page: object, *, scope: TemporalDOMScope,
                                 revision: int, before_ms: int,
                                 after_ms: int) -> CDPLinkageEvidence:
    """Hash-only DOM → read-only native CDP tree join → hash-only DOM.

    This does not create a browser/tab or interact with a page. A fresh CDP
    session is detached even when a protocol response or validation fails.
    """
    if (type(scope) is not TemporalDOMScope or not scope.pins_verified
            or not scope.exclusive_lease or type(revision) is not int
            or revision < 0 or type(before_ms) is not int
            or type(after_ms) is not int or before_ms < 0
            or not 0 < after_ms - before_ms <= 5_000):
        raise TemporalCDPHold("BAD_SCOPE")
    client = None
    try:
        if page.url != scope.expected_url:
            raise TemporalCDPHold("BAD_SCOPE")
        before = capture_unattributed_delta(
            page, scope=scope, revision=revision, monotonic_ms=before_ms)
        client = page.context.new_cdp_session(page)
        ax = client.send("Accessibility.getFullAXTree", timeout=1_500)
        dom = client.send("DOMSnapshot.captureSnapshot", {
            "computedStyles": [], "includePaintOrder": False,
            "includeDOMRects": False,
        }, timeout=1_500)
        if page.url != scope.expected_url:
            raise TemporalCDPHold("CDP_DOM_DRIFT")
        digest, metrics, roles = _shape(ax, dom, expected_url=scope.expected_url)
        after = capture_unattributed_delta(
            page, scope=scope, revision=revision + 1, monotonic_ms=after_ms)
        if (before.conversation_sha256 != after.conversation_sha256
                or before.task_sha256 != after.task_sha256
                or before.page_sha256 != after.page_sha256
                or before.nodes != after.nodes
                or before.composer_state != after.composer_state
                or before.composer_sha256 != after.composer_sha256
                or before.stop_visible != after.stop_visible
                or page.url != scope.expected_url):
            raise TemporalCDPHold("CDP_DOM_DRIFT")
        return CDPLinkageEvidence(after, digest, *metrics, roles)
    except TemporalCDPHold:
        raise
    except TemporalCaptureHold:
        raise TemporalCDPHold("CDP_DOM_DRIFT") from None
    except (AttributeError, TypeError):
        raise TemporalCDPHold("CDP_UNAVAILABLE") from None
    except Exception:
        raise TemporalCDPHold("CDP_UNEXPECTED") from None
    finally:
        if client is not None:
            try:
                client.detach()
            except Exception:
                # A lost CDP session is a hard HOLD, even if a snapshot read
                # succeeded; never leave an ambiguous live probe as success.
                raise TemporalCDPHold("CDP_DETACH_FAILED") from None
