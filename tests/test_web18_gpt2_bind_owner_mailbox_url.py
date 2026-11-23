"""WEB-18 owner-created GPT2 private-mailbox route pin tests.

No user URL or conversation UUID enters this test or source repository.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
from pathlib import Path
from unittest import TestCase,main
from unittest.mock import patch
import json

P=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_gpt2_bind_owner_mailbox_url.py"
SPEC=importlib.util.spec_from_file_location("web18_gpt2_bind_owner_mailbox_url",P)
assert SPEC is not None and SPEC.loader is not None
mod=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

EXAMPLE="https://chatgpt.com/g/g-p-example-project/c/00000000-0000-4000-8000-000000000001"
ORIGINAL="https://chatgpt.com/g/g-p-example-project/c/00000000-0000-4000-8000-000000000002"


class FakeAudit:
    @staticmethod
    def valid_project_chat(url):
        return url==EXAMPLE


class ManualOwnerChatBindTests(TestCase):
    def test_accepts_exact_pinned_owner_message_without_logging_it(self):
        with patch.object(mod,"EXPECTED_URL_SHA256",
                          sha256(EXAMPLE.encode()).hexdigest()),\
             patch.object(mod,"helper",return_value=FakeAudit):
            self.assertEqual(mod.safe_owner_url(
                mod.NOTICE_MARKER+EXAMPLE,ORIGINAL),EXAMPLE)

    def test_refuses_untrusted_or_different_notice(self):
        with patch.object(mod,"EXPECTED_URL_SHA256",
                          sha256(EXAMPLE.encode()).hexdigest()),\
             patch.object(mod,"helper",return_value=FakeAudit):
            for body in ("",EXAMPLE,"wrong\n"+EXAMPLE,
                         mod.NOTICE_MARKER+EXAMPLE+"\n",
                         mod.NOTICE_MARKER+ORIGINAL,
                         mod.NOTICE_MARKER+EXAMPLE+"?query=1"):
                with self.subTest(case=len(body)):
                    with self.assertRaises(RuntimeError):
                        mod.safe_owner_url(body,ORIGINAL)
            with self.assertRaisesRegex(
                RuntimeError,"OWNER_GPT2_URL_SCOPE_HOLD"):
                mod.safe_owner_url(mod.NOTICE_MARKER+EXAMPLE,EXAMPLE)

    def test_notice_identity_and_scope_are_pinned(self):
        self.assertEqual(mod.NOTICE_REQUEST,
            "web18-owner-gpt2-user-url-20261124-a5cf2e1")
        self.assertTrue(mod.NOTICE_ID.startswith("msg_"))
        self.assertEqual(len(mod.NOTICE_ID),36)
        self.assertEqual(len(mod.EXPECTED_URL_SHA256),64)
        self.assertIn("SELECT owner_id,project_id,sender_id,recipient_id,kind,",
                      P.read_text())
        self.assertIn("PRAGMA query_only=ON",P.read_text())
        self.assertIn("rows[0][8] is not None",P.read_text())

    def test_bind_script_reuses_existing_single_writer(self):
        source='''runtime,state/"owner-route-gpt2-bootstrap.json")'''
        class FakeBinder: BIND=source
        with patch.object(mod,"helper",return_value=FakeBinder):
            replaced=mod.manual_bind_script()
        self.assertEqual(replaced.count(
            '"owner-route-gpt2-owner-provided.json"'),1)
        self.assertNotIn("bootstrap.json",replaced)
        class BrokenBinder: BIND="uncertain"
        with patch.object(mod,"helper",return_value=BrokenBinder):
            with self.assertRaisesRegex(
                RuntimeError,"OWNER_BIND_SOURCE_CHANGED_HOLD"):
                mod.manual_bind_script()

    def test_source_does_not_send_change_draft_or_publish_private_url(self):
        source=P.read_text()
        self.assertIn("verify.open_one_chat_tab(url)",source)
        self.assertIn("manager.private_write(PIN,",source)
        self.assertIn('["/usr/bin/systemctl","stop",UNIT]',source)
        self.assertIn('["/usr/bin/systemctl","restart",TUNNEL]',source)
        self.assertNotIn(".fill(",source)
        self.assertNotIn("send_button(",source)
        self.assertNotIn("message_send(",source)
        self.assertNotIn("owner-route-gpt2-bootstrap.json\"\n",source)
        self.assertNotIn("json.dumps(doc)+\"\\n\"",source)
        self.assertNotIn("6b04b9c9",source)
        self.assertNotIn("GPT2 READY",source)
        self.assertNotIn("owner-gpt2-bootstrap-once-v1.json",source)

if __name__=="__main__":
    main()
