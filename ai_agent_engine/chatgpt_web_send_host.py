"""Stage 2.8: host composition for a scoped send-only offline round trip.

The caller supplies the existing writer-backed bus/registry, trusted logical
principals and an authorized port factory. No live browser driver, credentials,
HTTP authentication, polling loop or legacy response reader is implemented.
"""
from dataclasses import dataclass
import json
import re

from .agent_message_bus import MessagePrincipal
from .agent_message_mcp import register_message_tools
from .chatgpt_web_send_only import SendRequest, validate_send_receipt
from .chatgpt_web_send_routing import SendRouteResolver
from .chatgpt_web_send_journal import SendJournal
from .chatgpt_web_return_delivery import ReturnDelivery

_MSG = re.compile(r'msg_[0-9a-f]{32}\Z')


class SendHostHold(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class HostTaskState:
    message_id: str
    state: str


class _EnvelopePort:
    def __init__(self, host):
        self.host = host

    def send(self, request):
        p = request.pin
        host = self.host
        with host._lock:
            current = host.resolver.resolve(p.message_id, attempt_sha256=p.attempt_sha256)
            if current.request != request:
                raise SendHostHold('SEND_ROUTE_CHANGED')
            row = host._row(p.message_id)
            host._check_peers(row[0], row[1])
            if row[1] != p.recipient_id or row[3] != p.correlation_id:
                raise SendHostHold('SEND_SCOPE_MISMATCH')
            if row[2] not in ('task', 'question', 'result', 'error'):
                raise SendHostHold('UNSUPPORTED_MESSAGE_KIND')
            envelope = dict(protocol='aie-send-only-v1', message_id=p.message_id,
                correlation_id=p.correlation_id, sender_id=row[0], recipient_id=row[1],
                kind=row[2], in_reply_to=row[4], body=request.body, body_in_mcp=False)
            body = json.dumps(envelope, ensure_ascii=False, separators=(',', ':'))
            if len(body) > 8192:
                envelope.update(body=None, body_in_mcp=True)
                body = json.dumps(envelope, ensure_ascii=False, separators=(',', ':'))
            outgoing = SendRequest(p, body)
        # Only a trusted factory may select the actual transport and route.
        port = host._factory(current)
        return validate_send_receipt(outgoing, port.send(outgoing))


class SendOnlyHost:
    def __init__(self, bus, routes, principals: dict, port_factory):
        self.resolver = SendRouteResolver(bus, routes)
        if (type(principals) is not dict or not principals or not callable(port_factory)
                or any(type(p) is not MessagePrincipal or key != p.agent_id
                       or p.owner_id != bus.owner_id or p.project_id != bus.project_id
                       or key not in routes._allowed or not p.allowed_peers <= principals.keys()
                       for key, p in principals.items())):
            raise SendHostHold('TRUSTED_AGENT_MAP_REQUIRED')
        self._principals = dict(principals)
        self._factory = port_factory
        self._bus, self._db, self._lock = bus, bus._db, bus._lock
        self._scope = (bus.owner_id, bus.project_id)
        self.journal = SendJournal(self.resolver)
        self.returns = ReturnDelivery(self.resolver, self.journal)
        self._port = _EnvelopePort(self)

    def bind_tools(self, server, principal: MessagePrincipal):
        """Register tools for a principal already authenticated by the host."""
        if (type(principal) is not MessagePrincipal
                or self._principals.get(principal.agent_id) != principal):
            raise SendHostHold('UNTRUSTED_AGENT_BINDING')
        register_message_tools(server, self._bus, {principal.agent_id: principal},
                               bound_agent_id=principal.agent_id)

    def _row(self, message_id):
        if type(message_id) is not str or not _MSG.fullmatch(message_id):
            raise SendHostHold('INVALID_MESSAGE_ID')
        row = self._db.execute('''SELECT sender_id,recipient_id,kind,correlation_id,in_reply_to
            FROM ae_agent_messages WHERE owner_id=? AND project_id=? AND message_id=?''',
            (*self._scope, message_id)).fetchone()
        if row is None:
            raise SendHostHold('MESSAGE_NOT_FOUND')
        return row

    def _check_peers(self, sender, recipient):
        source, dest = self._principals.get(sender), self._principals.get(recipient)
        if (source is None or dest is None or recipient not in source.allowed_peers
                or sender not in dest.allowed_peers):
            raise SendHostHold('AGENT_PAIR_DENIED')

    def deliver_task(self, message_id: str, *, attempt_sha256: str) -> HostTaskState:
        with self._lock:
            row = self._row(message_id)
            self._check_peers(row[0], row[1])
            if row[2] not in ('task', 'question'):
                raise SendHostHold('NOT_A_TASK')
            previous = self.journal.entry(message_id)
            if previous is not None:
                return HostTaskState(message_id, previous.status)
            delivery = self.resolver.resolve(message_id, attempt_sha256=attempt_sha256)
            self.journal.claim(delivery)
        from .chatgpt_web_send_only import SendReceipt, SendStatus
        try:
            receipt = self._port.send(delivery.request)
        except Exception:
            receipt = SendReceipt(delivery.request.pin, SendStatus.UNKNOWN_SEND)
        self.journal.record(delivery, receipt)
        return HostTaskState(message_id, receipt.status.value)

    def deliver_result(self, task_id: str, *, attempt_sha256: str):
        with self._lock:
            row = self._row(task_id)
            self._check_peers(row[0], row[1])
        return self.returns.deliver(task_id, attempt_sha256=attempt_sha256, port=self._port)
