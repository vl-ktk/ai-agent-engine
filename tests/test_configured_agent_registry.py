"""Disposable SQLite tests; no real agents, credentials or provider calls."""
from contextlib import closing
import sqlite3
import tempfile
from pathlib import Path
from threading import RLock
import unittest

from ai_agent_engine.agent_message_bus import AgentMessageBus
from ai_agent_engine.task_capabilities import TaskCapabilityStore, CapabilityDenied
from ai_agent_engine.configured_agent_registry import ConfiguredAgentRegistry


class ConfiguredAgentRegistryTests(unittest.TestCase):
    def store(self,db,owner="owner",project="project",now=1000):
        bus=AgentMessageBus(db,RLock(),owner_id=owner,project_id=project)
        return TaskCapabilityStore(bus,clock=lambda:now)

    def rows(self,db):
        return db.execute("SELECT owner_id,project_id,agent_id,first_registered_at "
                          "FROM ae_logical_agent_registry ORDER BY 1,2,3").fetchall()

    def test_configured_agents_registered_once_and_stable_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"test.sqlite"
            peers={"gpt1":frozenset({"gpt2"}),"gpt2":frozenset({"gpt1"})}
            with closing(sqlite3.connect(path)) as db:
                registry=ConfiguredAgentRegistry(self.store(db),peers)
                before=registry.principals()
                self.assertEqual(self.rows(db),[("owner","project","gpt1",1000),
                                                ("owner","project","gpt2",1000)])
            with closing(sqlite3.connect(path)) as db:
                registry=ConfiguredAgentRegistry(self.store(db,now=1200),peers)
                self.assertEqual(registry.principals(),before)
                self.assertEqual(self.rows(db),[("owner","project","gpt1",1000),
                                                ("owner","project","gpt2",1000)])

    def test_history_cannot_expand_current_configured_authority(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(Path(folder)/"test.sqlite")) as db:
            store=self.store(db)
            ConfiguredAgentRegistry(store,{"gpt1":frozenset({"gpt2"}),
                                           "gpt2":frozenset({"gpt1"})})
            registry=ConfiguredAgentRegistry(store,{"gpt1":frozenset()})
            self.assertEqual(registry.principal("gpt1").allowed_peers,frozenset())
            for agent in ("gpt2","unconfigured",None):
                with self.assertRaisesRegex(CapabilityDenied,"LOGICAL_AGENT_NOT_CONFIGURED"):
                    registry.principal(agent)
            self.assertEqual(len(self.rows(db)),2)

    def test_scope_isolation_and_provider_neutral_configured_ids(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(Path(folder)/"test.sqlite")) as db:
            peers={"planner":frozenset({"executor"}),"executor":frozenset({"planner"})}
            a=ConfiguredAgentRegistry(self.store(db),peers)
            b=ConfiguredAgentRegistry(self.store(db,project="other"),peers)
            self.assertNotEqual(a.principal("planner"),b.principal("planner"))
            self.assertEqual(len(self.rows(db)),4)
            with self.assertRaisesRegex(CapabilityDenied,"LOGICAL_AGENT_NOT_CONFIGURED"):
                a.principal("gpt1")

    def test_invalid_graph_has_no_registry_side_effect(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(Path(folder)/"test.sqlite")) as db:
            store=self.store(db)
            with self.assertRaises(ValueError):
                ConfiguredAgentRegistry(store,{"gpt1":frozenset({"unknown"})})
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE "
                                         "name='ae_logical_agent_registry'").fetchone())
