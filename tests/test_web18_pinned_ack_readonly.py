"""WEB-18: pinned chat marker evidence, cleanup, and one-tab boundaries."""

from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


SOURCE = (Path(__file__).resolve().parents[1] /
          "ops/admin-scripts/web18_pinned_ack_readonly.py")
spec = importlib.util.spec_from_file_location("web18_pinned_ack_readonly", SOURCE)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PROJECT = mod.PROJECT_ID
CHAT = ("https://chatgpt.com/g/" + PROJECT +
        "-ai-agent-engine/c/12345678-1234-1234-1234-123456789abc")
OTHER = ("https://chatgpt.com/g/" + PROJECT +
         "-ai-agent-engine/c/12345678-1234-1234-1234-123456789abd")
GLOBAL = "https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc"
ALIAS = ("https://chatgpt.com/g/" + PROJECT +
         "-renamed/c/12345678-1234-1234-1234-123456789abc")
OTHER_PROJECT = "https://chatgpt.com/g/another-project/c/12345678-1234-1234-1234-123456789abc"


class Editor:
    def count(self):
        return 1

    def is_visible(self):
        return True

    def evaluate(self, expression):
        if "childElementCount" in expression:
            return [5, 1]
        if "trim()" in expression:
            return True
        raise AssertionError("unexpected editor access")


class Anchors:
    def __init__(self, entries):
        self.entries = entries

    def count(self):
        return len(self.entries)

    def evaluate_all(self, expression):
        if "Exact Token Reply" not in expression or "getAttribute('href')" not in expression:
            raise AssertionError("unreviewed DOM enumeration")
        return [{"href": href, "hint": label == "Exact Token Reply"}
                for href, label in self.entries]


class OriginalPage:
    def __init__(self, url, entries=()):
        self.url = url
        self.editor = Editor()
        self.anchors = Anchors(entries)

    def locator(self, selector):
        if selector == '[contenteditable="true"][role="textbox"]':
            return self.editor
        if selector == 'a[href]':
            return self.anchors
        raise AssertionError("unexpected selector")


class MainLocator:
    def wait_for(self, **kwargs):
        if kwargs != {"state": "visible", "timeout": 12000}:
            raise AssertionError("unexpected read-only wait")


