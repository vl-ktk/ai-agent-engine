"""Stage 2.4: durable one-attempt send fence on the existing SQLite writer.

No live driver, automatic retry, recipient ACK or new database connection.
The host must exclude concurrent legacy dispatch and reverify the live route.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
import sqlite3

from .chatgpt_web_send_only import SendReceipt, SendStatus, validate_send_receipt
from .chatgpt_web_send_routing import ResolvedSend, SendRouteResolver

_MSG = re.compile(r'msg_[0-9a-f]{32}\Z')


class SendJournalHold(RuntimeError):
    """Fixed diagnostic without message bodies or private URLs."""


@dataclass(frozen=True, slots=True)
class JournalEntry:
    message_id: str
    recipient_id: str
    attempt_sha256: str
    route_revision: int
    fingerprint: str
    status: str


def fingerprint(resolved):
    import json
    p = resolved.request.pin
    data = [p.owner_id, p.project_id, resolved.sender_id, p.recipient_id,
            p.conversation_id, p.route_revision, p.message_id, p.correlation_id,
            p.attempt_sha256, resolved.direct_url, resolved.chatgpt_project_id,
            resolved.request.body]
    return sha256(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


class SendJournal:
    def __init__(self, resolver: SendRouteResolver):
        if type(resolver) is not SendRouteResolver:
            raise SendJournalHold('TRUSTED_RESOLVER_REQUIRED')
        self._resolver = resolver
        self._db, self._lock = resolver._db, resolver._lock
        self._scope = (resolver._bus.owner_id, resolver._bus.project_id)
        with self._lock:
            self._ready()
            with self._db:
                self._db.execute('''CREATE TABLE IF NOT EXISTS ae_send_only_journal (
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                    message_id TEXT NOT NULL, recipient_id TEXT NOT NULL,
                    attempt_sha256 TEXT NOT NULL, route_revision INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
                    ('UNKNOWN_SEND','SUBMITTED','NOT_SENT')),
                    PRIMARY KEY(owner_id,project_id,message_id),
                    UNIQUE(owner_id,project_id,attempt_sha256))''')
                self._db.execute("""CREATE TABLE IF NOT EXISTS ae_send_only_retry_history (
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                    message_id TEXT NOT NULL, attempt_sha256 TEXT NOT NULL,
                    recipient_id TEXT NOT NULL, route_revision INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL,
                    PRIMARY KEY(owner_id,project_id,message_id),
                    UNIQUE(owner_id,project_id,attempt_sha256))""")

    def _ready(self):
        # Never commit a caller's transaction or use a non-durable memory DB.
        if self._db.in_transaction:
            raise SendJournalHold('WRITER_TRANSACTION_ACTIVE')
        path = next((r[2] for r in self._db.execute('PRAGMA database_list') if r[1] == 'main'), '')
        if (not path or self._db.execute('PRAGMA synchronous').fetchone()[0] < 2
                or self._db.execute('PRAGMA journal_mode').fetchone()[0] not in ('delete','truncate','persist','wal')):
            raise SendJournalHold('DURABLE_WRITER_REQUIRED')

    def _legacy_fence(self, message_id, recipient_id):
        tables = {r[0] for r in self._db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'ae_web18_mail_dispatch' in tables:
            cols = {r[1] for r in self._db.execute('PRAGMA table_info(ae_web18_mail_dispatch)')}
            if not {'owner_id','project_id','message_id','destination'} <= cols:
                raise SendJournalHold('LEGACY_SCHEMA_UNKNOWN')
            unsettled = ' AND reply_message_id IS NULL' if 'reply_message_id' in cols else ''
            if self._db.execute('''SELECT 1 FROM ae_web18_mail_dispatch
                    WHERE owner_id=? AND project_id=? AND
                    (message_id=? OR (destination=?''' + unsettled + ')) LIMIT 1',
                    (*self._scope, message_id, recipient_id)).fetchone():
                raise SendJournalHold('LEGACY_DELIVERY_EXISTS')
        if 'ae_web18_mail_responses' in tables:
            cols = {r[1] for r in self._db.execute('PRAGMA table_info(ae_web18_mail_responses)')}
            if not {'owner_id','project_id','message_id'} <= cols:
                raise SendJournalHold('LEGACY_SCHEMA_UNKNOWN')
            if self._db.execute('''SELECT 1 FROM ae_web18_mail_responses
                    WHERE owner_id=? AND project_id=? AND message_id=?''',
                    (*self._scope, message_id)).fetchone():
                raise SendJournalHold('LEGACY_DELIVERY_EXISTS')

    def entry(self, message_id):
        if type(message_id) is not str or not _MSG.fullmatch(message_id):
            raise SendJournalHold('INVALID_MESSAGE_ID')
        with self._lock:
            row = self._db.execute('''SELECT message_id,recipient_id,attempt_sha256,
                route_revision,fingerprint,status FROM ae_send_only_journal
                WHERE owner_id=? AND project_id=? AND message_id=?''',
                (*self._scope, message_id)).fetchone()
        return JournalEntry(*row) if row else None

    def claim(self, resolved: ResolvedSend):
        """Persist UNKNOWN_SEND before any possible external effect; one shot."""
        with self._lock:
            self._ready()
            current = self._resolver.revalidate(resolved)
            p = current.request.pin
            self._legacy_fence(p.message_id, p.recipient_id)
            self._unused_attempt(p.attempt_sha256)
            try:
                with self._db:
                    self._db.execute('''INSERT INTO ae_send_only_journal VALUES
                        (?,?,?,?,?,?,?,'UNKNOWN_SEND')''',
                        (*self._scope,p.message_id,p.recipient_id,p.attempt_sha256,
                         p.route_revision,fingerprint(current)))
            except sqlite3.IntegrityError:
                raise SendJournalHold('ATTEMPT_ALREADY_FENCED') from None
            return self.entry(p.message_id)

    def _unused_attempt(self, attempt):
        if self._db.execute("""SELECT 1 FROM ae_send_only_retry_history
            WHERE owner_id=? AND project_id=? AND attempt_sha256=?""",
            (*self._scope, attempt)).fetchone():
            raise SendJournalHold('ATTEMPT_ALREADY_FENCED')

    def retry_available(self, message_id):
        with self._lock:
            entry = self.entry(message_id)
            return (entry is not None and entry.status == 'NOT_SENT'
                    and not self._db.execute("""SELECT 1 FROM ae_send_only_retry_history
                        WHERE owner_id=? AND project_id=? AND message_id=?""",
                        (*self._scope,message_id)).fetchone())

    def reclaim_not_sent(self, resolved: ResolvedSend):
        """One bounded retry of a recorded no-effect outcome; preserve the old fence."""
        with self._lock:
            self._ready()
            current = self._resolver.revalidate(resolved)
            p = current.request.pin
            old = self.entry(p.message_id)
            if not self.retry_available(p.message_id):
                raise SendJournalHold('RETRY_NOT_AVAILABLE')
            if p.attempt_sha256 == old.attempt_sha256:
                raise SendJournalHold('ATTEMPT_ALREADY_FENCED')
            self._legacy_fence(p.message_id,p.recipient_id)
            self._unused_attempt(p.attempt_sha256)
            try:
                with self._db:
                    self._db.execute("""INSERT INTO ae_send_only_retry_history VALUES
                        (?,?,?,?,?,?,?)""", (*self._scope,old.message_id,old.attempt_sha256,
                        old.recipient_id,old.route_revision,old.fingerprint))
                    changed = self._db.execute("""UPDATE ae_send_only_journal SET
                        recipient_id=?,attempt_sha256=?,route_revision=?,fingerprint=?,status='UNKNOWN_SEND'
                        WHERE owner_id=? AND project_id=? AND message_id=? AND status='NOT_SENT'
                          AND attempt_sha256=?""", (p.recipient_id,p.attempt_sha256,p.route_revision,
                        fingerprint(current),*self._scope,p.message_id,old.attempt_sha256)).rowcount
                    if changed != 1:
                        raise SendJournalHold('OUTCOME_CHANGED')
            except sqlite3.IntegrityError:
                raise SendJournalHold('ATTEMPT_ALREADY_FENCED') from None
            return self.entry(p.message_id)

    def record(self, resolved: ResolvedSend, receipt: SendReceipt):
        """Set technical outcome only; never ACK or erase the attempt fence."""
        if type(resolved) is not ResolvedSend:
            raise SendJournalHold('INVALID_RESOLVED_SEND')
        receipt = validate_send_receipt(resolved.request, receipt)
        p = receipt.pin
        if (p.owner_id,p.project_id) != self._scope:
            raise SendJournalHold('RECEIPT_SCOPE_MISMATCH')
        with self._lock:
            self._ready()
            old = self.entry(p.message_id)
            if (old is None or old.attempt_sha256 != p.attempt_sha256
                    or old.fingerprint != fingerprint(resolved)):
                raise SendJournalHold('RECEIPT_ATTEMPT_MISMATCH')
            if old.status == receipt.status.value:
                return old
            if old.status != 'UNKNOWN_SEND':
                raise SendJournalHold('OUTCOME_ALREADY_RECORDED')
            with self._db:
                changed = self._db.execute('''UPDATE ae_send_only_journal SET status=?
                    WHERE owner_id=? AND project_id=? AND message_id=?
                    AND fingerprint=? AND status='UNKNOWN_SEND' ''',
                    (receipt.status.value,*self._scope,p.message_id,old.fingerprint)).rowcount
                if changed != 1:
                    raise SendJournalHold('OUTCOME_CHANGED')
            return self.entry(p.message_id)

    def send_once(self, resolved: ResolvedSend, port):
        """Offline-testable composition; caller supplies an authorized port.

        If a process dies after claim, the committed fence survives. Even a
        NOT_SENT outcome cannot be retried through this method in stage 2.4.
        """
        self.claim(resolved)
        try:
            receipt = validate_send_receipt(resolved.request, port.send(resolved.request))
        except Exception:
            receipt = SendReceipt(resolved.request.pin, SendStatus.UNKNOWN_SEND)
        self.record(resolved, receipt)
        return receipt
