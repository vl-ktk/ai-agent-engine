"""Offline send-only port fixture; no live browser or provider connection."""
from dataclasses import FrozenInstanceError, asdict, replace
from types import SimpleNamespace
import unittest

from ai_agent_engine.chatgpt_web_send_only import (
    SendContractError, SendOnlyPort, SendPin, SendReceipt, SendRequest,
    SendStatus, validate_send_receipt,
)


class FakeSendOnlyPort:
    """Test double only: configured technical outcome, no assistant output."""

    def __init__(self, status: SendStatus):
        self.status = status
        self.calls: list[SendRequest] = []

    def send(self, request: SendRequest) -> SendReceipt:
        self.calls.append(request)
        return SendReceipt(request.pin, self.status)


class SendOnlyContractTests(unittest.TestCase):
    def setUp(self):
        self.pin = SendPin(
            "owner", "project", "gpt2", "11111111-2222-4333-8444-555555555555",
            1, "msg_" + "a" * 32, "msg_" + "b" * 32, "c" * 64,
        )
        self.request = SendRequest(self.pin, "Тестовое поручение")

    def test_send_only_fixture(self):
        port: SendOnlyPort = FakeSendOnlyPort(SendStatus.SUBMITTED)
        receipt = validate_send_receipt(self.request, port.send(self.request))
        self.assertEqual(port.calls, [self.request])
        self.assertIs(receipt.status, SendStatus.SUBMITTED)
        self.assertFalse(hasattr(port, "complete"))
        self.assertFalse(hasattr(port, "read"))

    def test_all_technical_outcomes(self):
        for status in SendStatus:
            with self.subTest(status=status):
                port = FakeSendOnlyPort(status)
                receipt = validate_send_receipt(self.request, port.send(self.request))
                self.assertIs(receipt.status, status)
                self.assertEqual(len(port.calls), 1)

    def test_receipt_has_no_response_or_ack(self):
        receipt = FakeSendOnlyPort(SendStatus.SUBMITTED).send(self.request)
        self.assertEqual(set(asdict(receipt)), {"pin", "status"})
        for name in ("body", "text", "answer", "response", "provider_ack"):
            self.assertFalse(hasattr(receipt, name))
            self.assertNotIn(name, asdict(receipt)["pin"])

    def test_legacy_or_untyped_receipt_rejected(self):
        for value in (None, "answer", {"status": "SUBMITTED"},
                      SimpleNamespace(model_id="gpt", text="answer")):
            with self.subTest(value=type(value)), self.assertRaises(SendContractError):
                validate_send_receipt(self.request, value)

    def test_mismatched_pin_rejected(self):
        changes = {"owner_id": "other", "project_id": "other", "recipient_id": "gpt1",
                   "conversation_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
                   "route_revision": 2, "message_id": "msg_" + "d" * 32,
                   "correlation_id": "msg_" + "e" * 32, "attempt_sha256": "f" * 64}
        for field, value in changes.items():
            with self.subTest(field=field), self.assertRaises(SendContractError):
                validate_send_receipt(self.request, SendReceipt(
                    replace(self.pin, **{field: value}), SendStatus.SUBMITTED))

    def test_invalid_pins_rejected(self):
        changes = {"owner_id": "", "project_id": "bad id", "recipient_id": None,
                   "conversation_id": "not-a-uuid", "route_revision": True,
                   "message_id": "bad", "correlation_id": "bad", "attempt_sha256": "bad"}
        for field, value in changes.items():
            with self.subTest(field=field), self.assertRaises(SendContractError):
                replace(self.pin, **{field: value})

    def test_invalid_body_rejected(self):
        for value in (None, "", "   ", "x\x00y", "a" * 8193, "\ud800"):
            with self.subTest(length=len(value) if isinstance(value, str) else None), self.assertRaises(SendContractError):
                SendRequest(self.pin, value)
        self.assertEqual(len(SendRequest(self.pin, "я" * 8192).body), 8192)

    def test_strict_receipt_types(self):
        with self.assertRaises(SendContractError):
            SendReceipt(self.pin, "SUBMITTED")
        with self.assertRaises(SendContractError):
            SendReceipt(None, SendStatus.SUBMITTED)
        with self.assertRaises(SendContractError):
            SendRequest(None, "message")

    def test_immutable_and_repr_private(self):
        receipt = SendReceipt(self.pin, SendStatus.UNKNOWN_SEND)
        for obj, field, value in ((self.request, "body", "changed"),
                                  (receipt, "status", SendStatus.SUBMITTED),
                                  (self.pin, "route_revision", 2)):
            with self.assertRaises(FrozenInstanceError):
                setattr(obj, field, value)
        self.assertNotIn(self.request.body, repr(self.request))
        self.assertNotIn(self.pin.conversation_id, repr(self.request))
        self.assertNotIn(self.pin.conversation_id, repr(receipt))


if __name__ == "__main__":
    unittest.main()