class TempPage:
    def __init__(self, context):
        self.context = context
        self.url = "about:blank"

    def goto(self, url, **kwargs):
        if kwargs != {"wait_until": "domcontentloaded", "timeout": 25000}:
            raise AssertionError("unreviewed navigation")
        self.url = OTHER if self.context.redirect else url
        if self.context.navigation_error:
            raise TimeoutError("forced disposable navigation error")

    def locator(self, selector):
        assert selector == "main"
        return MainLocator()

    def wait_for_function(self, expression, **kwargs):
        assert kwargs == {"timeout": 20000}
        assert "WEB18_OK_7f4e97d3c218" in expression
        assert "This is an authorized one-message connection check" in expression
        self.context.content_wait_count += 1
        if self.context.redirect_after_wait_url is not None:
            self.url = self.context.redirect_after_wait_url
        if self.context.wait_timeout:
            raise TimeoutError("simulated content wait timeout")

    def evaluate(self, expression):
        assert "WEB18_OK_7f4e97d3c218" in expression
        self.context.evaluate_count += 1
        if "boundary_safely_observed" in expression:
            if self.context.boundary_redirect:
                self.url = OTHER
            if self.context.boundary_malformed:
                return {"boundary_safely_observed": True,
                        "boundary_proven": True, "raw_text": "secret"}
            return {"boundary_safely_observed": True,
                    "boundary_proven": False, "branches_separate": True,
                    "semantic_label_pair": False,
                    "region_exclusive_candidate": False,
                    "region_candidate_reason": "UNSCOPED",
                    "prompt_extra_text_kind": "none",
                    "reply_extra_text_kind": "none",
                    "prompt_extra_text_nodes": 0,
                    "reply_extra_text_nodes": 0,
                    "prompt_heading_level": "none",
                    "reply_heading_level": "none",
                    "prompt_heading_presentation": "none",
                    "reply_heading_presentation": "none",
                    "prompt_heading_speaker": "none",
                    "reply_heading_speaker": "none",
                    "prompt_accessible_label": "none",
                    "reply_accessible_label": "none",
                    "boundary_reason": "TOPOLOGY_ONLY", "common_tag": "main",
                    "prompt_branch_tag": "section",
                    "reply_branch_tag": "section", "common_child_count": 2,
                    "prompt_branch_depth": 2, "reply_branch_depth": 2}
        if "semantic_safely_observed" in expression:
            if self.context.semantic_redirect:
                self.url = OTHER
            if self.context.semantic_malformed:
                return {"semantic_safely_observed": True,
                        "prompt_semantic": [{"raw_label": "private content"}],
                        "reply_semantic": []}
            return {"semantic_safely_observed": True,
                    "prompt_semantic": [{"tag": "div", "child_elements": 2,
                     "button_count": 1, "control_hints": ["edit"],
                     "buttons_truncated": False, "peer_within": False,
                     "layout": "right", "author_attribute_present": False}],
                    "reply_semantic": [{"tag": "div", "child_elements": 2,
                     "button_count": 2, "control_hints": ["copy", "good"],
                     "buttons_truncated": False, "peer_within": False,
                     "layout": "left", "author_attribute_present": False}]}
        if "role_match_reason" in expression:
            if self.context.matcher_redirect:
                self.url = OTHER
            if self.context.matcher_malformed:
                return {"raw_url": "https://not-a-permitted-output.example/"}
            return {"role_match_safely_evaluated": True,
                    "prompt_role_proven": False,
                    "ack_role_proven": False,
                    "message_pair_verified": False,
                    "role_match_reason": "NO_AUTHOR"}
        if "structure_safely_observed" in expression:
            if self.context.structure_redirect:
                self.url = OTHER
            chain = [
                {"tag": "div", "role": "none", "testid_hint": "conversation-turn",
                 "class_hints": ["group"], "child_elements": 3},
                {"tag": "main", "role": "none", "testid_hint": "none",
                 "class_hints": [], "child_elements": 8},
            ]
            if self.context.structure_malformed:
                chain[0] = {**chain[0], "testid_hint":
                            "conversation-turn-12345678-1234-1234-1234-123456789abc"}
            return {"structure_safely_observed": True,
                    "prompt_before_ack": True,
                    "same_turn_container": False,
                    "prompt_chain": chain,
                    "reply_chain": [*chain]}
        return {"main_visible": True,
                "known_prompt_visible": self.context.text_nodes_present,
                "user_role_visible": self.context.user_role_present,
                "separate_ack_visible": (self.context.reply_present
                                         and self.context.text_nodes_present),
                "assistant_role_visible": self.context.assistant_role_present,
                "prompt_text_nodes": 1 if self.context.text_nodes_present else 0,
                "standalone_ack_nodes": (1 if self.context.reply_present
                                         and self.context.text_nodes_present else 0),
                "document_ready": True,
                "main_prompt_present": self.context.body_prompt_present,
                "body_prompt_present": self.context.body_prompt_present,
                "challenge_title_visible": False,
                "main_chars": 180 if self.context.body_prompt_present else 20,
                "body_chars": 430 if self.context.body_prompt_present else 60,
                "main_marker_occurrences": self.context.body_marker_count,
                "body_marker_occurrences": self.context.body_marker_count,
                "user_role_count": 1 if self.context.user_role_present else 0,
                "assistant_role_count": 1 if self.context.assistant_role_present else 0}

    def close(self, **kwargs):
        assert kwargs == {"run_before_unload": False}
        if self.context.close_error:
            raise RuntimeError("simulated Playwright close failure")
        self.context.pages.remove(self)


class Context:
    def __init__(self, entries, *, reply_present=True, user_role_present=True,
                 assistant_role_present=True, redirect=False,
                 navigation_error=False, close_error=False,
                 redirect_after_wait=False, wait_timeout=False,
                 text_nodes_present=True, body_prompt_present=True,
                 body_marker_count=2, redirect_after_wait_url=None,
                 structure_malformed=False, structure_redirect=False,
                 matcher_malformed=False, matcher_redirect=False,
                 semantic_malformed=False, semantic_redirect=False,
                 boundary_malformed=False, boundary_redirect=False):
        self.reply_present = reply_present
        self.user_role_present = user_role_present
        self.assistant_role_present = assistant_role_present
        self.redirect = redirect
        self.navigation_error = navigation_error
        self.close_error = close_error
        self.redirect_after_wait_url = (OTHER if redirect_after_wait
                                        else redirect_after_wait_url)
        self.wait_timeout = wait_timeout
        self.text_nodes_present = text_nodes_present
        self.body_prompt_present = body_prompt_present
        self.body_marker_count = body_marker_count
        self.structure_malformed = structure_malformed
        self.structure_redirect = structure_redirect
        self.matcher_malformed = matcher_malformed
        self.matcher_redirect = matcher_redirect
        self.semantic_malformed = semantic_malformed
        self.semantic_redirect = semantic_redirect
        self.boundary_malformed = boundary_malformed
        self.boundary_redirect = boundary_redirect
        self.content_wait_count = 0
        self.evaluate_count = 0
        self.pages = [OriginalPage("https://chatgpt.com/"),
                      OriginalPage("https://chatgpt.com/g/" + PROJECT +
                                   "-ai-agent-engine", entries)]
        self.new_page_count = 0

    def new_page(self):
        self.new_page_count += 1
        page = TempPage(self)
        self.pages.append(page)
        return page


