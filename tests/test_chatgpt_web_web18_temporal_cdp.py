"""Offline fake-CDP checks for read-only DOM/AX backend node ID linkage."""

from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

from ai_agent_engine.chatgpt_web_temporal import TemporalFrame, TemporalNode
from ai_agent_engine.chatgpt_web_temporal_cdp import (
    CDPLinkageEvidence, TemporalCDPHold, _shape, capture_temporal_cdp_linkage,
)
from ai_agent_engine.chatgpt_web_temporal_dom import TemporalDOMScope


URL = ("https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59"
       "/c/01234567-89ab-4cde-8f01-23456789abcd")
SENSITIVE = "private-reply-and-editor-text-do-not-log"


def fake_protocol():
    strings = [URL, "#document", "HTML", "BODY", "MAIN", "DIV", "P",
               "LI", "FOOTER", SENSITIVE]
    dom = {"strings": strings, "documents": [{
        "documentURL": 0,
        "nodes": {
            "parentIndex": [-1, 0, 1, 2, 3, 4, 4, 2],
            "nodeType": [9, 1, 1, 1, 1, 1, 1, 1],
            "nodeName": [1, 2, 3, 4, 5, 6, 7, 8],
            "backendNodeId": [11, 12, 13, 14, 15, 16, 17, 18],
        },
    }]}
    ax = {"nodes": [
        {"nodeId": "main", "backendDOMNodeId": 14,
         "role": {"value": "generic"}, "name": {"value": SENSITIVE}},
        {"nodeId": "paragraph", "backendDOMNodeId": 16,
         "role": {"value": "paragraph"}},
        {"nodeId": "listitem", "backendDOMNodeId": 17,
         "role": {"value": "listitem"}},
        {"nodeId": "outside", "backendDOMNodeId": 18,
         "role": {"value": "button"}},
    ]}
    return ax, dom


def scope(**changes):
    fields = dict(expected_url=URL, conversation_sha256="a" * 64,
                  task_sha256="b" * 64, pins_verified=True,
                  exclusive_lease=True)
    fields.update(changes)
    return TemporalDOMScope(**fields)


def frame(revision=0, tick=1000, **changes):
    values = dict(conversation_sha256="a" * 64, task_sha256="b" * 64,
                  page_sha256="c" * 64, revision=revision, monotonic_ms=tick,
                  nodes=(TemporalNode("d" * 64, "e" * 64, 12,
                                      kind="unattributed"),),
                  composer_state="filled", composer_sha256="f" * 64,
                  stop_visible=False, pins_verified=True,
                  exclusive_lease=True, atomic_capture=True)
    values.update(changes)
    return TemporalFrame(**values)


class FakeSession:
    def __init__(self, page, ax, dom, *, failure=None, detach_failure=False,
                 drift_url=False):
        self.page, self.ax, self.dom = page, ax, dom
        self.failure = failure
        self.detach_failure = detach_failure
        self.drift_url = drift_url
        self.calls = []
        self.detached = False

    def send(self, method, params=None, *, timeout):
        self.calls.append((method, params, timeout))
        if self.failure:
            raise RuntimeError(SENSITIVE)
        if self.drift_url:
            self.page.url = "https://chatgpt.com/another-chat"
        if method == "Accessibility.getFullAXTree":
            return self.ax
        if method == "DOMSnapshot.captureSnapshot":
            return self.dom
        raise AssertionError("unexpected CDP command")

    def detach(self):
        self.detached = True
        if self.detach_failure:
            raise RuntimeError(SENSITIVE)


class FakeContext:
    def __init__(self, session):
        self.session = session
        self.calls = 0

    def new_cdp_session(self, page):
        self.calls += 1
        return self.session


class FakePage:
    def __init__(self, ax=None, dom=None, **changes):
        self.url = URL
        base_ax, base_dom = fake_protocol()
        self.session = FakeSession(self, ax or base_ax, dom or base_dom,
                                   **changes)
        self.context = FakeContext(self.session)


