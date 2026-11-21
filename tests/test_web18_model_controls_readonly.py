"""Model/effort evidence stays bounded and cannot mutate ChatGPT."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_model_controls_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_model_controls_readonly", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def valid_result():
    result = {name: False for name in mod.FIELDS_BOOL}
    result.update({name: 0 for name in mod.FIELDS_COUNT})
    result.update({name: None for name in mod.FIELDS_TEXT})
    result["valid_origin"] = True
    result["owner_project_route"] = True
    result["model_count"] = 1
    result["model_label"] = "GPT 6.2"
    result["editor_count"] = 1
    return result


class ModelControlsReadOnlyTests(unittest.TestCase):
    def test_sanitized_fixed_ui_counts_and_labels(self):
        self.assertEqual(mod.validate(valid_result()), valid_result())
        samples = (
            {**valid_result(), "model_label": "secrets\nnew line"},
            {**valid_result(), "model_label": "другой"},
            {**valid_result(), "model_label": "x" * 100},
            {**valid_result(), "model_count": 100},
            {**valid_result(), "new_private_text": "secret"},
            {**valid_result(), "challenge_visible": 1},
        )
        for sample in samples:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.validate(sample)

    def test_expression_only_reads_button_metadata_and_counts(self):
        expression = mod.expression()
        self.assertIn("button[data-testid", expression)
        self.assertIn("model_label", expression)
        self.assertIn("effort_label", expression)
        self.assertIn("project_label", expression)
        # Identity, not equality of labels, proves whether a model button is
        # being misidentified as an independent reasoning-effort control.
        self.assertIn("efforts.includes(model)", expression)
        self.assertIn("efforts.filter(e=>e!==model)", expression)
        self.assertIn("distinct_effort_count", expression)
        for forbidden in (".click(", ".focus(", ".submit(", ".fill(",
                          "document.cookie", "localStorage", "sessionStorage",
                          "innerHTML", "fetch(", "XMLHttpRequest", "window.open",
                          "location.assign", "history.pushState", "document.body.innerText"):
            self.assertNotIn(forbidden, expression)

    def test_active_release_and_browser_are_rechecked(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn("helper.cdp_read_only_evaluate", source)
        self.assertIn('"effort_selected_verified": False', source)
        self.assertIn('"independent_effort_control_present":', source)
        self.assertIn('"browser_send": False', source)
        for forbidden in ('"PUT", "/json/new"', "new_page", "page.goto",
                          "os.replace(", "promote_release(", "cookies("):
            self.assertNotIn(forbidden, source)

    def test_bad_release_holds_before_any_live_cdp_read(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("wrong baseline; HOLD")
        with patch.object(mod, "module", return_value=browser):
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
