"""Stage 2.7: deliver the existing terminal callback, once, and observe ACK.

Trusted host only. No new mailbox messages, browser reads, provider ACK or
live port. The host supplies the recipient's authorized send-only port.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from .chatgpt_web_send_journal import SendJournal
from .chatgpt_web_send_routing import SendRouteResolver

_MSG = re.compile(r'msg_[0-9a-f]{32}\Z')


class ReturnDeliveryHold(RuntimeError):
    """Sanitized refusal without message content or private route URLs."""


@dataclass(frozen=True, slots=True)
class ReturnState:
    task_id: str
    result_id: str | None
    correlation_id: str
    state: str


class ReturnDelivery:
    def __init__(self, resolver: SendRouteResolver, journal: SendJournal):
        if (type(resolver) is not SendRouteResolver or type(journal) is not SendJournal
                or journal._resolver is not resolver):
            raise ReturnDeliveryHold('TRUSTED_SINGLE_WRITER_REQUIRED')
        self._resolver, self._journal = resolver, journal
        self._db, self._lock = resolver._db, resolver._lock
        self._bus = resolver._bus
        self._scope = (self._bus.owner_id, self._bus.project_id)

    def status(self, task_id: str) -> ReturnState:
        if type(task_id) is not str or not _MSG.fullmatch(task_id):
            raise ReturnDeliveryHold('INVALID_TASK_ID')
        with self._lock:
            parent = self._db.execute('''SELECT sender_id,recipient_id,kind,correlation_id,acked_at
                FROM ae_agent_messages WHERE owner_id=? AND project_id=? AND message_id=?''',
                (*self._scope,task_id)).fetchone()
            intent = self._journal.entry(task_id)
            if (parent is None or parent[2] not in ('task','question') or intent is None
                    or intent.recipient_id != parent[1]
                    or intent.status not in ('UNKNOWN_SEND','SUBMITTED')):
                raise ReturnDeliveryHold('TASK_NOT_ELIGIBLE')
            rows = self._db.execute('''SELECT message_id,sender_id,recipient_id,kind,body,
                correlation_id,payload_sha256,created_at,expires_at,acked_at
                FROM ae_agent_messages WHERE owner_id=? AND project_id=? AND in_reply_to=?
                AND kind IN ('result','error')''', (*self._scope,task_id)).fetchall()
            if not rows:
                return ReturnState(task_id,None,parent[3],'WAITING_RESULT')
            if len(rows) != 1 or parent[4] is None:
                raise ReturnDeliveryHold('RESULT_EVIDENCE_MISMATCH')
            mid,sender,recipient,kind,body,corr,digest,created,expires,acked = rows[0]
            if (sender,recipient,corr) != (parent[1],parent[0],parent[3]):
                raise ReturnDeliveryHold('RESULT_EVIDENCE_MISMATCH')
            # Verify the correlated callback digest, not a preexisting legacy reply.
            ttl = round(expires-created)
            if not 60 <= ttl <= 86400 or abs(expires-created-ttl) > 0.001:
                raise ReturnDeliveryHold('RESULT_EVIDENCE_MISMATCH')
            signature = self._bus._payload_sha(sender,recipient,kind,body,task_id,ttl)
            if sha256((signature+':'+corr).encode('ascii')).hexdigest() != digest:
                raise ReturnDeliveryHold('RESULT_EVIDENCE_MISMATCH')
            entry = self._journal.entry(mid)
            if entry is not None and entry.recipient_id != recipient:
                raise ReturnDeliveryHold('RESULT_EVIDENCE_MISMATCH')
            if acked is not None:
                if entry is None or entry.status not in ('UNKNOWN_SEND','SUBMITTED'):
                    raise ReturnDeliveryHold('FINAL_ACK_WITHOUT_SEND')
                state = 'COMPLETE'
            elif entry is not None:
                state = 'AWAITING_ACK' if entry.status == 'SUBMITTED' else entry.status
            elif expires <= self._bus._clock():
                state = 'EXPIRED'
            else:
                state = 'READY'
            return ReturnState(task_id,mid,corr,state)

    def deliver(self, task_id: str, *, attempt_sha256: str, port) -> ReturnState:
        """Deliver only the existing result row; never create a reply to an ACK.

        Repeated calls return the durable state without calling the port.
        UNKNOWN_SEND and NOT_SENT are fenced until the recovery stage.
        """
        with self._lock:
            state = self.status(task_id)
            if state.state != 'READY':
                return state
            delivery = self._resolver.resolve(state.result_id,attempt_sha256=attempt_sha256)
            # Lock covers validation/claim; the external operation is outside it.
            self._journal.claim(delivery)
        from .chatgpt_web_send_only import SendReceipt, SendStatus, validate_send_receipt
        try:
            receipt = validate_send_receipt(delivery.request,port.send(delivery.request))
        except Exception:
            receipt = SendReceipt(delivery.request.pin,SendStatus.UNKNOWN_SEND)
        self._journal.record(delivery,receipt)
        return self.status(task_id)
