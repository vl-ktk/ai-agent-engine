"""Owner-admin WEB-18 AX gate contracts; entirely offline, no browser Send."""

import ast
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from urllib.parse import urlsplit


SCRIPT = (Path(__file__).resolve().parents[1] / "ops/admin-scripts"
          / "web18_temporal_ax_readonly.py")
spec = importlib.util.spec_from_file_location("web18_temporal_ax_readonly", SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError("missing reviewed AX source")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def result(**changes):
    data = dict(
        one_context=True, originals_exact=True, drafts_before=True,
        unique_pin=True, temporary_created=True, temporary_closed=True,
        originals_preserved=True, drafts_after=True, shapes_preserved=True,
        urls_preserved=True, same_chat=True, known_content=True,
        weak_ax_observed=True, weak_ax_stable=True, reason="NONE",
        before_pages=2, after_pages=2, weak_leaf_count=2,
        ax_role_counts=[1, 2, 0, 3, 0, 4, 0, 0],
        ax_hold_code="NONE", weak_cdp_observed=True,
        cdp_hold_code="NONE", cdp_linked_leaf_count=2,
        cdp_linked_ax_nodes=4, dom_hold_code="NONE", dom_leaf_count=2,
    )
    data.update(changes)
    return gate.CHILD_PREFIX + json.dumps(data, sort_keys=True, separators=(",", ":"))


class ReadOnlyAXAdminTests(unittest.TestCase):
    def test_real_child_output_schema_matches_parent_parser(self):
        """Catch schema drift inside the embedded child, not just fake JSON."""
        tree = ast.parse(gate.CHILD)
        assignments = [node for node in tree.body
                       if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name)
                               and target.id == "out" for target in node.targets)]
        self.assertEqual(len(assignments), 1)
        initial = assignments[0].value
        self.assertIsInstance(initial, ast.Call)
        self.assertIsInstance(initial.func, ast.Name)
        self.assertEqual(initial.func.id, "dict")
        initial_keys = [keyword.arg for keyword in initial.keywords]
        self.assertEqual(len(initial_keys), len(set(initial_keys)))
        self.assertEqual(set(initial_keys), set(gate.parse_child(result())))
        self.assertIn("same_chat", initial_keys)
        self.assertNotIn("pinned_url", initial_keys)
        # Every assigned out[...] field also has to exist in initial output.
        written_keys = {node.slice.value for node in ast.walk(tree)
                        if isinstance(node, ast.Subscript)
                        and isinstance(node.ctx, ast.Store)
                        and isinstance(node.value, ast.Name)
                        and node.value.id == "out"
                        and isinstance(node.slice, ast.Constant)
                        and type(node.slice.value) is str}
        self.assertLessEqual(written_keys, set(initial_keys))

    def test_installed_venv_python_symlink_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            target = runtime / "venv/bin/python"
            target.parent.mkdir(parents=True)
            with self.assertRaisesRegex(RuntimeError, "isolated Python missing"):
                gate.isolated_python(runtime)
            target.symlink_to(sys.executable)
            self.assertTrue(target.is_symlink())
            self.assertEqual(gate.isolated_python(runtime), target)

    def test_script_and_child_parse_without_importing_playwright(self):
        self.assertGreater(len(gate.CHILD), 1000)
        ast.parse(gate.CHILD)
        self.assertEqual(gate.parse_child(result())["weak_leaf_count"], 2)
        self.assertEqual(gate.parse_child(result(
            reason="AX_HOLD", weak_ax_observed=False, weak_ax_stable=False,
            weak_leaf_count=0, ax_role_counts=[0] * 8,
            ax_hold_code="AX_DOM_DRIFT"))["reason"], "AX_HOLD")

    def test_separate_weak_ax_and_cdp_holds_are_bounded(self):
        captured = gate.parse_child(result(
            reason="AX_HOLD", weak_ax_observed=False, weak_ax_stable=False,
            weak_leaf_count=0, ax_role_counts=[0] * 8,
            ax_hold_code="NO_UNATTRIBUTED_LEAVES"))
        self.assertTrue(captured["weak_cdp_observed"])
        self.assertEqual(captured["ax_hold_code"], "NO_UNATTRIBUTED_LEAVES")
        separate = gate.parse_child(result(
            weak_cdp_observed=False, cdp_hold_code="CDP_NO_MAIN",
            cdp_linked_leaf_count=0, cdp_linked_ax_nodes=0))
        self.assertTrue(separate["weak_ax_stable"])
        self.assertFalse(separate["weak_cdp_observed"])
        self.assertEqual(separate["cdp_hold_code"], "CDP_NO_MAIN")

    def test_strict_dom_collector_reason_independently_reported(self):
        record = gate.parse_child(result(
            dom_hold_code="NESTED_OR_QUOTED_LEAF", dom_leaf_count=0,
            reason="AX_HOLD", weak_ax_observed=False, weak_ax_stable=False,
            weak_leaf_count=0, ax_role_counts=[0] * 8,
            ax_hold_code="AX_DOM_DRIFT", weak_cdp_observed=False,
            cdp_hold_code="CDP_DOM_DRIFT", cdp_linked_leaf_count=0,
            cdp_linked_ax_nodes=0))
        self.assertEqual(record["dom_hold_code"], "NESTED_OR_QUOTED_LEAF")
        self.assertFalse(record["weak_cdp_observed"])

    def test_rejects_forged_or_inconsistent_ax_cdp_status(self):
        cases = (
            dict(ax_hold_code="SECRET PRIVATE RESPONSE"),
            dict(ax_hold_code="AX_DOM_DRIFT"),
            dict(cdp_hold_code="GPT_ACK"),
            dict(cdp_hold_code="CDP_BAD_AX"),
            dict(weak_cdp_observed=False),
            dict(cdp_linked_leaf_count=0),
            dict(cdp_linked_ax_nodes=1),
            dict(cdp_linked_leaf_count=True),
            dict(weak_cdp_observed=True, cdp_hold_code="NOT_RUN"),
            dict(reason="AX_HOLD", ax_hold_code="NOT_RUN",
                 weak_ax_observed=False, weak_ax_stable=False,
                 weak_leaf_count=0),
            dict(reason="AX_HOLD", ax_hold_code="NONE",
                 weak_ax_observed=False, weak_ax_stable=False,
                 weak_leaf_count=0),
            dict(reason="AX_NOT_STABLE", ax_hold_code="NONE",
                 weak_ax_stable=False),
            dict(known_content=False),
            dict(dom_hold_code="USER_PRIVATE_TEXT"),
            dict(dom_hold_code="NO_LEAF"),
            dict(dom_leaf_count=0),
            dict(dom_leaf_count=True),
            dict(dom_leaf_count=255),
        )
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(result(**changes))

    def test_skipped_read_only_snapshots_have_no_fake_observation(self):
        record = gate.parse_child(result(
            reason="NO_PIN", unique_pin=False, same_chat=False,
            known_content=False, weak_ax_observed=False, weak_ax_stable=False,
            weak_leaf_count=0, ax_role_counts=[0] * 8,
            ax_hold_code="NOT_RUN", weak_cdp_observed=False,
            cdp_hold_code="NOT_RUN", cdp_linked_leaf_count=0,
            cdp_linked_ax_nodes=0, dom_hold_code="NOT_RUN",
            dom_leaf_count=0))
        self.assertEqual(record["ax_hold_code"], "NOT_RUN")
        self.assertFalse(record["weak_cdp_observed"])

    def test_no_user_content_or_raw_url_in_metadata_contract(self):
        parsed = gate.parse_child(result())
        self.assertNotIn("WEB18_OK_", repr(parsed))
        self.assertNotIn("chatgpt.com", repr(parsed))
        self.assertNotIn("content", parsed)
        self.assertEqual(len(parsed["ax_role_counts"]), 8)
        self.assertNotIn("WEB18_OK_", repr(parsed))
        self.assertNotIn("chatgpt.com", repr(parsed))

    def test_rejects_nonstring_long_multiline_and_malformed(self):
        for payload in (None, "", "{}", result() * 2, "bad\n" + result(),
                        result() + "\n" + result(), "x" * 2500,
                        gate.CHILD_PREFIX + "not-json"):
            with self.subTest(type=type(payload).__name__):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(payload)

    def test_rejects_extra_raw_urls_and_content(self):
        for key, value in (("url", "https://chatgpt.com/g/secret"),
                           ("response", "private text"),
                           ("role", "assistant"), ("is_ack", True)):
            with self.subTest(field=key):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(result(**{key: value}))

    def test_rejects_spoofed_role_counts_or_leaf_count(self):
        for changes in (dict(ax_role_counts=[]),
                        dict(ax_role_counts=[0] * 7),
                        dict(ax_role_counts=[0] * 7 + [True]),
                        dict(ax_role_counts=[0] * 7 + [2001]),
                        dict(weak_leaf_count=True),
                        dict(weak_leaf_count=255),
                        dict(before_pages=-1),
                        dict(after_pages="2")):
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(result(**changes))

    def test_rejects_inconsistent_observation_and_forged_success(self):
        for changes in (dict(weak_ax_stable=True, weak_ax_observed=False),
                        dict(weak_ax_observed=False, weak_leaf_count=2),
                        dict(weak_ax_observed=True, weak_leaf_count=0),
                        dict(weak_ax_observed=True, same_chat=False),
                        dict(weak_ax_observed=True, known_content=False),
                        dict(weak_ax_observed=True, unique_pin=False),
                        dict(weak_ax_stable=True, reason="AX_HOLD"),
                        dict(weak_ax_stable=False, reason="NONE"),
                        dict(reason="VERIFIED_ASSISTANT")):
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(result(**changes))

    def test_boolean_types_and_raw_control_chars_rejected(self):
        for changes in (dict(temporary_closed=1), dict(known_content=0),
                        dict(originals_preserved="yes"), dict(unique_pin=None)):
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    gate.parse_child(result(**changes))
        with self.assertRaises(RuntimeError):
            gate.parse_child(result() + "\nPRIVATE SECOND LINE")

    def test_child_never_clicks_or_types_in_owner_browser(self):
        self.assertNotIn(".click(", gate.CHILD)
        self.assertNotIn(".fill(", gate.CHILD)
        self.assertNotIn(".press(", gate.CHILD)
        self.assertNotIn(".keyboard", gate.CHILD)
        self.assertNotIn(".screenshot", gate.CHILD)
        self.assertNotIn("send_control", gate.CHILD)
        self.assertIn("temp.close(run_before_unload=False)", gate.CHILD)
        self.assertIn("crypto.subtle.digest('SHA-256'", gate.CHILD)
        self.assertIn('capture_temporal_cdp_linkage(temp,scope=scope,revision=4,',
                      gate.CHILD)
        self.assertIn('out["cdp_hold_code"]=error.reason', gate.CHILD)
        self.assertIn('out["dom_hold_code"]=error.reason', gate.CHILD)

    def test_same_chat_redirect_is_pinned_to_uuid_and_project(self):
        tree = ast.parse(gate.CHILD)
        route = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "same_chat")
        uuid_re = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z")
        namespace = {"urlsplit": urlsplit, "UUID": uuid_re,
                     "PROJECT": "g-p-6afb16c6a7e4819188b93bda33bccf59"}
        exec(compile(ast.Module(body=[route], type_ignores=[]), "<read-only-route>",
                     "exec"), namespace)
        check = namespace["same_chat"]
        chat = "345a2333-4444-4444-4444-454545454545"
        base = f"https://chatgpt.com/g/{namespace['PROJECT']}/c/{chat}"
        self.assertTrue(check(base, base))
        self.assertTrue(check(base.replace("/c/", "-project-name/c/"), base))
        self.assertFalse(check(f"https://chatgpt.com/c/{chat}", base))
        for bad in (base + "?p=1", base + "#section", base.replace(
                    "chatgpt.com", "evil.example"), base.replace(
                    chat, "aaaaaaaa-4444-4444-4444-454545454545"),
                    base.replace(namespace["PROJECT"], "g-p-other"),
                    f"https://chatgpt.com/g/{namespace['PROJECT']}"):
            with self.subTest(bad=bad):
                self.assertFalse(check(bad, base))


if __name__ == "__main__":
    unittest.main()
