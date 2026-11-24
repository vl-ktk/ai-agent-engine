"""Stage 2.3: read-only, scoped mailbox-to-chat route resolution.

Uses the existing single writer and registered routes. No browser, claim,
ACK, retry, new database, or authorization grant is created here. The caller
must revalidate under the writer lock when creating its durable send intent.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from .agent_message_bus import AgentMessageBus
from .chatgpt_web_routes import (
    ChatGPTProjectRouteRegistry, ChatRouteHold, _chat_id, _direct_chat_url,
)
from .chatgpt_web_send_only import SendContractError, SendPin, SendRequest

_MSG = re.compile(r"msg_[0-9a-f]{32}\Z")
_ATTEMPT = re.compile(r"[0-9a-f]{64}\Z")


class SendRoutingHold(RuntimeError):
    """Sanitized routing refusal, without message text or private URLs."""


@dataclass(frozen=True, slots=True)
class ResolvedSend:
    sender_id: str
    request: SendRequest
    direct_url: str = field(repr=False)
    chatgpt_project_id: str


class SendRouteResolver:
    """Resolve any registered sender/recipient in the trusted mailbox scope."""

    def __init__(self, bus: AgentMessageBus, routes: ChatGPTProjectRouteRegistry):
        if (type(bus) is not AgentMessageBus
                or type(routes) is not ChatGPTProjectRouteRegistry
                or bus._db is not routes._db or bus._lock is not routes._lock
                or bus.owner_id != routes.owner_id
                or bus.project_id != routes.project_id):
            raise SendRoutingHold("TRUSTED_SINGLE_WRITER_REQUIRED")
        self._bus, self._routes = bus, routes
        self._db, self._lock = bus._db, bus._lock

    def _route(self, agent_id):
        try:
            route = self._routes.active(agent_id=agent_id)
            if (route.owner_id != self._bus.owner_id
                    or route.project_id != self._bus.project_id
                    or route.agent_id != agent_id
                    or route.chatgpt_project_id != self._routes.chatgpt_project_id
                    or type(route.revision) is not int or route.revision < 1):
                raise ChatRouteHold("ROUTE_SCOPE_MISMATCH")
            _chat_id(route.conversation_id)
            _direct_chat_url(route.direct_url, route.conversation_id,
                             route.chatgpt_project_id)
            return route
        except ChatRouteHold:
            raise SendRoutingHold("AGENT_ROUTE_UNAVAILABLE") from None

    def resolve(self, message_id: str, *, attempt_sha256: str) -> ResolvedSend:
        """Read pending message and both current routes from the same writer.

        The recipient comes from the stored message, never from model text or
        an arbitrary caller-supplied URL. This snapshot does not reserve Send.
        """
        if (type(message_id) is not str or not _MSG.fullmatch(message_id)
                or type(attempt_sha256) is not str
                or not _ATTEMPT.fullmatch(attempt_sha256)):
            raise SendRoutingHold("INVALID_ROUTING_REQUEST")
        with self._lock:
            row = self._db.execute(
                """SELECT sender_id,recipient_id,body,correlation_id,expires_at,acked_at
                   FROM ae_agent_messages
                   WHERE owner_id=? AND project_id=? AND message_id=?""",
                (self._bus.owner_id, self._bus.project_id, message_id),
            ).fetchone()
            if (row is None or row[0] == row[1] or row[5] is not None
                    or row[4] <= self._bus._clock()):
                raise SendRoutingHold("MESSAGE_NOT_DELIVERABLE")
            sender, recipient, body, correlation, _, _ = row
            source_route = self._route(sender)
            destination = self._route(recipient)
            if source_route.conversation_id == destination.conversation_id:
                raise SendRoutingHold("SAME_CONVERSATION")
            try:
                pin = SendPin(self._bus.owner_id, self._bus.project_id, recipient,
                              destination.conversation_id, destination.revision,
                              message_id, correlation, attempt_sha256)
                request = SendRequest(pin, body)
            except SendContractError:
                raise SendRoutingHold("INVALID_STORED_MESSAGE") from None
            return ResolvedSend(sender, request, destination.direct_url,
                                destination.chatgpt_project_id)

    def revalidate(self, resolved: ResolvedSend) -> ResolvedSend:
        """Reject stale route, changed body or expired/acknowledged message."""
        if (type(resolved) is not ResolvedSend
                or type(resolved.request) is not SendRequest):
            raise SendRoutingHold("INVALID_RESOLVED_SEND")
        pin = resolved.request.pin
        current = self.resolve(pin.message_id, attempt_sha256=pin.attempt_sha256)
        if current != resolved:
            raise SendRoutingHold("ROUTE_OR_MESSAGE_CHANGED")
        return current
