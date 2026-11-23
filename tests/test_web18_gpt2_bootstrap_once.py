"""WEB-18 / 7.11: one-shot owner GPT2 Project bootstrap safety tests."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import importlib.util
import json
import os
import stat
import sys
import tempfile
import unittest

LINUX=sys.platform.startswith("linux")
if LINUX:
 FILE=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_bootstrap_once.py"
 SPEC=importlib.util.spec_from_file_location("web18_gpt2_bootstrap_once",FILE)
 assert SPEC is not None and SPEC.loader is not None
 module=importlib.util.module_from_spec(SPEC)
 SPEC.loader.exec_module(module)


@unittest.skipUnless(LINUX,"Linux-only owner-admin CDP browser runtime")
class OwnerGPT2BootstrapTests(unittest.TestCase):
    def url(self,ident="12345678-1234-1234-1234-123456789abc"):
        return module.PREFIX+"c/"+ident

    def test_only_exact_new_project_chat_url(self):
        current=self.url("abcdefab-cdef-4abc-8abc-abcdefabcdef")
        good=self.url()
        self.assertTrue(module.valid_new_chat(good,current))
        for bad in (
            current,
            "https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc",
            "https://chatgpt.com/g/g-p-other/c/12345678-1234-1234-1234-123456789abc",
            self.url()+"?utm=test",
            self.url()+"#one",
            self.url()+"/",
            self.url()+"-extra",
            "http://chatgpt.com/g/"+module.SLUG+
                "/c/12345678-1234-1234-1234-123456789abc",
            "https://example.com/g/"+module.SLUG+
                "/c/12345678-1234-1234-1234-123456789abc",
        ):
            with self.subTest(url=bad):
                self.assertFalse(module.valid_new_chat(bad,current))

    def receipt(self,status="NEW_PROJECT_CHAT_URL_VERIFIED",
                url=None,**kwargs):
        doc={"status":status,"direct_url":url,
             "original_tabs_preserved":True,
             "temporary_tab_opened":True,
             "send_attempted":True,
             "new_chat_url_verified":status=="NEW_PROJECT_CHAT_URL_VERIFIED"}
        doc.update(kwargs)
        return ("OWNER_GPT2_BOOTSTRAP_CHILD "+json.dumps(doc)+"\n").encode()

    def test_child_status_strict_when_url_is_reported(self):
        good=self.receipt(url=self.url())
        self.assertEqual(module.child_receipt(good)["direct_url"],self.url())
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            module.child_receipt(self.receipt(
                url=self.url(),send_attempted=False))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            module.child_receipt(self.receipt(
                url=self.url(),original_tabs_preserved=False))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            module.child_receipt(self.receipt(
                status="SEND_URL_NOT_YET_VERIFIED",url=self.url()))
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            module.child_receipt(self.receipt(
                status="SUCCESS",url=None))

    def test_untrusted_or_leaking_receipt_refused(self):
        with self.assertRaises(RuntimeError):
            module.child_receipt(b"not a trusted receipt")
        raw=json.loads(self.receipt(url=self.url()).split(b" ",1)[1])
        raw["private_cookie"]="not allowed"
        with self.assertRaisesRegex(RuntimeError,"OWNER_CHILD_RECEIPT_HOLD"):
            module.child_receipt(
                b"OWNER_GPT2_BOOTSTRAP_CHILD "+
                json.dumps(raw).encode()+b"\n")

    def test_durable_marker_rejects_duplicate_attempts(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            intent=root/"intent.json"
            owner=SimpleNamespace(
                pw_uid=os.geteuid(),pw_gid=os.getegid())
            with (mock.patch.object(module,"INTENT",intent),
                  mock.patch.object(module,"STATE",root),
                  mock.patch.object(module.pwd,"getpwnam",
                                    return_value=owner)):
                module.create_durable_intent("f"*32,
                                            "https://chatgpt.com/g/project")
                self.assertTrue(intent.is_file())
                self.assertEqual(stat.S_IMODE(intent.stat().st_mode),0o600)
                self.assertEqual(json.loads(intent.read_text())
                                 ["request_id"],"f"*32)
                with self.assertRaisesRegex(RuntimeError,
                                            "GPT2_ONE_SHOT_ALREADY_CLAIMED"):
                    module.create_durable_intent(
                        "f"*32,"https://chatgpt.com/g/project")

    def test_child_has_exactly_one_send_and_never_reads_reply(self):
        child=module.CHILD
        self.assertEqual(child.count("button.click("),1)
        self.assertEqual(child.count("editor.fill("),1)
        self.assertLess(child.index('output["send_attempted"]=True'),
                        child.index("button.click("))
        self.assertIn('if not output["send_attempted"]:',child)
        self.assertIn("new.close()",child)
        self.assertIn('context.new_page()',child)
        self.assertIn('WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")',child)
        for forbidden in ("message_receive(", ".inner_text(", "inner_text(",
                          "page.content(", "response.text(", "localStorage"):
            self.assertNotIn(forbidden,child)

    def test_source_pins_gpt2_only_after_independent_readback(self):
        source=FILE.read_text(encoding="utf-8")
        self.assertIn("verify.ui_ready(session,matching[0])",source)
        self.assertIn('"agent_id":"gpt2"',source)
        self.assertIn("manager.private_write(PIN",source)
        self.assertIn('"gpt2_sqlite_route_registered":False',source)
        self.assertNotIn("bind_once(",source)
        self.assertNotIn("message_ack(",source)


if __name__=="__main__":
    unittest.main()
