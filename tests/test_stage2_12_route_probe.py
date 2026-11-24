"""Read-only SQLite and sanitized host probe results, without a live browser."""
import json
from contextlib import closing
from pathlib import Path
import runpy
import sqlite3
import tempfile
import threading
import unittest
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry

SCRIPT = Path(__file__).resolve().parents[1] / "ops/admin-scripts/stage2_12_route_probe.py"


class RouteProbeTests(unittest.TestCase):
    def setUp(self):
        self.module = runpy.run_path(str(SCRIPT))
        self.validate = self.module["validate_result"]

    def test_readonly_registry_never_creates_schema_or_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tasks.sqlite"
            with closing(sqlite3.connect(path)) as writer:
                args = dict(owner_id="vl-ktk", project_id="ai-agent-engine",
                            chatgpt_project_id="g-p-fixture", allowed_agents=frozenset({"gpt1","gpt2"}))
                ChatGPTProjectRouteRegistry(writer, threading.RLock(), **args)
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as reader:
                    reader.execute("PRAGMA query_only=ON")
                    registry = ChatGPTProjectRouteRegistry(reader, threading.RLock(), **args)
                    self.assertEqual(registry.history(agent_id="gpt1"), ())
                    self.assertEqual(reader.total_changes, 0)
                    with self.assertRaises(sqlite3.OperationalError):
                        reader.execute("DELETE FROM ae_chatgpt_routes")
            # Missing schema fails closed rather than creating it.
            empty = Path(tmp) / "empty.sqlite"
            sqlite3.connect(empty).close()
            with closing(sqlite3.connect(empty.as_uri()+"?mode=ro", uri=True)) as reader:
                reader.execute("PRAGMA query_only=ON")
                with self.assertRaises(sqlite3.OperationalError):
                    ChatGPTProjectRouteRegistry(reader, threading.RLock(), **args)

    def result(self):
        return dict(status="OBSERVED", sqlite_changes=0, browser_mutations=False,
                    shape=dict(contexts=1,project_tabs=1,project_ui_ready=True,
                               chat_tabs=[1,1],chat_ui_ready=[True,True],
                               recognized_editors=[1,1],generic_editors=[1,1]),
                    routes=[dict(agent_id=a, revision=1, route_editor="OBSERVED",
                                 draft_text="EMPTY_TEXT") for a in ("gpt1","gpt2")])

    def test_statuses_only(self):
        value = self.result()
        self.assertEqual(self.validate(json.dumps(value)), value)
        self.assertEqual(self.validate('{"status":"HOLD","stage":"LEASE"}'),
                         dict(status="HOLD", stage="LEASE"))

    def test_unexpected_content_rejected(self):
        for value in [dict(status="HOLD",stage="private error"),
                      dict(status="HOLD",stage="LEASE",url="secret")]:
            with self.assertRaises(ValueError):
                self.validate(json.dumps(value))
        value = self.result()
        value["routes"][0]["draft_text"] = "private draft"
        with self.assertRaises(ValueError):
            self.validate(json.dumps(value))
        value = self.result()
        value["routes"][0]["direct_url"] = "secret"
        with self.assertRaises(ValueError):
            self.validate(json.dumps(value))

    def test_child_is_syntactically_valid(self):
        compile(self.module["CHILD"], "<child>", "exec")


if __name__ == "__main__":
    unittest.main()
