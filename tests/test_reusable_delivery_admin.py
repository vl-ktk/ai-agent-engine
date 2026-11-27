"""Offline checks of the reusable delivery owner-admin scripts.

No VPS, no service, no browser, no chat and no request is touched here.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "ops" / "admin-scripts"


def load(name):
    path = SCRIPTS / (name + ".py")
    spec = importlib.util.spec_from_file_location("ae_" + name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReusableDeliveryAdminTests(unittest.TestCase):
    def test_version_matches_the_package_version(self):
        stage = load("stage2_12_reusable_delivery_stage")
        activate = load("stage2_12_reusable_delivery_activate")
        acceptance = load("stage2_12_reusable_delivery_acceptance")
        declared = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = "%s"' % stage.VERSION, declared)
        self.assertEqual(stage.VERSION, activate.VERSION)
        self.assertEqual(stage.VERSION, acceptance.VERSION)

    def test_stage_pins_the_same_core_and_live_rollback(self):
        stage = load("stage2_12_reusable_delivery_stage")
        activate = load("stage2_12_autonomous_delivery_activate")
        self.assertEqual(stage.CORE, activate.CORE)
        self.assertRegex(stage.OLD, r"^[0-9a-f]{40}$")
        self.assertNotEqual(stage.OLD, stage.CORE)

    def test_activation_replaces_the_approval_path_with_the_reusable_opt_in(self):
        activate = load("stage2_12_reusable_delivery_activate")
        delivery = load("stage2_12_autonomous_delivery_activate")
        base = ("ExecStart=/opt/ai-agent-engine/web18-mcp/current/venv/bin/python -I -m "
                "ai_agent_engine.browser_runtime --config "
                "/var/lib/ai-agent-engine/web18-mcp/config.json --token-file "
                "/var/lib/ai-agent-engine/web18-mcp/owner-token "
                "--mailbox-credentials-file "
                "/var/lib/ai-agent-engine/web18-mcp/mailbox-credentials.json "
                "--preserve-owner-connector --task-connector-token-file "
                "/var/lib/ai-agent-engine/web18-mcp/task-connector-token")
        raw = ("[Unit]\nDescription=test\n\n[Service]\n" + base
               + delivery.APPROVAL_FLAG + "\nRestart=on-failure\n").encode("utf-8")
        desired = activate.desired_unit(raw, base, delivery.APPROVAL_FLAG)
        self.assertIn(activate.REUSABLE_FLAG, desired.decode("utf-8"))
        self.assertNotIn(delivery.APPROVAL_FLAG, desired.decode("utf-8"))
        self.assertEqual(desired.decode("utf-8").count("ExecStart="), 1)
        restored = activate.restored_unit(desired, base, delivery.APPROVAL_FLAG)
        self.assertEqual(restored, raw)

    def test_unit_drift_is_refused(self):
        activate = load("stage2_12_reusable_delivery_activate")
        delivery = load("stage2_12_autonomous_delivery_activate")
        base = ("ExecStart=/opt/ai-agent-engine/web18-mcp/current/venv/bin/python -I -m "
                "ai_agent_engine.browser_runtime --config /tmp/config.json")
        without = ("[Service]\n" + base + "\n").encode("utf-8")
        with self.assertRaisesRegex(RuntimeError, "UNIT_DRIFT"):
            activate.desired_unit(without, base, delivery.APPROVAL_FLAG)
        with self.assertRaisesRegex(RuntimeError, "UNIT_DRIFT"):
            activate.restored_unit(without, base, delivery.APPROVAL_FLAG)

    def test_acceptance_uses_the_stock_owner_mcp_and_never_writes_an_approval(self):
        acceptance = load("stage2_12_reusable_delivery_acceptance")
        source = (SCRIPTS / "stage2_12_reusable_delivery_acceptance.py").read_text(
            encoding="utf-8")
        self.assertIn("task_chain_admit", acceptance.CHILD)
        self.assertIn("task_chain_status", acceptance.CHILD)
        self.assertIn("browser_task_start", acceptance.CHILD)
        self.assertNotIn("build_mandate", acceptance.CHILD)
        self.assertNotIn("chain-delivery-approval.json\", \"w", acceptance.CHILD)
        self.assertNotIn("os.unlink", acceptance.CHILD)
        # Four ordinary orders with four different expected results.
        self.assertEqual(len(acceptance.ORDERS), 4)
        self.assertEqual(len({value for _, value in acceptance.ORDERS}), 4)
        self.assertEqual(len({text for text, _ in acceptance.ORDERS}), 4)

    def test_acceptance_refuses_a_live_approval_file(self):
        acceptance = load("stage2_12_reusable_delivery_acceptance")
        source = (SCRIPTS / "stage2_12_reusable_delivery_acceptance.py").read_text(
            encoding="utf-8")
        self.assertIn("APPROVAL_FILE_PRESENT", source)
        self.assertIn("--reusable-chain-delivery", source)
        self.assertIn("--chain-delivery-approval-file", source)

    def test_composer_probe_child_never_depends_on_a_script_path(self):
        probe = load("stage2_12_reusable_delivery_composer_probe")
        source = probe.CHILD
        compile(source, "composer-probe-child", "exec")
        # The child runs as `python -c`, where __file__ does not exist.
        self.assertNotIn("__file__", source)
        self.assertIn("AE_ADMIN_SCRIPT_DIR", source)
        self.assertIn("AE_ADMIN_SCRIPT_DIR",
                      (SCRIPTS / "stage2_12_reusable_delivery_composer_probe.py")
                      .read_text(encoding="utf-8"))

    def test_composer_probe_child_fails_with_a_domain_error_not_a_name_error(self):
        probe = load("stage2_12_reusable_delivery_composer_probe")
        import sys
        import types
        stub = types.ModuleType("runpy")

        def boom(*_args, **_kwargs):
            raise RuntimeError("PROBE_STUB")

        stub.run_path = boom
        original = sys.modules.get("runpy")
        sys.modules["runpy"] = stub
        import os
        previous = os.environ.get("AE_ADMIN_SCRIPT_DIR")
        os.environ["AE_ADMIN_SCRIPT_DIR"] = str(SCRIPTS)
        previous_source = os.environ.get("AE_ADMIN_SOURCE_DIR")
        os.environ["AE_ADMIN_SOURCE_DIR"] = str(ROOT)
        try:
            with self.assertRaises(RuntimeError) as caught:
                exec(compile(probe.CHILD, "composer-probe-child", "exec"),
                     {"__name__": "__main__"})
            self.assertEqual(str(caught.exception), "PROBE_STUB")
        finally:
            if previous is None:
                os.environ.pop("AE_ADMIN_SCRIPT_DIR", None)
            else:
                os.environ["AE_ADMIN_SCRIPT_DIR"] = previous
            if previous_source is None:
                os.environ.pop("AE_ADMIN_SOURCE_DIR", None)
            else:
                os.environ["AE_ADMIN_SOURCE_DIR"] = previous_source
            if original is None:
                sys.modules.pop("runpy", None)
            else:
                sys.modules["runpy"] = original

    def test_composer_probe_publishes_counts_only_and_never_a_url(self):
        probe = load("stage2_12_reusable_delivery_composer_probe")
        source = (SCRIPTS / "stage2_12_reusable_delivery_composer_probe.py") \
            .read_text(encoding="utf-8")
        self.assertIn("COMPOSER_PROBE", source)
        self.assertIn("probe_only", probe.CHILD)
        # No raw page text or conversation body may be published.
        self.assertNotIn("innerText", source.split("return {")[0].split(
            "const editorText")[0])
        self.assertNotIn("location.href", source)
        self.assertNotIn("webSocketDebuggerUrl", source)


    def test_admin_children_have_no_undefined_names(self):
        """A child runs as `python -c`: a missing import only fails live."""
        import ast
        import builtins
        for name in ("stage2_12_reusable_delivery_acceptance",
                     "stage2_12_reusable_delivery_diagnose",
                     "stage2_12_reusable_delivery_composer_probe"):
            source = load(name).CHILD
            tree = ast.parse(source)
            defined = set(dir(builtins))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    for alias in node.names:
                        defined.add((alias.asname or alias.name).split(".")[0])
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                      ast.ClassDef)):
                    defined.add(node.name)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        for arg in node.args.posonlyargs:
                            defined.add(arg.arg)
                        for arg in node.args.args:
                            defined.add(arg.arg)
                        for arg in node.args.kwonlyargs:
                            defined.add(arg.arg)
                        if node.args.vararg:
                            defined.add(node.args.vararg.arg)
                        if node.args.kwarg:
                            defined.add(node.args.kwarg.arg)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    defined.add(node.id)
                elif isinstance(node, ast.ExceptHandler) and node.name:
                    defined.add(node.name)
                elif isinstance(node, ast.comprehension):
                    for inner in ast.walk(node.target):
                        if isinstance(inner, ast.Name):
                            defined.add(inner.id)
            used = {node.id for node in ast.walk(tree)
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
            self.assertEqual(sorted(used - defined), [], name)


    def test_a_stale_staging_receipt_is_removed_but_a_pending_one_holds(self):
        stage = load("stage2_12_reusable_delivery_stage")
        active = "5f4981211e28ae309f6ed24399ccc15f7e3019f8"
        stale = {"source": active, "version": "0.3.72a0", "old": "x" * 40,
                 "core": "y" * 40}
        self.assertEqual(
            stage.receipt_state(stale, current_release=active,
                                version=stage.VERSION), "STALE")
        self.assertEqual(
            stage.receipt_state(stale, current_release="z" * 40,
                                version=stage.VERSION), "HOLD")
        self.assertEqual(
            stage.receipt_state(dict(stale, version=stage.VERSION),
                                current_release=active,
                                version=stage.VERSION), "HOLD")
        self.assertEqual(
            stage.receipt_state({"source": active}, current_release=active,
                                version=stage.VERSION), "HOLD")
        self.assertEqual(
            stage.receipt_state(dict(stale, source="not-a-sha"),
                                current_release=active,
                                version=stage.VERSION), "HOLD")


if __name__ == "__main__":
    unittest.main()
