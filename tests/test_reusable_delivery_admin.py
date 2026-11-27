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


if __name__ == "__main__":
    unittest.main()