def probe(entries, **kwargs):
    context = Context(entries, **kwargs)
    browser = types.SimpleNamespace(contexts=[context])

    class Playwright:
        def __enter__(self):
            self.chromium = types.SimpleNamespace(connect_over_cdp=lambda *a, **k: browser)
            return self

        def __exit__(self, *_args):
            return False

    package = types.ModuleType("playwright")
    sync = types.ModuleType("playwright.sync_api")
    sync.sync_playwright = Playwright
    script = mod.CHILD_PROBE.replace(mod.PIN_SHA256,
                                     hashlib.sha256(CHAT.encode("ascii")).hexdigest())
    assert script != mod.CHILD_PROBE
    output = io.StringIO()
    with patch.dict(sys.modules, {"playwright": package,
                                  "playwright.sync_api": sync}):
        with redirect_stdout(output):
            exec(script, {"__name__": "__approved_read_only__"})
    return mod.parse_child(output.getvalue()), context


class PinnedAckTests(unittest.TestCase):
    def test_only_exact_hashed_target_opens_and_closes(self):
        record, context = probe([(CHAT, "Exact Token Reply"),
                                 (OTHER, "Other project chat")])
        self.assertTrue(record["unique_pinned_title"])
        self.assertTrue(record["temporary_created"])
        self.assertTrue(record["temporary_closed"])
        self.assertTrue(record["url_stayed_pinned"])
        self.assertTrue(record["known_prompt_visible"])
        self.assertTrue(record["user_role_visible"])
        self.assertTrue(record["separate_ack_visible"])
        self.assertTrue(record["assistant_role_visible"])
        self.assertTrue(record["content_wait_met"])
        self.assertEqual(record["initial_route_class"], "pinned")
        self.assertEqual(record["final_route_class"], "pinned")
        self.assertEqual(record["final_url_sha256"], hashlib.sha256(CHAT.encode()).hexdigest())
        self.assertTrue(record["same_chat_final"])
        self.assertTrue(record["url_stable_for_read"])
        self.assertTrue(record["structure_safely_observed"])
        self.assertTrue(record["prompt_before_ack"])
        self.assertFalse(record["same_turn_container"])
        self.assertEqual(record["prompt_chain"][0]["testid_hint"],
                         "conversation-turn")
        self.assertTrue(record["body_prompt_present"])
        self.assertEqual(record["body_marker_occurrences"], 2)
        self.assertTrue(record["originals_preserved"])
        self.assertTrue(record["drafts_after"])
        self.assertEqual((record["before_pages"], record["after_pages"]), (2, 2))
        self.assertEqual(context.new_page_count, 1)
        self.assertEqual(context.content_wait_count, 1)
        self.assertEqual(context.evaluate_count, 5)
        self.assertEqual(record["role_match_reason"], "NO_AUTHOR")
        self.assertFalse(record["message_pair_verified"])
        self.assertTrue(record["semantic_safely_observed"])
        self.assertTrue(record["boundary_safely_observed"])
        self.assertTrue(record["branches_separate"])
        self.assertFalse(record["boundary_proven"])
        self.assertFalse(record["semantic_label_pair"])
        self.assertEqual(record["prompt_accessible_label"], "none")
        self.assertEqual(record["reply_accessible_label"], "none")
        self.assertEqual(record["boundary_reason"], "TOPOLOGY_ONLY")
        self.assertEqual(record["prompt_semantic"][0]["control_hints"], ["edit"])
        self.assertEqual(record["reply_semantic"][0]["control_hints"], ["copy", "good"])

    def test_structure_rejects_raw_testid_without_export(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                structure_malformed=True)
        self.assertFalse(record["structure_safely_observed"])
        self.assertEqual(record["prompt_chain"], [])
        self.assertEqual(record["reply_chain"], [])
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_redirect_during_structure_probe_invalidates_read(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                structure_redirect=True)
        self.assertFalse(record["url_stable_for_read"])
        self.assertEqual(record["final_route_class"], "different_conversation")
        self.assertFalse(record["structure_safely_observed"])
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_redirect_during_role_matcher_revokes_prior_dom_evidence(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                matcher_redirect=True)
        self.assertFalse(record["url_stable_for_read"])
        self.assertFalse(record["message_pair_verified"])
        self.assertFalse(record["structure_safely_observed"])
        self.assertEqual(record["role_match_reason"], "UNEXPECTED_DOM")
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_malformed_role_match_metadata_cannot_escape_child(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                matcher_malformed=True)
        self.assertFalse(record["message_pair_verified"])
        self.assertEqual(record["role_match_reason"], "NOT_EVALUATED")
        self.assertEqual(context.evaluate_count, 5)
        self.assertTrue(record["temporary_closed"])

    def test_redirect_during_semantic_probe_revokes_all_evidence(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                semantic_redirect=True)
        self.assertFalse(record["url_stable_for_read"])
        self.assertFalse(record["semantic_safely_observed"])
        self.assertEqual(record["prompt_semantic"], [])
        self.assertEqual(record["role_match_reason"], "UNEXPECTED_DOM")
        self.assertEqual(context.evaluate_count, 4)
        self.assertTrue(record["temporary_closed"])

    def test_untrusted_semantic_metadata_not_exported(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                semantic_malformed=True)
        self.assertFalse(record["semantic_safely_observed"])
        self.assertEqual(record["prompt_semantic"], [])
        self.assertEqual(context.evaluate_count, 5)
        self.assertTrue(record["temporary_closed"])

    def test_untrusted_boundary_metadata_never_becomes_verified(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                boundary_malformed=True)
        self.assertFalse(record["boundary_safely_observed"])
        self.assertFalse(record["boundary_proven"])
        self.assertEqual(record["boundary_reason"], "NOT_EVALUATED")
        self.assertEqual(context.evaluate_count, 5)
        self.assertTrue(record["temporary_closed"])

    def test_redirect_during_boundary_probe_revokes_all_dom_evidence(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                boundary_redirect=True)
        self.assertFalse(record["url_stable_for_read"])
        self.assertFalse(record["boundary_safely_observed"])
        self.assertFalse(record["branches_separate"])
        self.assertEqual(record["boundary_reason"], "UNEXPECTED_DOM")
        self.assertFalse(record["message_pair_verified"])
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(context.evaluate_count, 5)

    def test_parent_rejects_forged_boundary_proof(self):
        record, _ = probe([(CHAT, "Exact Token Reply")])
        for change in (
            {"boundary_proven": True},
            {"boundary_reason": "VERIFIED"},
            {"common_tag": "private-class"},
            {"common_child_count": 100},
            {"branches_separate": False},
            {"semantic_label_pair": True},
            {"region_exclusive_candidate": True},
            {"region_candidate_reason": "EXCLUSIVE_TEXT_ONLY"},
            {"region_candidate_reason": "raw-private-label"},
            {"region_candidate_reason": "NOT_EVALUATED"},
            {"prompt_extra_text_kind": "raw-private-label"},
            {"prompt_extra_text_kind": "button"},
            {"prompt_extra_text_nodes": 1},
            {"region_candidate_reason": "EXTRA_VISIBLE_TEXT"},
            {"reply_extra_text_nodes": 100},
            {"reply_extra_text_nodes": True},
            {"prompt_heading_level": "h3"},
            {"prompt_heading_presentation": "sr_only"},
            {"prompt_heading_speaker": "assistant"},
            {"prompt_heading_speaker": "private-chat-name"},
            {"reply_heading_level": "http://private"},
            {"prompt_accessible_label": "https://private.example"},
            {"boundary_safely_observed": True, "boundary_reason": "SAME_BRANCH"},
        ):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps({
                    **record, **change,
                }))

    def test_parent_accepts_only_hint_pair_without_elevating_role(self):
        record, _ = probe([(CHAT, "Exact Token Reply")])
        candidate = {**record, "semantic_label_pair": True,
                     "prompt_accessible_label": "user",
                     "reply_accessible_label": "assistant"}
        parsed = mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(candidate))
        self.assertTrue(parsed["semantic_label_pair"])
        self.assertFalse(parsed["boundary_proven"])
        self.assertFalse(parsed["message_pair_verified"])
        self.assertEqual(parsed["role_match_reason"], "NO_AUTHOR")

    def test_parent_accepts_bounded_extra_text_metadata_without_role_proof(self):
        record, _ = probe([(CHAT, "Exact Token Reply")])
        candidate = {**record, "region_candidate_reason": "EXTRA_VISIBLE_TEXT",
                     "prompt_extra_text_kind": "button", "prompt_extra_text_nodes": 2,
                     "reply_extra_text_kind": "paragraph", "reply_extra_text_nodes": 1}
        parsed = mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(candidate))
        self.assertFalse(parsed["region_exclusive_candidate"])
        self.assertEqual(parsed["prompt_extra_text_nodes"], 2)
        self.assertFalse(parsed["boundary_proven"])
        self.assertFalse(parsed["message_pair_verified"])

    def test_heading_hint_metadata_cannot_override_role_or_ack(self):
        record, _ = probe([(CHAT, "Exact Token Reply")])
        candidate = {**record, "region_candidate_reason": "EXTRA_VISIBLE_TEXT",
                     "prompt_extra_text_kind": "heading", "prompt_extra_text_nodes": 1,
                     "reply_extra_text_kind": "heading", "reply_extra_text_nodes": 1,
                     "prompt_heading_level": "h3", "reply_heading_level": "h3",
                     "prompt_heading_presentation": "visible",
                     "reply_heading_presentation": "sr_only",
                     "prompt_heading_speaker": "user",
                     "reply_heading_speaker": "assistant"}
        parsed = mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(candidate))
        self.assertEqual(parsed["prompt_heading_speaker"], "user")
        self.assertEqual(parsed["reply_heading_speaker"], "assistant")
        self.assertFalse(parsed["boundary_proven"])
        self.assertFalse(parsed["message_pair_verified"])
        self.assertEqual(parsed["role_match_reason"], "NO_AUTHOR")
        for change in (
            {"prompt_heading_level": "h4", "prompt_heading_speaker": "none"},
            {"reply_heading_presentation": "aria_hidden"},
            {"reply_heading_level": "ambiguous"},
            {"reply_heading_level": "none"},
        ):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps({
                    **candidate, **change,
                }))

    def test_parent_parser_rejects_forged_verified_role_flags(self):
        record, _context = probe([(CHAT, "Exact Token Reply")])
        for edits in (
            {"role_match_reason": "VERIFIED"},
            {"message_pair_verified": True},
            {"role_match_reason": "VERIFIED", "message_pair_verified": True},
            {"role_match_reason": "raw private metadata"},
        ):
            with self.subTest(edits=edits), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps({
                    **record, **edits,
                }))

    def test_bounded_content_wait_timeout_returns_diagnostics_and_closes(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                wait_timeout=True, body_prompt_present=False,
                                body_marker_count=0, text_nodes_present=False)
        self.assertFalse(record["content_wait_met"])
        self.assertFalse(record["body_prompt_present"])
        self.assertEqual(record["body_marker_occurrences"], 0)
        self.assertTrue(record["document_ready"])
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(context.content_wait_count, 1)

    def test_bounded_body_counts_disambiguate_split_or_outside_main_text(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                text_nodes_present=False)
        self.assertFalse(record["known_prompt_visible"])
        self.assertFalse(record["separate_ack_visible"])
        self.assertTrue(record["body_prompt_present"])
        self.assertEqual(record["body_marker_occurrences"], 2)
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_redirect_during_wait_fails_closed_without_evaluating_content(self):
        record, context = probe([(CHAT, "Exact Token Reply")],
                                redirect_after_wait=True)
        self.assertFalse(record["url_stayed_pinned"])
        self.assertFalse(record["known_prompt_visible"])
        self.assertEqual(record["final_route_class"], "different_conversation")
        self.assertEqual(record["final_url_sha256"], "")
        self.assertEqual(context.evaluate_count, 0)
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_same_id_canonical_routes_are_classified_without_becoming_pins(self):
        for url, expected in ((GLOBAL, "same_global_conversation"),
                              (ALIAS, "same_project_variant"),
                              (CHAT + "/", "same_project_variant")):
            with self.subTest(expected=expected):
                record, context = probe([(CHAT, "Exact Token Reply")],
                                        redirect_after_wait_url=url)
                self.assertTrue(record["content_wait_met"])
                self.assertTrue(record["same_chat_final"])
                self.assertTrue(record["url_stable_for_read"])
                self.assertFalse(record["url_stayed_pinned"])
                self.assertEqual(record["final_route_class"], expected)
                self.assertEqual(record["final_url_sha256"],
                                 hashlib.sha256(url.encode()).hexdigest())
                self.assertTrue(record["known_prompt_visible"])
                self.assertEqual(context.evaluate_count, 5)
                self.assertTrue(record["temporary_closed"])
                self.assertEqual(len(context.pages), 2)

    def test_unknown_and_other_project_redirects_do_not_read_content(self):
        for url, expected in ((OTHER_PROJECT, "same_other_project"),
                              ("https://chatgpt.com/", "home"),
                              ("https://chatgpt.com/g/" + PROJECT + "-ai-agent-engine",
                               "project_landing"),
                              ("https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc?x=1",
                               "parameters_present"),
                              ("https://untrusted.example/c/12345678-1234-1234-1234-123456789abc",
                               "foreign_origin")):
            with self.subTest(expected=expected):
                record, context = probe([(CHAT, "Exact Token Reply")],
                                        redirect_after_wait_url=url)
                self.assertTrue(record["content_wait_met"])
                self.assertEqual(record["final_route_class"], expected)
                self.assertEqual(record["final_url_sha256"], "")
                self.assertFalse(record["same_chat_final"])
                self.assertEqual(context.evaluate_count, 0)
                self.assertTrue(record["temporary_closed"])
                self.assertEqual(len(context.pages), 2)

    def test_wrong_hash_or_multiple_title_matches_cannot_navigate(self):
        for entries in (
            [(OTHER, "Exact Token Reply")],
            [(CHAT, "Exact Token Reply"), (OTHER, "Exact Token Reply")],
        ):
            with self.subTest(entries=entries):
                record, context = probe(entries)
                self.assertFalse(record["unique_pinned_title"])
                self.assertFalse(record["temporary_created"])
                self.assertEqual(context.new_page_count, 0)

    def test_missing_reply_is_not_confirmed_even_when_tab_closes(self):
        record, _ = probe([(CHAT, "Exact Token Reply")], reply_present=False)
        self.assertFalse(record["separate_ack_visible"])
        self.assertEqual(record["standalone_ack_nodes"], 0)
        self.assertTrue(record["temporary_closed"])

    def test_reply_and_request_must_have_proven_chatgpt_roles(self):
        for absent in ("user_role_present", "assistant_role_present"):
            record, context = probe([(CHAT, "Exact Token Reply")], **{absent: False})
            self.assertFalse(record["user_role_visible"] if absent == "user_role_present"
                             else record["assistant_role_visible"])
            self.assertTrue(record["temporary_closed"])
            self.assertEqual(len(context.pages), 2)

    def test_navigation_error_still_closes_temporary_tab(self):
        record, context = probe([(CHAT, "Exact Token Reply")], navigation_error=True)
        self.assertTrue(record["temporary_created"])
        self.assertFalse(record["temporary_navigated"])
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_redirect_is_hold_and_closed(self):
        record, context = probe([(CHAT, "Exact Token Reply")], redirect=True)
        self.assertFalse(record["url_stayed_pinned"])
        self.assertEqual(record["initial_route_class"], "different_conversation")
        self.assertEqual(context.content_wait_count, 0)
        self.assertTrue(record["temporary_closed"])
        self.assertEqual(len(context.pages), 2)

    def test_uncertain_close_keeps_explicit_hold_metadata(self):
        record, context = probe([(CHAT, "Exact Token Reply")], close_error=True)
        self.assertFalse(record["temporary_closed"])
        self.assertFalse(record["originals_preserved"])
        self.assertEqual(record["after_pages"], 3)
        self.assertEqual(len(context.pages), 3)

    def test_parser_rejects_untrusted_private_url_fields(self):
        record, _ = probe([(CHAT, "Exact Token Reply")])
        bad = {**record, "private_url": CHAT}
        import json
        with self.assertRaises(RuntimeError):
            mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(bad))
        bad = {**record, "temporary_closed": 1}
        with self.assertRaises(RuntimeError):
            mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(bad))
        for bad in ({**record, "final_route_class": "https://chatgpt.com/secret"},
                    {**record, "final_url_sha256": CHAT},
                    {**record, "final_route_class": "home", "final_url_sha256": "f" * 64}):
            with self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(bad))
        bad = {**record, "prompt_chain": [{**record["prompt_chain"][0],
                                            "testid_hint": "secret-uuid"}]}
        with self.assertRaises(RuntimeError):
            mod.parse_child("WEB18_PINNED_ACK_CHILD " + json.dumps(bad))


if __name__ == "__main__":
    unittest.main()
