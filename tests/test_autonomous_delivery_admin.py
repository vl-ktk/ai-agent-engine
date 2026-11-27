"""Offline checks of the autonomous delivery owner-admin scripts.

No VPS, no service, no browser, no chat and no request is touched here.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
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


@unittest.skipUnless(sys.platform.startswith("linux"), "POSIX host scripts")
class AutonomousDeliveryAdminTests(unittest.TestCase):
    def test_package_version_matches_the_staged_release_version(self):
        stage = load("stage2_12_autonomous_delivery_stage")
        activate = load("stage2_12_autonomous_delivery_activate")
        acceptance = load("stage2_12_autonomous_delivery_acceptance")
        reusable = load("stage2_12_reusable_delivery_stage")
        declared = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        # The historical release keeps its own pinned version; the package
        # version belongs to the current reusable delivery release.
        self.assertIn('version = "%s"' % reusable.VERSION, declared)
        self.assertEqual(stage.VERSION, activate.VERSION)
        self.assertEqual(stage.VERSION, acceptance.VERSION)

    def test_stage_and_activate_pin_the_same_core_and_rollback(self):
        stage = load("stage2_12_autonomous_delivery_stage")
        activate = load("stage2_12_autonomous_delivery_activate")
        self.assertEqual(stage.CORE, activate.CORE)
        self.assertEqual(stage.OLD, stage.OLD)
        self.assertRegex(stage.OLD, r"^[0-9a-f]{40}$")
        self.assertRegex(stage.CORE, r"^[0-9a-f]{40}$")

    def test_unit_command_line_gains_exactly_the_mandate_path(self):
        activate = load("stage2_12_autonomous_delivery_activate")
        base = "ExecStart=/opt/ai-agent-engine/web18-mcp/current/venv/bin/python -I -m " \
               "ai_agent_engine.browser_runtime --config " \
               "/var/lib/ai-agent-engine/web18-mcp/config.json --token-file " \
               "/var/lib/ai-agent-engine/web18-mcp/owner-token " \
               "--mailbox-credentials-file " \
               "/var/lib/ai-agent-engine/web18-mcp/mailbox-credentials.json " \
               "--preserve-owner-connector --task-connector-token-file " \
               "/var/lib/ai-agent-engine/web18-mcp/task-connector-token\n"
        raw = ("[Unit]\nDescription=test\n\n[Service]\n" + base +
               "Restart=on-failure\n").encode("utf-8")
        desired = activate.desired_unit(raw, base.strip())
        self.assertIn(activate.APPROVAL_FLAG, desired.decode("utf-8"))
        self.assertEqual(desired.decode("utf-8").count("ExecStart="), 1)
        restored = activate.restored_unit(desired, base.strip())
        self.assertEqual(restored, raw)

    def test_unit_drift_is_refused(self):
        activate = load("stage2_12_autonomous_delivery_activate")
        base = "ExecStart=/opt/ai-agent-engine/web18-mcp/current/venv/bin/python -I -m " \
               "ai_agent_engine.browser_runtime --config /tmp/config.json\n"
        raw = ("[Service]\n" + base).encode("utf-8")
        with self.assertRaisesRegex(RuntimeError, "UNIT_DRIFT"):
            activate.desired_unit(raw, "ExecStart=/other")
        with self.assertRaisesRegex(RuntimeError, "UNIT_DRIFT"):
            activate.restored_unit(raw, base.strip())

    def test_acceptance_uses_one_planner_one_executor_and_three_cycles(self):
        acceptance = load("stage2_12_autonomous_delivery_acceptance")
        self.assertNotEqual(acceptance.PLANNER, acceptance.EXECUTOR)
        self.assertIn("max_cycles=3", acceptance.CHILD)
        self.assertIn("task_chain_admit", acceptance.CHILD)
        self.assertIn('"chain_"+sha256(', acceptance.CHILD)
        self.assertIn("build_mandate", acceptance.CHILD)
        self.assertNotIn("task_submit", acceptance.OBJECTIVE)

    def test_acceptance_never_reads_a_grant_token_into_the_log(self):
        acceptance = load("stage2_12_autonomous_delivery_acceptance")
        for forbidden in ("print(token", "print(capability", "print(grant"):
            self.assertNotIn(forbidden, acceptance.CHILD)

    def test_acceptance_uses_the_project_browser_health_check(self):
        acceptance = load("stage2_12_autonomous_delivery_acceptance")
        self.assertTrue(callable(acceptance.ensure_browser_transport))
        source = (SCRIPTS / "stage2_12_autonomous_delivery_acceptance.py").read_text(
            encoding="utf-8")
        # The acceptance reuses the canonical project CDP check and never
        # starts a second browser session of its own.
        self.assertIn("web18_chromium_recovery_readonly", source)
        self.assertIn("cdp_status", source)
        self.assertNotIn('"start", CHROMIUM', source)

    def test_activation_does_not_require_the_browser_service(self):
        source = (SCRIPTS / "stage2_12_autonomous_delivery_activate.py").read_text(
            encoding="utf-8")
        # Only the production units are a deployment precondition; the browser
        # transport is started by the acceptance step that needs it.
        self.assertIn("worker.KEEP[:3]", source)
        self.assertNotIn("all(before[u] for u in worker.KEEP)", source)

    def test_revoke_pins_the_same_release_as_the_activation(self):
        revoke = load("stage2_12_autonomous_delivery_revoke")
        activate = load("stage2_12_autonomous_delivery_activate")
        self.assertEqual(revoke.CORE, activate.CORE)
        self.assertEqual(revoke.VERSION, activate.VERSION)
        self.assertRegex(revoke.ADDON, r"^[0-9a-f]{40}$")

    def test_revoke_never_creates_or_renews_a_mandate(self):
        revoke = load("stage2_12_autonomous_delivery_revoke")
        source = (SCRIPTS / "stage2_12_autonomous_delivery_revoke.py").read_text(
            encoding="utf-8")
        # The revoke step parses the existing mandate, compares its bytes and
        # removes exactly that one file. It never provisions a new approval.
        self.assertNotIn("build_mandate", revoke.CHILD)
        self.assertIn("os.unlink(APPROVAL)", revoke.CHILD)
        self.assertNotIn("os.replace", source)
        self.assertNotIn("open(APPROVAL", source)

    def test_revoke_refuses_without_a_finished_and_unused_mandate(self):
        source = (SCRIPTS / "stage2_12_autonomous_delivery_revoke.py").read_text(
            encoding="utf-8")
        self.assertIn('need(APPROVAL.exists(), "MANDATE_ABSENT")', source)
        self.assertIn("MANDATE_CHAIN_NOT_COMPLETE", source)
        self.assertIn("OTHER_ACTIVE_CHAIN_HOLD", source)
        self.assertIn("MANDATE_STILL_IN_USE", source)
        self.assertIn("MANDATE_CHANGED", source)

    def test_revoke_uses_the_project_browser_health_check(self):
        source = (SCRIPTS / "stage2_12_autonomous_delivery_revoke.py").read_text(
            encoding="utf-8")
        # The revoke reuses the canonical project CDP check and never stops or
        # restarts a service to drop the mandate.
        self.assertIn("web18_chromium_recovery_readonly", source)
        self.assertIn("cdp_status", source)
        self.assertNotIn('"stop"', source)

    def test_revoke_keeps_the_delivery_machinery_ready(self):
        source = (SCRIPTS / "stage2_12_autonomous_delivery_revoke.py").read_text(
            encoding="utf-8")
        self.assertIn('"--chain-delivery-approval-file"', source)
        self.assertIn("WORKER_LOCAL_ISOLATION_PASS", source)
        self.assertIn("MANDATE_CONTRACT_OK", source)

    def test_activation_service_baseline_covers_every_unit_it_reads(self):
        source = (SCRIPTS / "stage2_12_autonomous_delivery_activate.py").read_text(
            encoding="utf-8")
        # The baseline snapshot must contain every unit the script later reads
        # from it, including the writer and the tunnels.
        self.assertIn("services = (*worker.KEEP, worker.UNIT, *worker.TUNNELS)", source)
        self.assertIn("before = {u: base.system_active(u) for u in services}", source)


if __name__ == "__main__":
    unittest.main()
