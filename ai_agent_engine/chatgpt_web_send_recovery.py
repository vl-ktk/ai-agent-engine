"""Stage 2.9: bounded restart recovery of explicitly enrolled send-only tasks.

Trusted host only; no live driver or background service. Enrollment prevents
accidental adoption of old mailbox entries. Recovery calls are repeatable;
only a recorded NOT_SENT permits one fresh attempt, never UNKNOWN_SEND.
"""
from dataclasses import dataclass
from uuid import uuid4

from .chatgpt_web_send_host import SendOnlyHost, SendHostHold
from .chatgpt_web_send_journal import SendJournalHold
from .chatgpt_web_send_routing import SendRoutingHold
from .chatgpt_web_return_delivery import ReturnDeliveryHold
from .chatgpt_web_send_only import SendReceipt, SendStatus, validate_send_receipt
from hashlib import sha256


@dataclass(frozen=True, slots=True)
class RecoveryState:
    task_id: str
    state: str
    result_id: str | None = None


class SendRecovery:
    def __init__(self, host: SendOnlyHost):
        if type(host) is not SendOnlyHost:
            raise SendHostHold('TRUSTED_HOST_REQUIRED')
        self.host = host
        self._db, self._lock, self._scope = host._db, host._lock, host._scope
        with self._lock:
            host.journal._ready()
            with self._db:
                self._db.execute("""CREATE TABLE IF NOT EXISTS ae_send_only_recovery (
                    serial INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
                    UNIQUE(owner_id,project_id,task_id))""")

    def enroll(self, task_id):
        """Persist a host-selected task before its first send; no browser effects."""
        with self._lock:
            self.host.journal._ready()
            row = self.host._row(task_id)
            self.host._check_peers(row[0],row[1])
            if row[2] not in ('task','question'):
                raise SendHostHold('NOT_A_TASK')
            self.host.journal._legacy_fence(task_id,row[1])
            with self._db:
                self._db.execute("""INSERT OR IGNORE INTO ae_send_only_recovery
                    (owner_id,project_id,task_id) VALUES (?,?,?)""", (*self._scope,task_id))

    def _attempt(self):
        return sha256(uuid4().bytes).hexdigest()

    def _message(self, mid):
        row = self._db.execute("""SELECT acked_at,expires_at FROM ae_agent_messages
            WHERE owner_id=? AND project_id=? AND message_id=?""", (*self._scope,mid)).fetchone()
        if row is None:
            raise SendHostHold('MESSAGE_NOT_FOUND')
        return row

    def _retry(self, mid):
        # Caller holds writer lock; release it before the actual port call.
        resolved = self.host.resolver.resolve(mid,attempt_sha256=self._attempt())
        self.host.journal.reclaim_not_sent(resolved)
        return resolved

    def _effect(self, resolved):
        try:
            receipt = validate_send_receipt(resolved.request,self.host._port.send(resolved.request))
        except Exception:
            receipt = SendReceipt(resolved.request.pin,SendStatus.UNKNOWN_SEND)
        self.host.journal.record(resolved,receipt)
        return receipt.status.value

    def resume(self, task_id):
        """Advance one enrolled task by at most one external operation."""
        h = self.host
        with self._lock:
            if not self._db.execute("""SELECT 1 FROM ae_send_only_recovery
                WHERE owner_id=? AND project_id=? AND task_id=?""",(*self._scope,task_id)).fetchone():
                raise SendHostHold('TASK_NOT_ENROLLED')
            row = h._row(task_id)
            h._check_peers(row[0],row[1])
            acked,expires = self._message(task_id)
            intent = h.journal.entry(task_id)
            retry = None
            action = None
            result_id = None
            if intent is None:
                if acked is not None:
                    return RecoveryState(task_id,'ACK_WITHOUT_INTENT')
                if expires <= h._bus._clock():
                    return RecoveryState(task_id,'EXPIRED')
                action = 'task'
            elif intent.status == 'NOT_SENT':
                if acked is not None:
                    return RecoveryState(task_id,'ACK_WITHOUT_SEND')
                if expires <= h._bus._clock():
                    return RecoveryState(task_id,'EXPIRED')
                if not h.journal.retry_available(task_id):
                    return RecoveryState(task_id,'RETRY_EXHAUSTED')
                retry = self._retry(task_id)
            elif acked is None:
                state = ('UNKNOWN_SEND' if intent.status == 'UNKNOWN_SEND' else
                         'ACK_TIMEOUT' if expires <= h._bus._clock() else 'AWAITING_ACK')
                return RecoveryState(task_id,state)
            else:
                returned = h.returns.status(task_id)
                result_id = returned.result_id
                if returned.state == 'READY':
                    action = 'result'
                elif returned.state == 'NOT_SENT':
                    _, result_expires = self._message(result_id)
                    if result_expires <= h._bus._clock():
                        return RecoveryState(task_id,'EXPIRED',result_id)
                    if not h.journal.retry_available(result_id):
                        return RecoveryState(task_id,'RETRY_EXHAUSTED',result_id)
                    retry = self._retry(result_id)
                else:
                    state = returned.state
                    if state == 'AWAITING_ACK' and self._message(result_id)[1] <= h._bus._clock():
                        state = 'ACK_TIMEOUT'
                    if state == 'WAITING_RESULT' and expires <= h._bus._clock():
                        state = 'RESULT_TIMEOUT'
                    return RecoveryState(task_id,state,result_id)
        if retry is not None:
            status = self._effect(retry)
            if result_id:
                return RecoveryState(task_id,h.returns.status(task_id).state,result_id)
            return RecoveryState(task_id,status)
        if action == 'task':
            return RecoveryState(task_id,h.deliver_task(task_id,attempt_sha256=self._attempt()).state)
        result = h.deliver_result(task_id,attempt_sha256=self._attempt())
        return RecoveryState(task_id,result.state,result.result_id)

    def tick(self, *, after_serial=0, limit=50):
        """Bounded keyset scan, no sleeping/daemon. Caller repeats pages as needed.

        Per-task hold does not block independent enrolled work. Cursor 0 starts
        a fresh pass; waiting and completed records remain durable.
        """
        if (type(after_serial) is not int or after_serial < 0
                or type(limit) is not int or not 1 <= limit <= 100):
            raise SendHostHold('INVALID_RECOVERY_PAGE')
        with self._lock:
            rows = self._db.execute("""SELECT serial,task_id FROM ae_send_only_recovery
                WHERE owner_id=? AND project_id=? AND serial>? ORDER BY serial LIMIT ?""",
                (*self._scope,after_serial,limit)).fetchall()
        results = []
        for serial,task_id in rows:
            try:
                results.append(self.resume(task_id))
            except (SendHostHold,SendJournalHold,SendRoutingHold,ReturnDeliveryHold):
                results.append(RecoveryState(task_id,'HOLD'))
        return (rows[-1][0] if len(rows) == limit else 0,tuple(results))
