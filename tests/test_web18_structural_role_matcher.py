"""WEB-18: explicit DOM identity, not CSS hints, proves message roles.

Use isolated local Chromium when available, otherwise a dependency-free Node
DOM test double. Neither opens an account, Netcup profile, or ChatGPT tab.
"""

from html import escape
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import unittest


SOURCE = (Path(__file__).resolve().parents[1] /
          "ops/admin-scripts/web18_pinned_ack_readonly.py")
spec = importlib.util.spec_from_file_location("web18_pinned_ack_readonly_matcher", SOURCE)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TOKEN = "WEB18_OK_7f4e97d3c218"
PROMPT = "This is an authorized one-message connection check " + TOKEN
HARNESS = Path(__file__).resolve().parent / "fixtures/web18_role_dom_harness.js"


class FixtureParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = None
        self.stack = []

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "attributes": dict(attrs), "children": []}
        if self.stack:
            self.stack[-1]["children"].append(element)
        else:
            assert self.root is None
            self.root = element
        self.stack.append(element)

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1]["tag"] == tag
        self.stack.pop()

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]["children"].append({"tag": "#text", "text": data})


def turn(index, role, text, *, tag="p", testid=None, extra="", classes=""):
    attr = (f' data-message-author-role="{escape(role)}"' if role else "")
    identity = testid if testid is not None else f"conversation-turn-{index}"
    return (f'<section data-testid="{escape(identity)}">'
            f'<div class="{escape(classes)}"{attr}>'
            f'<{tag} {extra}>{escape(text)}</{tag}></div></section>')


class StructuralRoleMatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = None
        cls.node_executable = shutil.which("node")
        executable = shutil.which("chromium") or shutil.which("chromium-browser")
        if executable:
            try:
                from playwright.sync_api import sync_playwright
                cls.runtime = sync_playwright().start()
                cls.browser = cls.runtime.chromium.launch(
                    headless=True, executable_path=executable,
                    args=["--no-sandbox", "--disable-gpu"])
            except Exception:
                if hasattr(cls, "runtime"):
                    cls.runtime.stop()
        if cls.browser is None and cls.node_executable is None:
            raise unittest.SkipTest("no local JavaScript DOM execution runtime")

    @classmethod
    def tearDownClass(cls):
        if cls.browser is not None:
            cls.browser.close()
            cls.runtime.stop()

    def observe(self, body, script=None):
        script = script or mod.ROLE_MATCHER_JS
        if self.browser is not None:
            page = self.browser.new_page()
            try:
                # HTML parsing repairs nested heading tags. Build this adversarial
                # DOM explicitly so Chromium and the DOM test double see the same tree.
                nested = "<h3><h4>ChatGPT said:</h4></h3>"
                parsed_body = body.replace(nested, '<h3 id="nested-heading-fixture"></h3>')
                page.set_content(f"<html><body><main>{parsed_body}</main></body></html>")
                if nested in body:
                    page.evaluate("""() => {
                        const inner = document.createElement('h4');
                        inner.textContent = 'ChatGPT said:';
                        document.querySelector('#nested-heading-fixture').appendChild(inner);
                    }""")
                return page.evaluate(script)
            finally:
                page.close()
        parser = FixtureParser()
        parser.feed(f"<main>{body}</main>")
        assert parser.root and not parser.stack
        process = subprocess.run(
            [self.node_executable, str(HARNESS)],
            input=json.dumps({"tree": parser.root, "probe": script}),
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            check=True, timeout=5)
        return json.loads(process.stdout)

    def assert_hold(self, body, reason):
        result = self.observe(body)
        self.assertEqual(result["role_match_reason"], reason)
        self.assertFalse(result["message_pair_verified"])
        self.assertFalse(result["prompt_role_proven"])
        self.assertFalse(result["ack_role_proven"])
        self.assertEqual(set(result), {
            "role_match_safely_evaluated", "prompt_role_proven",
            "ack_role_proven", "message_pair_verified", "role_match_reason"})

    def test_two_independent_turns_with_explicit_author_regions(self):
        document = turn(1, "user", PROMPT) + turn(2, "assistant", TOKEN)
        result = self.observe(document)
        self.assertEqual(result["role_match_reason"], "VERIFIED")
        self.assertTrue(result["role_match_safely_evaluated"])
        self.assertTrue(result["prompt_role_proven"])
        self.assertTrue(result["ack_role_proven"])
        self.assertTrue(result["message_pair_verified"])

    def test_style_only_with_user_and_markdown_prose_cannot_prove_role(self):
        document = (turn(1, "", PROMPT, classes="user") +
                    turn(2, "", TOKEN, classes="markdown prose assistant"))
        self.assert_hold(document, "NO_AUTHOR")

    def test_missing_turn_identity_holds_even_with_author_labels(self):
        document = (turn(1, "user", PROMPT, testid="message-1") +
                    turn(2, "assistant", TOKEN))
        self.assert_hold(document, "NO_TURN")

    def test_quoted_ack_is_not_an_assistant_reply(self):
        document = (turn(1, "user", PROMPT) +
                    turn(2, "assistant", TOKEN, tag="blockquote"))
        self.assert_hold(document, "QUOTED_ACK")

    def test_code_block_ack_is_not_an_assistant_reply(self):
        document = (turn(1, "user", PROMPT) +
                    turn(2, "assistant", TOKEN, tag="code"))
        self.assert_hold(document, "QUOTED_ACK")

    def test_duplicate_ack_even_if_one_is_real_holds(self):
        document = (turn(1, "user", PROMPT) +
                    turn(2, "assistant", TOKEN) +
                    turn(3, "user", TOKEN))
        self.assert_hold(document, "AMBIGUOUS_NODES")

    def test_user_only_ack_never_becomes_assistant(self):
        document = turn(1, "user", PROMPT) + turn(2, "user", TOKEN)
        self.assert_hold(document, "ROLE_MISMATCH")

    def test_swapped_roles_are_rejected(self):
        document = turn(1, "assistant", PROMPT) + turn(2, "user", TOKEN)
        self.assert_hold(document, "ROLE_MISMATCH")

    def test_wrong_order_rejected_even_with_explicit_roles(self):
        document = turn(2, "assistant", TOKEN) + turn(1, "user", PROMPT)
        self.assert_hold(document, "WRONG_ORDER")

    def test_unknown_author_value_rejected(self):
        document = turn(1, "user", PROMPT) + turn(2, "bot", TOKEN)
        self.assert_hold(document, "ROLE_MISMATCH")

    def test_ambiguous_author_regions_rejected(self):
        document = (turn(1, "user", PROMPT) +
                    '<section data-testid="conversation-turn-2">'
                    '<div data-message-author-role="assistant">'
                    f'<p>{TOKEN}</p></div>'
                    '<div data-message-author-role="user"></div></section>')
        self.assert_hold(document, "AMBIGUOUS_AUTHOR")

    def test_invisible_ack_cannot_pass(self):
        document = (turn(1, "user", PROMPT) +
                    turn(2, "assistant", TOKEN, extra='style="display:none"'))
        self.assert_hold(document, "HIDDEN_NODE")

    def test_ack_outside_main_is_not_seen(self):
        self.assert_hold(turn(1, "user", PROMPT), "AMBIGUOUS_NODES")

    def test_prompt_and_reply_in_same_turn_rejected(self):
        document = ('<section data-testid="conversation-turn-1">'
                    '<div data-message-author-role="user">'
                    f'<p>{PROMPT}</p><p>{TOKEN}</p></div></section>')
        self.assert_hold(document, "SAME_TURN")

    def test_unexpected_turn_id_drift_rejected(self):
        document = (turn(1, "user", PROMPT) +
                    turn(2, "assistant", TOKEN, testid="conversation-turn-2-untrusted.ext"))
        self.assert_hold(document, "NO_TURN")

    def test_semantic_inventory_identifies_only_whitelisted_nearby_actions(self):
        prompt = ('<section data-side="right"><div class="user">'
                  f'<p>{PROMPT}</p>'
                  '<button aria-label="Edit message">e</button></div></section>')
        reply = ('<section data-side="left"><div class="markdown prose">'
                 f'<p>{TOKEN}</p>'
                 '<button aria-label="Copy">c</button>'
                 '<button title="Good response">g</button>'
                 '<button aria-label="PRIVATE_OTHER_CHAT_MESSAGE">x</button>'
                 '</div></section>')
        other = '<section><button aria-label="Retry">r</button></section>'
        result = self.observe(prompt + reply + other, mod.SEMANTIC_PROBE_JS)
        self.assertTrue(result["semantic_safely_observed"])
        self.assertEqual(set(result), {"semantic_safely_observed",
                                       "prompt_semantic", "reply_semantic"})
        user_hints = {h for a in result["prompt_semantic"] for h in a["control_hints"]}
        assistant_hints = {h for a in result["reply_semantic"] for h in a["control_hints"]}
        self.assertEqual(user_hints, {"edit"})
        self.assertEqual(assistant_hints, {"copy", "good"})
        self.assertNotIn("PRIVATE_OTHER_CHAT_MESSAGE", str(result))
        self.assertTrue(all(not a["peer_within"] for a in result["prompt_semantic"] +
                            result["reply_semantic"]))

    def test_semantic_inventory_fails_closed_on_duplicate_ack(self):
        result = self.observe(turn(1, "user", PROMPT) +
                              turn(2, "assistant", TOKEN) +
                              turn(3, "user", TOKEN), mod.SEMANTIC_PROBE_JS)
        self.assertFalse(result["semantic_safely_observed"])
        self.assertEqual(result["prompt_semantic"], [])
        self.assertEqual(result["reply_semantic"], [])

    def test_semantic_inventory_capped_buttons_and_never_exports_labels(self):
        buttons = ''.join('<button aria-label="Read aloud">r</button>' for _ in range(52))
        document = ('<section><div>' + f'<p>{PROMPT}</p>' + buttons +
                    '</div></section>' + turn(2, "assistant", TOKEN))
        result = self.observe(document, mod.SEMANTIC_PROBE_JS)
        self.assertTrue(result["semantic_safely_observed"])
        self.assertTrue(any(a["buttons_truncated"] for a in result["prompt_semantic"]))
        self.assertTrue(any(a["button_count"] == 49 for a in result["prompt_semantic"]))
        self.assertTrue(all(a["button_count"] <= 49 for a in result["prompt_semantic"]))

    def test_boundary_topology_reports_disjoint_branches_not_authority(self):
        document = ('<section><div><p>' + PROMPT + '</p></div></section>'
                    '<section><div><p>' + TOKEN + '</p></div></section>')
        result = self.observe(document, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(result["boundary_reason"], "TOPOLOGY_ONLY")
        self.assertTrue(result["branches_separate"])
        self.assertTrue(result["boundary_safely_observed"])
        self.assertFalse(result["boundary_proven"])
        self.assertFalse(result["region_exclusive_candidate"])
        self.assertEqual(result["region_candidate_reason"], "UNSCOPED")
        self.assertEqual(result["common_tag"], "main")
        self.assertEqual(result["common_child_count"], 2)
        self.assertEqual(result["prompt_branch_tag"], "section")
        self.assertEqual(result["reply_branch_tag"], "section")
        self.assertEqual(result["prompt_branch_depth"], 2)
        self.assertEqual(result["reply_branch_depth"], 2)
        self.assertEqual(set(result), {
            "boundary_safely_observed", "boundary_proven", "branches_separate",
            "semantic_label_pair", "prompt_accessible_label", "reply_accessible_label",
            "region_exclusive_candidate", "region_candidate_reason",
            "prompt_extra_text_kind", "reply_extra_text_kind",
            "prompt_extra_text_nodes", "reply_extra_text_nodes",
            "prompt_heading_level", "reply_heading_level",
            "prompt_heading_presentation", "reply_heading_presentation",
            "prompt_heading_speaker", "reply_heading_speaker",
            "boundary_reason", "common_tag", "prompt_branch_tag",
            "reply_branch_tag", "common_child_count",
            "prompt_branch_depth", "reply_branch_depth"})

    def test_boundary_two_paragraphs_within_one_message_never_prove_role(self):
        body = '<section><p>' + PROMPT + '</p><p>' + TOKEN + '</p></section>'
        result = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(result["boundary_reason"], "TOPOLOGY_ONLY")
        self.assertTrue(result["branches_separate"])
        self.assertFalse(result["boundary_proven"])
        self.assertEqual(result["region_candidate_reason"], "SAME_MESSAGE_SHAPE")

    def test_disjoint_container_text_is_only_a_candidate_never_role_proof(self):
        body = ('<div><section><div><p>' + PROMPT + '</p></div></section>'
                '<section><div><p>' + TOKEN + '</p></div></section></div>')
        result = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertTrue(result["region_exclusive_candidate"])
        self.assertEqual(result["region_candidate_reason"], "EXCLUSIVE_TEXT_ONLY")
        self.assertFalse(result["boundary_proven"])
        self.assertFalse(result["semantic_label_pair"])

    def test_two_divs_inside_one_message_may_be_candidates_but_never_proof(self):
        # This is a counterexample to treating region exclusivity as a full
        # message boundary: the same message can render two separate divs.
        body = ('<section><div><p>' + PROMPT + '</p></div>'
                '<div><p>' + TOKEN + '</p></div></section>')
        result = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertTrue(result["region_exclusive_candidate"])
        self.assertFalse(result["boundary_proven"])
        self.assertFalse(result["semantic_label_pair"])

    def test_container_candidate_rejects_nested_quote_extra_text_and_toolbar(self):
        cases = (
            ('<section><p>' + TOKEN + '</p>'
             '<blockquote><p>other quoted message</p></blockquote></section>',
             'NESTED_QUOTE'),
            ('<section><p>' + TOKEN + '</p><p>second reply</p></section>',
             'EXTRA_VISIBLE_TEXT'),
            ('<section><p>' + TOKEN + '</p><button>Edit</button></section>',
             'EXTRA_VISIBLE_TEXT'),
            ('<section><p>' + TOKEN + '</p>'
             '<div data-message-author-role="assistant"></div>'
             '<div data-message-author-role="user"></div></section>',
             'NESTED_TURN'),
        )
        for reply, reason in cases:
            with self.subTest(reason=reason):
                body = '<div><section><p>' + PROMPT + '</p></section>' + reply + '</div>'
                result = self.observe(body, mod.BOUNDARY_PROBE_JS)
                self.assertEqual(result["region_candidate_reason"], reason)
                self.assertFalse(result["region_exclusive_candidate"])
                self.assertTrue(result["branches_separate"])
                self.assertFalse(result["boundary_proven"])

    def test_candidate_rejects_unexpected_sibling_and_bounded_text_scan(self):
        start = '<section><p>' + PROMPT + '</p></section>'
        end = '<section><p>' + TOKEN + '</p></section>'
        sibling = self.observe('<div>' + start + end + '<aside>extra</aside></div>',
                               mod.BOUNDARY_PROBE_JS)
        self.assertEqual(sibling["region_candidate_reason"], "UNEXPECTED_PEERS")
        spans = ''.join('<span> </span>' for _ in range(257))
        limited = self.observe('<div>' + start + '<section>' + spans +
                               '<p>' + TOKEN + '</p></section></div>',
                               mod.BOUNDARY_PROBE_JS)
        self.assertEqual(limited["region_candidate_reason"], "SCAN_LIMIT")
        self.assertFalse(limited["region_exclusive_candidate"])

    def test_toolbar_icon_is_not_independent_authority(self):
        body = ('<div><section><p>' + PROMPT +
                '</p><button aria-label="Edit"></button></section>'
                '<section><p>' + TOKEN + '</p></section></div>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertTrue(record["region_exclusive_candidate"])
        self.assertFalse(record["boundary_proven"])

    def test_extra_visible_text_categories_are_bounded_and_never_raw(self):
        categories = (
            ('<button>PRIVATE_BUTTON_31</button>', 'button'),
            ('<div role="button">PRIVATE_ROLE_BUTTON_31</div>', 'button'),
            ('<a>PRIVATE_LINK_31</a>', 'link'),
            ('<h4>PRIVATE_HEADING_31</h4>', 'heading'),
            ('<div role="tooltip">PRIVATE_TOOLTIP_31</div>', 'tooltip'),
            ('<div role="status">PRIVATE_STATUS_31</div>', 'status'),
            ('<p>PRIVATE_PARAGRAPH_31</p>', 'paragraph'),
            ('<div>PRIVATE_OTHER_31</div>', 'other'),
        )
        for extra, kind in categories:
            with self.subTest(kind=kind):
                body = ('<div><section><p>' + PROMPT + '</p>' + extra +
                        '</section><section><p>' + TOKEN + '</p></section></div>')
                record = self.observe(body, mod.BOUNDARY_PROBE_JS)
                self.assertEqual(record["region_candidate_reason"], "EXTRA_VISIBLE_TEXT")
                self.assertEqual(record["prompt_extra_text_kind"], kind)
                self.assertEqual(record["prompt_extra_text_nodes"], 1)
                self.assertEqual(record["reply_extra_text_kind"], "none")
                self.assertEqual(record["reply_extra_text_nodes"], 0)
                self.assertFalse(record["boundary_proven"])
                self.assertNotIn("PRIVATE_", str(record))

    def test_heading_levels_and_exact_speaker_hints_are_diagnostic_only(self):
        body = ('<div><section><h3>You said:</h3><p>' + PROMPT + '</p></section>'
                '<section><h2>ChatGPT said:</h2><p>' + TOKEN + '</p></section></div>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["region_candidate_reason"], "EXTRA_VISIBLE_TEXT")
        self.assertEqual(record["prompt_heading_level"], "h3")
        self.assertEqual(record["reply_heading_level"], "h2")
        self.assertEqual(record["prompt_heading_presentation"], "visible")
        self.assertEqual(record["reply_heading_presentation"], "visible")
        self.assertEqual(record["prompt_heading_speaker"], "user")
        self.assertEqual(record["reply_heading_speaker"], "assistant")
        self.assertFalse(record["semantic_label_pair"])
        self.assertFalse(record["boundary_proven"])

    def test_sronly_heading_hints_still_cannot_prove_turn_or_role(self):
        body = ('<div><section><h5 class="sr-only">You said:</h5><p>' + PROMPT +
                '</p></section><section><h5 class="sr-only">ChatGPT said:</h5>'
                '<p>' + TOKEN + '</p></section></div>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["prompt_heading_presentation"], "sr_only")
        self.assertEqual(record["reply_heading_presentation"], "sr_only")
        self.assertTrue(record["semantic_label_pair"])
        self.assertFalse(record["boundary_proven"])

    def test_heading_drift_spoof_swaps_and_unknown_private_are_not_authority(self):
        cases = (
            ('<h3>ChatGPT said:</h3>', '<h3>You said:</h3>', 'assistant', 'user'),
            ('<h3>PRIVATE_SPEAKER_53</h3>', '<h2>CHATGPT said!</h2>',
             'unrecognized', 'unrecognized'),
            ('<h6>Вы сказали:</h6>', '<h4>ChatGPT відповів:</h4>',
             'user', 'assistant'),
            ('<h3>' + ('PRIVATE_53' * 25) + '</h3>',
             '<h4>ChatGPT said:</h4>', 'unrecognized', 'assistant'),
        )
        for prompt_h, reply_h, prompt_speaker, reply_speaker in cases:
            with self.subTest(prompt=prompt_speaker, reply=reply_speaker):
                body = ('<div><section>' + prompt_h + '<p>' + PROMPT +
                        '</p></section><section>' + reply_h + '<p>' + TOKEN +
                        '</p></section></div>')
                record = self.observe(body, mod.BOUNDARY_PROBE_JS)
                self.assertEqual(record["prompt_heading_speaker"], prompt_speaker)
                self.assertEqual(record["reply_heading_speaker"], reply_speaker)
                self.assertFalse(record["boundary_proven"])
                self.assertNotIn("PRIVATE_SPEAKER_53", str(record))

    def test_heading_hidden_duplicate_quote_and_nested_fail_closed(self):
        quote = ('<div><section><p>' + PROMPT + '</p></section>'
                 '<section><h3>ChatGPT said:</h3><p>' + TOKEN +
                 '</p><blockquote>PRIVATE_QUOTE_53</blockquote></section></div>')
        quoted = self.observe(quote, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(quoted["region_candidate_reason"], "NESTED_QUOTE")
        self.assertEqual(quoted["reply_heading_level"], "none")
        duplicate = ('<div><section><p>' + PROMPT + '</p></section>'
                     '<section><h3>ChatGPT said:</h3><h3>ChatGPT said:</h3>'
                     '<p>' + TOKEN + '</p></section></div>')
        duplicated = self.observe(duplicate, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(duplicated["reply_extra_text_nodes"], 2)
        self.assertEqual(duplicated["reply_heading_level"], "none")
        hidden = ('<div><section><p>' + PROMPT + '</p></section>'
                  '<section><h3 style="display:none">ChatGPT said:</h3>'
                  '<p>' + TOKEN + '</p></section></div>')
        hidden_record = self.observe(hidden, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(hidden_record["reply_extra_text_nodes"], 0)
        self.assertEqual(hidden_record["reply_heading_speaker"], "none")
        aria = ('<div><section><p>' + PROMPT + '</p></section>'
                '<section><h3 aria-hidden="true">ChatGPT said:</h3>'
                '<p>' + TOKEN + '</p></section></div>')
        aria_record = self.observe(aria, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(aria_record["reply_heading_presentation"], "aria_hidden")
        self.assertEqual(aria_record["reply_heading_speaker"], "suppressed")
        nested = ('<div><section><p>' + PROMPT + '</p></section>'
                  '<section><h3><h4>ChatGPT said:</h4></h3>'
                  '<p>' + TOKEN + '</p></section></div>')
        nested_record = self.observe(nested, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(nested_record["reply_heading_level"], "ambiguous")
        self.assertEqual(nested_record["reply_heading_speaker"], "ambiguous")
        self.assertFalse(nested_record["boundary_proven"])

    def test_extra_text_multiple_kinds_and_per_branch_counts(self):
        body = ('<div><section><p>' + PROMPT + '</p>'
                '<button>first</button><button>second</button><p>third</p>'
                '</section><section><p>' + TOKEN + '</p><a>fourth</a></section></div>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["region_candidate_reason"], "EXTRA_VISIBLE_TEXT")
        self.assertEqual(record["prompt_extra_text_kind"], "mixed")
        self.assertEqual(record["prompt_extra_text_nodes"], 3)
        self.assertEqual(record["reply_extra_text_kind"], "link")
        self.assertEqual(record["reply_extra_text_nodes"], 1)
        self.assertFalse(record["boundary_proven"])

    def test_hidden_extra_text_cannot_promote_identity_or_leak(self):
        body = ('<div><section><p>' + PROMPT +
                '</p><p style="display:none">PRIVATE_HIDDEN_31</p>'
                '</section><section><p>' + TOKEN + '</p></section></div>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["prompt_extra_text_nodes"], 0)
        self.assertTrue(record["region_exclusive_candidate"])
        self.assertFalse(record["boundary_proven"])
        self.assertNotIn("PRIVATE_HIDDEN_31", str(record))

    def test_boundary_duplicate_reply_or_quote_never_succeeds(self):
        for body, reason in (
            (turn(1, "", PROMPT) + turn(2, "", TOKEN) + turn(3, "", TOKEN),
             "AMBIGUOUS_NODES"),
            (turn(1, "", PROMPT) + '<blockquote><p>' + TOKEN + '</p></blockquote>',
             "QUOTED"),
            (turn(1, "", PROMPT) + turn(2, "", TOKEN, extra='style="display:none"'),
             "HIDDEN_NODE"),
        ):
            with self.subTest(reason=reason):
                result = self.observe(body, mod.BOUNDARY_PROBE_JS)
                self.assertEqual(result["boundary_reason"], reason)
                self.assertFalse(result["boundary_safely_observed"])
                self.assertFalse(result["boundary_proven"])
                self.assertFalse(result["branches_separate"])
                self.assertEqual(result["common_tag"], "none")

    def test_boundary_raw_private_labels_cannot_leave_browser(self):
        body = ('<section title="PRIVATE_SECRET_42"><p>' + PROMPT + '</p></section>'
                '<section class="PRIVATE_SECRET_42"><p>' + TOKEN + '</p></section>')
        result = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertNotIn("PRIVATE_SECRET_42", str(result))
        self.assertFalse(result["boundary_proven"])

    def test_accessibility_headings_supply_semantic_pair_but_not_role_proof(self):
        body = ('<section><h5 class="sr-only">You said:</h5><p>' + PROMPT + '</p></section>'
                '<section><h5 class="sr-only">ChatGPT said:</h5><p>' + TOKEN + '</p></section>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["boundary_reason"], "TOPOLOGY_ONLY")
        self.assertTrue(record["semantic_label_pair"])
        self.assertEqual(record["prompt_accessible_label"], "user")
        self.assertEqual(record["reply_accessible_label"], "assistant")
        self.assertFalse(record["boundary_proven"])

    def test_visible_or_quoted_headings_do_not_supply_author_hint(self):
        for extra in (
            '<h5>ChatGPT said:</h5>',
            '<blockquote><h5 class="sr-only">ChatGPT said:</h5></blockquote>',
        ):
            with self.subTest(extra=extra):
                body = ('<section><h5 class="sr-only">You said:</h5><p>' + PROMPT + '</p></section>'
                        '<section>' + extra + '<p>' + TOKEN + '</p></section>')
                record = self.observe(body, mod.BOUNDARY_PROBE_JS)
                self.assertEqual(record["reply_accessible_label"], "none")
                self.assertFalse(record["semantic_label_pair"])
                self.assertFalse(record["boundary_proven"])

    def test_duplicate_accessible_headings_are_ambiguous(self):
        body = ('<section><h5 class="sr-only">You said:</h5><p>' + PROMPT + '</p></section>'
                '<section><h5 class="sr-only">ChatGPT said:</h5>'
                '<h5 class="sr-only">ChatGPT said:</h5><p>' + TOKEN + '</p></section>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["reply_accessible_label"], "ambiguous")
        self.assertFalse(record["semantic_label_pair"])
        self.assertFalse(record["boundary_proven"])

    def test_swapped_accessible_roles_do_not_make_pair(self):
        body = ('<section><h5 class="sr-only">ChatGPT said:</h5><p>' + PROMPT + '</p></section>'
                '<section><h5 class="sr-only">You said:</h5><p>' + TOKEN + '</p></section>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertEqual(record["prompt_accessible_label"], "assistant")
        self.assertEqual(record["reply_accessible_label"], "user")
        self.assertFalse(record["semantic_label_pair"])
        self.assertFalse(record["boundary_proven"])

    def test_localized_accessible_headings_are_still_hints_only(self):
        body = ('<section><h5 class="sr-only">Вы сказали:</h5><p>' + PROMPT + '</p></section>'
                '<section><h5 class="sr-only">ChatGPT ответил:</h5><p>' + TOKEN + '</p></section>')
        record = self.observe(body, mod.BOUNDARY_PROBE_JS)
        self.assertTrue(record["semantic_label_pair"])
        self.assertFalse(record["boundary_proven"])


if __name__ == "__main__":
    unittest.main()