class CDPLinkageTests(unittest.TestCase):
    def assert_hold(self, ax, dom, reason):
        with self.assertRaises(TemporalCDPHold) as caught:
            _shape(ax, dom, expected_url=URL)
        self.assertEqual(caught.exception.reason, reason)
        self.assertNotIn(SENSITIVE, str(caught.exception))

    def test_exact_backend_id_join_excludes_other_page_regions(self):
        ax, dom = fake_protocol()
        digest, metrics, roles = _shape(ax, dom, expected_url=URL)
        self.assertEqual(len(digest), 64)
        self.assertEqual(metrics, (8, 4, 4, 2, 3, 2))
        self.assertEqual(roles, (1, 0, 1, 0, 0, 0, 1, 0))
        self.assertNotIn(SENSITIVE, repr((digest, metrics, roles)))
        self.assertNotIn(URL, repr((digest, metrics, roles)))

    def test_response_strings_and_accessibility_names_never_exported(self):
        ax, dom = fake_protocol()
        ax["nodes"][1]["name"] = {"value": SENSITIVE}
        dom["strings"].append("another-private-message")
        digest, metrics, roles = _shape(ax, dom, expected_url=URL)
        self.assertNotIn(SENSITIVE, repr((digest, metrics, roles)))
        self.assertNotIn("another-private-message", repr((digest, metrics, roles)))

    def test_same_structure_deterministic_and_role_change_detectable(self):
        ax, dom = fake_protocol()
        first = _shape(ax, dom, expected_url=URL)[0]
        self.assertEqual(_shape(deepcopy(ax), deepcopy(dom), expected_url=URL)[0],
                         first)
        ax["nodes"][1]["role"]["value"] = "heading"
        self.assertNotEqual(_shape(ax, dom, expected_url=URL)[0], first)

    def test_author_word_as_ax_role_does_not_prove_sender(self):
        ax, dom = fake_protocol()
        ax["nodes"][1]["role"]["value"] = "assistant"
        _, _, roles = _shape(ax, dom, expected_url=URL)
        self.assertEqual(roles[-1], 1)  # fixed "other" category only

    def test_ignored_ax_nodes_never_inflate_linked_counts(self):
        ax, dom = fake_protocol()
        ax["nodes"][1]["ignored"] = True
        _, metrics, roles = _shape(ax, dom, expected_url=URL)
        self.assertEqual(metrics[-2:], (2, 1))
        self.assertEqual(roles[0], 0)
        ax["nodes"][2]["ignored"] = "true"
        self.assert_hold(ax, dom, "CDP_BAD_AX")

    def test_wrong_document_and_ambiguous_page_hold(self):
        ax, dom = fake_protocol()
        wrong = deepcopy(dom)
        wrong["documents"][0]["documentURL"] = 9
        self.assert_hold(ax, wrong, "CDP_NO_MAIN")
        duplicate = deepcopy(dom)
        duplicate["documents"].append(deepcopy(duplicate["documents"][0]))
        self.assert_hold(ax, duplicate, "CDP_NO_MAIN")

    def test_no_main_or_duplicate_main_holds(self):
        ax, dom = fake_protocol()
        missing = deepcopy(dom)
        missing["strings"][4] = "ARTICLE"
        self.assert_hold(ax, missing, "CDP_NO_MAIN")
        duplicate = deepcopy(dom)
        duplicate["documents"][0]["nodes"]["nodeName"][4] = 4
        self.assert_hold(ax, duplicate, "CDP_NO_MAIN")

    def test_bad_columns_and_parent_relations_hold(self):
        ax, dom = fake_protocol()
        for bad in (lambda x: x["documents"][0]["nodes"].pop("backendNodeId"),
                    lambda x: x["documents"][0]["nodes"]["parentIndex"].__setitem__(4, 7),
                    lambda x: x["documents"][0]["nodes"]["backendNodeId"].__setitem__(5, 14),
                    lambda x: x["documents"][0]["nodes"]["nodeType"].__setitem__(5, True),
                    lambda x: x["documents"][0]["nodes"]["nodeName"].__setitem__(5, 999),
                    lambda x: x["documents"][0]["nodes"]["parentIndex"].__setitem__(0, 0)):
            candidate = deepcopy(dom)
            bad(candidate)
            with self.subTest(candidate=candidate["documents"][0]["nodes"]):
                self.assert_hold(ax, candidate, "CDP_BAD_DOM")

    def test_missing_or_duplicate_ax_ids_hold(self):
        ax, dom = fake_protocol()
        for change in (lambda x: x["nodes"][0].pop("nodeId"),
                       lambda x: x["nodes"][1].__setitem__("nodeId", "main"),
                       lambda x: x["nodes"][1].__setitem__("backendDOMNodeId", True),
                       lambda x: x["nodes"][1].__setitem__("role", {"value": 6})):
            candidate = deepcopy(ax)
            change(candidate)
            self.assert_hold(candidate, dom, "CDP_BAD_AX")

    def test_only_outside_ax_or_zero_leaf_links_hold(self):
        ax, dom = fake_protocol()
        ax["nodes"] = ax["nodes"][3:]
        self.assert_hold(ax, dom, "CDP_NO_LINK")
        ax, dom = fake_protocol()
        ax["nodes"] = ax["nodes"][:1]
        self.assert_hold(ax, dom, "CDP_NO_LINK")

    def test_wrong_types_and_oversized_responses_hold(self):
        ax, dom = fake_protocol()
        self.assert_hold(None, dom, "CDP_BAD_AX")
        self.assert_hold(ax, None, "CDP_BAD_DOM")
        self.assert_hold({"nodes": ax["nodes"], "url": SENSITIVE}, dom,
                         "CDP_BAD_AX")
        self.assert_hold(ax, {"documents": dom["documents"], "strings": []},
                         "CDP_SIZE_LIMIT")
        large = deepcopy(dom)
        large["strings"].extend(["x" * 100_000] * 16)
        self.assert_hold(ax, large, "CDP_SIZE_LIMIT")
        self.assert_hold({"nodes": [ax["nodes"][0]] * 12_001}, dom,
                         "CDP_SIZE_LIMIT")

    def test_source_only_page_linkage_with_bounded_read_commands(self):
        page = FakePage()
        with patch("ai_agent_engine.chatgpt_web_temporal_cdp.capture_unattributed_delta",
                   side_effect=[frame(), frame(revision=1, tick=1001)]) as observer:
            evidence = capture_temporal_cdp_linkage(page, scope=scope(),
                                                    revision=0, before_ms=1000,
                                                    after_ms=1001)
        self.assertTrue(page.session.detached)
        self.assertEqual(page.context.calls, 1)
        self.assertEqual(page.session.calls, [
            ("Accessibility.getFullAXTree", None, 1500),
            ("DOMSnapshot.captureSnapshot", {
                "computedStyles": [], "includePaintOrder": False,
                "includeDOMRects": False,
            }, 1500),
        ])
        self.assertEqual(observer.call_count, 2)
        self.assertEqual(evidence.linked_leaf_elements, 2)
        self.assertFalse(evidence.boundary_proven)
        self.assertFalse(evidence.message_role_proven)
        self.assertFalse(evidence.task_inbox_ack)
        self.assertNotIn(SENSITIVE, repr(evidence))

    def test_bad_scope_does_not_create_session_or_read_page(self):
        page = FakePage()
        for before_ms, after_ms in ((1000, 1000), (1000, 9000), (-1, 1000)):
            with self.assertRaises(TemporalCDPHold) as caught:
                capture_temporal_cdp_linkage(page, scope=scope(), revision=0,
                                             before_ms=before_ms,
                                             after_ms=after_ms)
            self.assertEqual(caught.exception.reason, "BAD_SCOPE")
        self.assertEqual(page.context.calls, 0)

    def test_url_or_dom_drift_holds_with_detach(self):
        for options, changed in (({"drift_url": True}, False),
                                 ({}, True)):
            page = FakePage(**options)
            before = frame()
            after = (replace(frame(revision=1, tick=1001),
                             page_sha256="0" * 64) if changed
                     else frame(revision=1, tick=1001))
            with patch("ai_agent_engine.chatgpt_web_temporal_cdp.capture_unattributed_delta",
                       side_effect=[before, after]):
                with self.assertRaises(TemporalCDPHold) as caught:
                    capture_temporal_cdp_linkage(page, scope=scope(), revision=0,
                                                 before_ms=1000, after_ms=1001)
            self.assertEqual(caught.exception.reason, "CDP_DOM_DRIFT")
            self.assertTrue(page.session.detached)

    def test_private_cdp_exception_and_detach_failure_sanitized(self):
        for options, reason in (({"failure": True}, "CDP_UNEXPECTED"),
                                ({"detach_failure": True}, "CDP_DETACH_FAILED")):
            page = FakePage(**options)
            with patch("ai_agent_engine.chatgpt_web_temporal_cdp.capture_unattributed_delta",
                       side_effect=[frame(), frame(revision=1, tick=1001)]):
                with self.assertRaises(TemporalCDPHold) as caught:
                    capture_temporal_cdp_linkage(page, scope=scope(), revision=0,
                                                 before_ms=1000, after_ms=1001)
            self.assertEqual(caught.exception.reason, reason)
            self.assertNotIn(SENSITIVE, str(caught.exception))
            self.assertTrue(page.session.detached)

    def test_weak_evidence_cannot_be_accepted_as_send_correlation(self):
        ax, dom = fake_protocol()
        digest, metrics, roles = _shape(ax, dom, expected_url=URL)
        data = CDPLinkageEvidence(frame(), digest, *metrics, roles)
        self.assertFalse(data.boundary_proven)
        for changes in (dict(boundary_proven=True),
                        dict(message_role_proven=True),
                        dict(task_inbox_ack=True),
                        dict(linked_leaf_elements=3),
                        dict(ax_role_counts=roles[:-1] + (True,))):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    replace(data, **changes)


if __name__ == "__main__":
    unittest.main()
