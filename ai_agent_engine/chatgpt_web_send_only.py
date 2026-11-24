"""Stage 2.1: outbound-only transport contract, without a live browser.

The trusted host supplies a route pin; this module does not authorize it,
open a browser, read responses, settle mailbox ACKs or persist attempts.
SUBMITTED means a technical send operation returned, not model acceptance.
UNKNOWN_SEND is not safe to retry. Durable handling belongs to stage 2.4.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Protocol
from uuid import UUID

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_MSG = re.compile(r"msg_[0-9a-f]{32}\Z")
_ATTEMPT = re.compile(r"[0-9a-f]{64}\Z")


class SendContractError(ValueError):
    """Fixed diagnostic without message content or private route URLs."""


class SendStatus(str, Enum):
    NOT_SENT = "NOT_SENT"  # Port established no external send effect.
    SUBMITTED = "SUBMITTED"  # Technical submission, not recipient ACK.
    UNKNOWN_SEND = "UNKNOWN_SEND"  # External effect is uncertain.


@dataclass(frozen=True, slots=True)
class SendPin:
    """Identity of one outbound attempt, not a grant or a verified route."""

    owner_id: str
    project_id: str
    recipient_id: str
    conversation_id: str = field(repr=False)
    route_revision: int
    message_id: str
    correlation_id: str
    attempt_sha256: str

    def __post_init__(self) -> None:
        for value in (self.owner_id, self.project_id, self.recipient_id):
            if type(value) is not str or not _ID.fullmatch(value):
                raise SendContractError("INVALID_SEND_SCOPE")
        if type(self.conversation_id) is not str:
            raise SendContractError("INVALID_SEND_CONVERSATION")
        try:
            if str(UUID(self.conversation_id)) != self.conversation_id:
                raise ValueError
        except ValueError:
            raise SendContractError("INVALID_SEND_CONVERSATION") from None
        if type(self.route_revision) is not int or self.route_revision < 1:
            raise SendContractError("INVALID_SEND_REVISION")
        for value in (self.message_id, self.correlation_id):
            if type(value) is not str or not _MSG.fullmatch(value):
                raise SendContractError("INVALID_SEND_MESSAGE_ID")
        if (type(self.attempt_sha256) is not str
                or not _ATTEMPT.fullmatch(self.attempt_sha256)):
            raise SendContractError("INVALID_SEND_ATTEMPT")


@dataclass(frozen=True, slots=True)
class SendRequest:
    pin: SendPin
    body: str = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.pin) is not SendPin:
            raise SendContractError("INVALID_SEND_PIN")
        if (type(self.body) is not str or not self.body.strip()
                or "\x00" in self.body or len(self.body) > 8192):
            raise SendContractError("INVALID_SEND_BODY")
        try:
            self.body.encode("utf-8", "strict")
        except UnicodeError:
            raise SendContractError("INVALID_SEND_BODY") from None


@dataclass(frozen=True, slots=True)
class SendReceipt:
    """Only attempt metadata; never an assistant response or recipient ACK."""

    pin: SendPin
    status: SendStatus

    def __post_init__(self) -> None:
        if type(self.pin) is not SendPin or type(self.status) is not SendStatus:
            raise SendContractError("INVALID_SEND_RECEIPT")


class SendOnlyPort(Protocol):
    def send(self, request: SendRequest) -> SendReceipt: ...


def validate_send_receipt(request: SendRequest, receipt: object) -> SendReceipt:
    """Reject mismatched attempts and legacy text-bearing turn objects."""
    if (type(request) is not SendRequest or type(receipt) is not SendReceipt
            or receipt.pin != request.pin):
        raise SendContractError("UNVERIFIED_SEND_RECEIPT")
    return receipt
