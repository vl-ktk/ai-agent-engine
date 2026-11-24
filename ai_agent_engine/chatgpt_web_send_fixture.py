"""Stage 2.2: send-only port for a disposable, synthetic Chromium page.

No production endpoint, navigation, response extraction or mailbox ACK.
The test host supplies a freshly isolated about:blank fixture page
with an exact synthetic conversation address. This is not a live ChatGPT driver or an authorization mechanism.
"""
from __future__ import annotations

from .chatgpt_web_send_only import (
    SendContractError, SendPin, SendReceipt, SendRequest, SendStatus,
)

FIXTURE_PREFIX = "about:blank#send-only-c-"
_COMPOSER = "textarea#prompt-textarea"
_SEND = 'button[data-testid="send-button"]'


class FixtureChromiumSendPort:
    """One synthetic attempt; caller owns browser isolation and lifecycle."""

    def __init__(self, page, pin: SendPin):
        if type(pin) is not SendPin:
            raise SendContractError("INVALID_FIXTURE_PIN")
        self._page = page
        self._pin = pin
        self._url = f"{FIXTURE_PREFIX}{pin.conversation_id}"
        self._used = False

    def send(self, request: SendRequest) -> SendReceipt:
        if type(request) is not SendRequest:
            raise SendContractError("INVALID_FIXTURE_REQUEST")
        if request.pin != self._pin:
            return SendReceipt(request.pin, SendStatus.NOT_SENT)
        if self._used:
            # In-memory one-shot only; durable recovery is a later stage.
            return SendReceipt(request.pin, SendStatus.UNKNOWN_SEND)
        self._used = True
        status = SendStatus.NOT_SENT
        try:
            if self._page.url != self._url:
                return SendReceipt(request.pin, status)
            composer = self._page.locator(_COMPOSER)
            if (composer.count() != 1 or not composer.is_visible()
                    or not composer.is_editable()
                    or composer.input_value(timeout=1500) != ""):
                return SendReceipt(request.pin, status)
            # Refuse every existing draft, even whitespace-only drafts.
            if self._page.url != self._url:
                return SendReceipt(request.pin, status)
            composer.fill(request.body, timeout=1500)
            if (self._page.url != self._url or composer.count() != 1
                    or composer.input_value(timeout=1500) != request.body):
                return SendReceipt(request.pin, status)
            send = self._page.locator(_SEND)
            if (send.count() != 1 or not send.is_visible()
                    or not send.is_enabled() or self._page.url != self._url):
                return SendReceipt(request.pin, status)
            # A click exception may occur after the effect. Never retry it.
            status = SendStatus.UNKNOWN_SEND
            send.click(timeout=1500)
            status = SendStatus.SUBMITTED
        except Exception:
            # No fallback, no response read, no clearing the composer's draft.
            pass
        return SendReceipt(request.pin, status)
