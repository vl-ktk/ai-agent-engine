"""Offline probe and immutable-release checks for the owner rotation addon."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "ops/admin-scripts"
def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class RotationReleaseTests(unittest.TestCase):
    def test_new_owner_tool_without_worker_or_legacy_changes(self):
        worker = load("stage2_12_enable_task_connector")
        old = load("stage2_12_isolated_task_activate").new_probe(worker.PROBE)
        registered = load("stage2_12_registered_chat_activate").new_probe(old)
        new = load("stage2_12_chat_rotation_activate").new_probe(registered)
        self.assertIn('admin={"task_assign","task_delegate","task_revoke","task_collect","browser_open_registered_chat","browser_rotate_registered_chat"}', new)
        self.assertIn("len(names)==33", new)
        self.assertIn("len(names)==27", new)
        self.assertIn('=={"task_read","task_submit"}', new)
        compile(new, "rotation-probe", "exec")

    def test_pinned_rollback_and_distinct_receipt(self):
        stage = load("stage2_12_chat_rotation_stage")
        old = load("stage2_12_registered_chat_stage")
        self.assertEqual(stage.VERSION, "0.3.57a0")
        self.assertEqual(stage.OLD, "726e5d51f5209dbd270a4b630d5c06f56db99ce9")
        self.assertEqual(stage.CORE, old.CORE)
        self.assertNotEqual(stage.RECEIPT, old.RECEIPT)

    def test_probe_drift_refused(self):
        with self.assertRaisesRegex(RuntimeError, "PROBE_DRIFT"):
            load("stage2_12_chat_rotation_activate").new_probe("unknown")


class OwnerDispatchReleaseTests(unittest.TestCase):
    def test_new_owner_tool_preserves_worker_and_legacy_isolation(self):
        worker=load("stage2_12_enable_task_connector")
        old=load("stage2_12_chat_rotation_activate").new_probe(
            load("stage2_12_registered_chat_activate").new_probe(
                load("stage2_12_isolated_task_activate").new_probe(worker.PROBE)))
        new=load("stage2_12_owner_dispatch_activate").new_probe(old)
        self.assertIn('"browser_dispatch_capability_task"}',new)
        self.assertIn("len(names)==34",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"dispatch-probe","exec")

    def test_release_pins_previous_active_version(self):
        stage=load("stage2_12_owner_dispatch_stage")
        self.assertEqual(stage.VERSION,"0.3.60a0")
        self.assertEqual(stage.OLD,"596ad1b2d5b0539a45e5fe3e4053261673fbf250")
        self.assertNotEqual(stage.RECEIPT,load("stage2_12_capability_dispatch_stage").RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_owner_dispatch_activate").new_probe("unknown")


class CorrelatedReturnReleaseTests(unittest.TestCase):
    def test_return_tool_is_owner_only_and_probe_is_compilable(self):
        worker=load("stage2_12_enable_task_connector")
        old=load("stage2_12_owner_dispatch_activate").new_probe(
            load("stage2_12_chat_rotation_activate").new_probe(
                load("stage2_12_registered_chat_activate").new_probe(
                    load("stage2_12_isolated_task_activate").new_probe(worker.PROBE))))
        new=load("stage2_12_correlated_return_activate").new_probe(old)
        self.assertIn('"browser_dispatch_capability_task","task_reserve_return"}',new)
        self.assertIn("len(names)==35",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"correlated-return-probe","exec")

    def test_release_is_pinned_and_drift_refused(self):
        stage=load("stage2_12_correlated_return_stage")
        old=load("stage2_12_owner_dispatch_stage")
        self.assertEqual(stage.VERSION,"0.3.61a0")
        self.assertEqual(stage.OLD,"e89db322c1c3fc8a4adfd98f43d81adee50a0c38")
        self.assertEqual(stage.CORE,old.CORE)
        self.assertNotEqual(stage.RECEIPT,old.RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_correlated_return_activate").new_probe("unknown")


class AgentProposalReleaseTests(unittest.TestCase):
    def test_proposal_tool_is_owner_only_and_probe_is_compilable(self):
        worker=load("stage2_12_enable_task_connector")
        probe=worker.PROBE
        for name in ("stage2_12_isolated_task_activate",
                     "stage2_12_registered_chat_activate",
                     "stage2_12_chat_rotation_activate",
                     "stage2_12_owner_dispatch_activate",
                     "stage2_12_correlated_return_activate"):
            probe=load(name).new_probe(probe)
        new=load("stage2_12_agent_proposal_activate").new_probe(probe)
        self.assertIn('"task_reserve_return","task_reserve_proposal"}',new)
        self.assertIn("len(names)==36",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"agent-proposal-probe","exec")

    def test_release_is_pinned_and_drift_refused(self):
        stage=load("stage2_12_agent_proposal_stage")
        old=load("stage2_12_correlated_return_stage")
        self.assertEqual(stage.VERSION,"0.3.62a0")
        self.assertEqual(stage.OLD,"f3d498b56c1ea04f5a4681dc63044e628f308f65")
        self.assertEqual(stage.CORE,old.CORE)
        self.assertNotEqual(stage.RECEIPT,old.RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_agent_proposal_activate").new_probe("unknown")


class ExchangeStateReleaseTests(unittest.TestCase):
    def test_exchange_tools_are_owner_only_and_probe_is_compilable(self):
        probe=load("stage2_12_enable_task_connector").PROBE
        for name in ("stage2_12_isolated_task_activate",
                     "stage2_12_registered_chat_activate",
                     "stage2_12_chat_rotation_activate",
                     "stage2_12_owner_dispatch_activate",
                     "stage2_12_correlated_return_activate",
                     "stage2_12_agent_proposal_activate"):
            probe=load(name).new_probe(probe)
        new=load("stage2_12_exchange_state_activate").new_probe(probe)
        self.assertIn('"task_reserve_proposal","task_exchange_status","task_exchange_advance"}',new)
        self.assertIn("len(names)==38",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"exchange-state-probe","exec")

    def test_release_is_pinned_and_drift_refused(self):
        stage=load("stage2_12_exchange_state_stage")
        old=load("stage2_12_agent_proposal_stage")
        self.assertEqual(stage.VERSION,"0.3.63a0")
        self.assertEqual(stage.OLD,"17ea0909211dfa4e366b8cb100c617c37a065bae")
        self.assertEqual(stage.CORE,old.CORE)
        self.assertNotEqual(stage.RECEIPT,old.RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_exchange_state_activate").new_probe("unknown")


class ExchangeRecoveryReleaseTests(unittest.TestCase):
    def test_admission_is_owner_only_and_probe_is_compilable(self):
        probe=load("stage2_12_enable_task_connector").PROBE
        for name in ("stage2_12_isolated_task_activate",
                     "stage2_12_registered_chat_activate",
                     "stage2_12_chat_rotation_activate",
                     "stage2_12_owner_dispatch_activate",
                     "stage2_12_correlated_return_activate",
                     "stage2_12_agent_proposal_activate",
                     "stage2_12_exchange_state_activate"):
            probe=load(name).new_probe(probe)
        new=load("stage2_12_exchange_recovery_activate").new_probe(probe)
        self.assertIn('"task_exchange_advance","task_exchange_admit"}',new)
        self.assertIn("len(names)==39",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"exchange-recovery-probe","exec")

    def test_release_is_pinned_and_drift_refused(self):
        stage=load("stage2_12_exchange_recovery_stage")
        old=load("stage2_12_exchange_state_stage")
        self.assertEqual(stage.VERSION,"0.3.64a0")
        self.assertEqual(stage.OLD,"8fb51fe6505c9f6f575266f144ce90e592b7973c")
        self.assertEqual(stage.CORE,old.CORE)
        self.assertNotEqual(stage.RECEIPT,old.RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_exchange_recovery_activate").new_probe("unknown")


class TaskChainReleaseTests(unittest.TestCase):
    def test_chain_tools_are_owner_only_and_probe_is_compilable(self):
        probe=load("stage2_12_enable_task_connector").PROBE
        for name in ("stage2_12_isolated_task_activate",
                     "stage2_12_registered_chat_activate",
                     "stage2_12_chat_rotation_activate",
                     "stage2_12_owner_dispatch_activate",
                     "stage2_12_correlated_return_activate",
                     "stage2_12_agent_proposal_activate",
                     "stage2_12_exchange_state_activate",
                     "stage2_12_exchange_recovery_activate"):
            probe=load(name).new_probe(probe)
        new=load("stage2_12_task_chain_activate").new_probe(probe)
        self.assertIn('"task_exchange_admit","task_chain_admit","task_chain_status"}',new)
        self.assertIn("len(names)==41",new)
        self.assertIn("len(names)==27",new)
        self.assertIn('=={"task_read","task_submit"}',new)
        compile(new,"task-chain-probe","exec")

    def test_release_is_pinned_and_drift_refused(self):
        stage=load("stage2_12_task_chain_stage")
        old=load("stage2_12_exchange_recovery_stage")
        self.assertEqual(stage.VERSION,"0.3.65a0")
        self.assertEqual(stage.OLD,"c702672f3d18e3bc7d2638aeeeb8b19da1006b03")
        self.assertEqual(stage.CORE,old.CORE)
        self.assertNotEqual(stage.RECEIPT,old.RECEIPT)
        with self.assertRaisesRegex(RuntimeError,"PROBE_DRIFT"):
            load("stage2_12_task_chain_activate").new_probe("unknown")
