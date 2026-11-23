"""WEB-18: synthetic private GPT2 route binder / single-writer tests."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

LINUX=sys.platform.startswith("linux")
if LINUX:
    FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_bind_private_route.py"
    SPEC=importlib.util.spec_from_file_location("web18_gpt2_bind_private_route",FILE)
    assert SPEC is not None and SPEC.loader is not None
    m=importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(m)


@unittest.skipUnless(LINUX,"Linux owner-admin single-writer runtime")
class GPT2PrivateRouteBindTests(unittest.TestCase):
    GPT1="https://chatgpt.com/g/"+(
        "g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine"
    )+"/c/12345678-1234-1234-1234-123456789abc"
    GPT2="https://chatgpt.com/g/"+(
        "g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine"
    )+"/c/abcdefab-cdef-4abc-8abc-abcdefabcdef"

    def write_private(self,path,payload):
        path.write_text(json.dumps(payload),encoding="utf-8")
        path.chmod(0o600)

    def test_private_pin_and_intent_strict_and_owner_only(self):
        with tempfile.TemporaryDirectory() as folder:
            pin=Path(folder)/"pin.json"
            intent=Path(folder)/"intent.json"
            self.write_private(pin,{
                "agent_id":"gpt2","chatgpt_project_id":m.PROJECT_ID,
                "direct_url":self.GPT2})
            self.write_private(intent,{
                "schema":1,"owner":"vl-ktk",
                "project":"ai-agent-engine",
                "intent":"ONE_PROJECT_CHAT_BOOTSTRAP_SEND",
                "status":"ONE_SHOT_INTENT_FSYNCED"})
            owner=SimpleNamespace(pw_uid=os.geteuid(),pw_gid=os.getegid())
            def h(name):
                if name=="web18_gpt2_bootstrap_once":
                    return SimpleNamespace(valid_new_chat=lambda u,old:
                        u==self.GPT2 and u!=old)
                raise AssertionError(name)
            with (mock.patch.object(m,"PIN",pin),
                  mock.patch.object(m,"INTENT",intent),
                  mock.patch.object(m.pwd,"getpwnam",return_value=owner),
                  mock.patch.object(m,"helper",side_effect=h)):
                self.assertEqual(m.pinned_new_chat(self.GPT1),self.GPT2)
                pin.chmod(0o644)
                with self.assertRaisesRegex(RuntimeError,
                                            "OWNER_PRIVATE_PIN_HOLD"):
                    m.pinned_new_chat(self.GPT1)
                pin.chmod(0o600)
                self.write_private(pin,{
                    "agent_id":"gpt1","chatgpt_project_id":m.PROJECT_ID,
                    "direct_url":self.GPT2})
                with self.assertRaisesRegex(RuntimeError,
                                            "OWNER_GPT2_PIN_OR_INTENT_HOLD"):
                    m.pinned_new_chat(self.GPT1)

    def test_sqlite_readback_exact_two_routes(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            with sqlite3.connect(base/"tasks.sqlite") as db:
                db.execute("""CREATE TABLE ae_chatgpt_routes(
                    owner_id TEXT, project_id TEXT,agent_id TEXT,
                    chatgpt_project_id TEXT,direct_url TEXT,revision INTEGER)""")
                db.execute("INSERT INTO ae_chatgpt_routes VALUES(?,?,?,?,?,?)",
                    ("vl-ktk","ai-agent-engine","gpt1",m.PROJECT_ID,
                     self.GPT1,1))
                db.execute("INSERT INTO ae_chatgpt_routes VALUES(?,?,?,?,?,?)",
                    ("vl-ktk","ai-agent-engine","gpt2",m.PROJECT_ID,
                     self.GPT2,1))
            with mock.patch.object(m,"STATE",base):
                self.assertTrue(m.exact_routes(self.GPT1,self.GPT2))
                self.assertFalse(m.exact_routes(self.GPT1,self.GPT1))
                with sqlite3.connect(base/"tasks.sqlite") as db:
                    db.execute("""UPDATE ae_chatgpt_routes SET revision=2
                                  WHERE agent_id='gpt2'""")
                self.assertFalse(m.exact_routes(self.GPT1,self.GPT2))

    def test_wrong_existing_route_is_not_rebound(self):
        audit=SimpleNamespace(inspect_route_rows=lambda:[
            ("gpt1",m.PROJECT_ID,self.GPT1,1)])
        with mock.patch.object(m,"helper",return_value=audit):
            self.assertTrue(m.route_not_yet_bound(self.GPT1))
            self.assertFalse(m.route_not_yet_bound(self.GPT2))

    def test_child_uses_existing_taskinbox_writer_and_no_send(self):
        child=m.BIND
        self.assertIn("SQLiteTaskStore(cfg[\"database\"])",child)
        self.assertIn("OwnerBrowserRuntime(inbox,scope",child)
        self.assertIn("bind_private_owner_project_chat(",child)
        self.assertIn("state/\"owner-route-gpt2-bootstrap.json\"",child)
        self.assertIn('route.agent_id!="gpt2"',child)
        for forbidden in (
            "browser_fill(", "message_send(", "message_ack(",
            ".click(", ".goto(", "inner_text(", "localStorage"
        ):
            self.assertNotIn(forbidden,child)

    def test_source_restarts_unit_and_tunnel_after_bind(self):
        source=FILE.read_text(encoding="utf-8")
        self.assertIn('["/usr/bin/systemctl","stop",UNIT]',source)
        self.assertIn('["/usr/bin/systemctl","restart",UNIT]',source)
        self.assertIn('["/usr/bin/systemctl","restart",TUNNEL]',source)
        self.assertIn("GPT2_ROUTE_EXISTS_NO_REBIND",source)
        self.assertIn("exact_routes(gpt1_url,gpt2_url)",source)
        self.assertNotIn("DELETE FROM ae_chatgpt_routes",source)


if __name__=="__main__":
    unittest.main()
