"""WEB-18 / 7.11: trusted, single-writer MessageBus -> Project chat send gate.

The existing owner TaskInbox SQLite connection and lock are injected via the
already initialized AgentMessageBus and ChatGPTProjectRouteRegistry. This
module prepares exactly one gpt1 -> gpt2 private mailbox message, pins its
registered gpt2 ChatGPT Project route, and commits UNKNOWN_SEND before a
future caller could click Send. It NEVER navigates/clicks/reads ChatGPT, claims
a model answer or ACKs the mailbox. A candidate and a correlated mailbox
result are NOT provider confirmation. Settlement only closes the local
mailbox delivery after an explicit recipient ACK and a matching result.
No independent DB connection, public MCP endpoint or new browser profile.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import re
import sqlite3
import time
from typing import Callable

from .agent_message_bus import AgentMessageBus
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold


_MESSAGE_ID = re.compile(r"msg_[0-9a-f]{32}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_SOURCE = "gpt1"
_DESTINATION = "gpt2"


class Web18MailDispatchHold(RuntimeError):
    """Fixed response without leaking private message text or chat URL."""


@dataclass(frozen=True, slots=True)
class PendingProjectTurn:
    message_id: str
    destination: str
    route_revision: int
    conversation_sha256: str
    body_sha256: str
    body: str = field(repr=False)
    direct_url: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class ProjectTurnReceipt:
    message_id: str
    destination: str
    route_revision: int
    state: str
    conversation_sha256: str
    body_sha256: str
    attempt_sha256: str | None
    candidate_sha256: str | None
    reply_message_id: str | None = None
    provider_ack: bool = False


class ChatGPTProjectMailDispatch:
    """Durably fence one owner-approved, pinned logical GPT-to-GPT delivery.

    Prepare is intentionally NON-idempotent: once a private message has been
    prepared, a second prepare is HOLD even if no browser click is recorded.
    Before any actual click, the host must durably call mark_send_unknown;
    a restart, exception or uncertain browser response must never re-send.

    The registered destination MUST be gpt2. A prepared, not-yet-sent
    ticket can be recovered without issuing a new prepare. Once send intent
    is durable, recovery is reconciliation only. The local lane is released
    only after a matching, explicitly acknowledged mailbox result.
    """

    def __init__(self, bus: AgentMessageBus,
                 routes: ChatGPTProjectRouteRegistry, *,
                 clock: Callable[[], float] = time.time) -> None:
        if (type(bus) is not AgentMessageBus
                or type(routes) is not ChatGPTProjectRouteRegistry
                or bus._db is not routes._db
                or bus._lock is not routes._lock
                or bus.owner_id != routes.owner_id
                or bus.project_id != routes.project_id
                or not callable(clock)):
            raise Web18MailDispatchHold("TRUSTED_SINGLE_WRITER_REQUIRED")
        self._db = bus._db
        self._lock = bus._lock
        self._bus = bus
        self._routes = routes
        self._clock = clock
        with self._lock:
            # SAVEPOINT also makes the additive schema/index upgrade atomic.
            self._db.execute("SAVEPOINT ae_web18_completion_schema")
            try:
                self._db.execute("""CREATE TABLE IF NOT EXISTS ae_web18_mail_dispatch (
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    destination TEXT NOT NULL CHECK(destination='gpt2'),
                    route_revision INTEGER NOT NULL CHECK(route_revision >= 1),
                    conversation_sha256 TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN
                        ('PREPARED','UNKNOWN_SEND','CANDIDATE','HOLD')),
                    attempt_sha256 TEXT,
                    candidate_sha256 TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    send_started_at REAL,
                    settled_reply_id TEXT,
                    PRIMARY KEY(owner_id,project_id,message_id)
                )""")
                columns = {row[1] for row in self._db.execute(
                    "PRAGMA table_info(ae_web18_mail_dispatch)")}
                if "send_started_at" not in columns:
                    self._db.execute("ALTER TABLE ae_web18_mail_dispatch "
                                     "ADD COLUMN send_started_at REAL")
                if "settled_reply_id" not in columns:
                    self._db.execute("ALTER TABLE ae_web18_mail_dispatch "
                                     "ADD COLUMN settled_reply_id TEXT")
                self._db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS
                    ae_web18_one_unsettled_per_destination_v2
                    ON ae_web18_mail_dispatch(owner_id,project_id,destination)
                    WHERE settled_reply_id IS NULL""")
                self._db.execute("DROP INDEX IF EXISTS "
                                 "ae_web18_one_unsettled_per_destination")
                self._db.execute("RELEASE ae_web18_completion_schema")
            except BaseException:
                self._db.execute("ROLLBACK TO ae_web18_completion_schema")
                self._db.execute("RELEASE ae_web18_completion_schema")
                raise

    def prepare(self, message_id: str) -> PendingProjectTurn:
        """Pin one fresh gpt1->gpt2 mailbox message to a trusted gpt2 route.

        Does not read page text, execute the mailbox's instruction or mark
        message ACK. Returns raw body/URL only to trusted host memory; they
        are hidden from object representation, receipts and audit.
        """
        if type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id):
            raise Web18MailDispatchHold("INVALID_MESSAGE_ID")
        with self._lock:
            with self._db:
                entry = self._db.execute(
                    """SELECT sender_id,recipient_id,kind,body,expires_at,acked_at
                       FROM ae_agent_messages
                       WHERE owner_id=? AND project_id=? AND message_id=?""",
                    (self._bus.owner_id, self._bus.project_id,
                     message_id)).fetchone()
                if (entry is None or entry[0] != _SOURCE
                        or entry[1] != _DESTINATION
                        or entry[2] not in ("task", "question", "notice")
                        or type(entry[3]) is not str
                        or not 1 <= len(entry[3]) <= 8192
                        or not isinstance(entry[4], (float, int))
                        or entry[4] <= self._clock()
                        or entry[5] is not None):
                    raise Web18MailDispatchHold("MESSAGE_NOT_DELIVERABLE")
                try:
                    route = self._routes.active(agent_id=_DESTINATION)
                except ChatRouteHold:
                    raise Web18MailDispatchHold(
                        "DESTINATION_CHAT_NOT_REGISTERED") from None
                if (route.owner_id != self._bus.owner_id
                        or route.project_id != self._bus.project_id
                        or route.agent_id != _DESTINATION
                        or route.chatgpt_project_id !=
                            self._routes.chatgpt_project_id):
                    raise Web18MailDispatchHold("DESTINATION_SCOPE_HOLD")
                body_sha = sha256(entry[3].encode("utf-8")).hexdigest()
                conversation_sha = sha256(
                    route.conversation_id.encode("ascii")).hexdigest()
                now = self._clock()
                try:
                    self._db.execute(
                        """INSERT INTO ae_web18_mail_dispatch (
                            owner_id,project_id,message_id,destination,
                            route_revision,conversation_sha256,body_sha256,state,
                            attempt_sha256,candidate_sha256,created_at,updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (self._bus.owner_id, self._bus.project_id, message_id,
                         _DESTINATION, route.revision, conversation_sha,
                         body_sha, "PREPARED", None, None, now, now))
                except sqlite3.IntegrityError:
                    raise Web18MailDispatchHold(
                        "EXISTING_OR_UNCERTAIN_DELIVERY") from None
                return PendingProjectTurn(
                    message_id, _DESTINATION, route.revision,
                    conversation_sha, body_sha, entry[3], route.direct_url)

    def receipt(self, message_id: str) -> ProjectTurnReceipt | None:
        if type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id):
            raise Web18MailDispatchHold("INVALID_MESSAGE_ID")
        with self._lock:
            row = self._db.execute(
                """SELECT message_id,destination,route_revision,
                          CASE WHEN settled_reply_id IS NOT NULL
                               THEN 'MAILBOX_SETTLED' ELSE state END,
                          conversation_sha256,body_sha256,attempt_sha256,
                          candidate_sha256,settled_reply_id
                   FROM ae_web18_mail_dispatch
                   WHERE owner_id=? AND project_id=? AND message_id=?""",
                (self._bus.owner_id, self._bus.project_id, message_id),
            ).fetchone()
        return None if row is None else ProjectTurnReceipt(*row)

    def _pin_still_current(self, ticket: PendingProjectTurn) -> None:
        try:
            route = self._routes.active(agent_id=_DESTINATION)
        except ChatRouteHold:
            raise Web18MailDispatchHold("DESTINATION_ROUTE_CHANGED") from None
        if (route.revision != ticket.route_revision
                or route.direct_url != ticket.direct_url
                or sha256(route.conversation_id.encode("ascii")).hexdigest()
                   != ticket.conversation_sha256):
            raise Web18MailDispatchHold("DESTINATION_ROUTE_CHANGED")

    def mark_send_unknown(self, ticket: PendingProjectTurn, *,
                          attempt_sha256: str) -> ProjectTurnReceipt:
        """Commit UNKNOWN_SEND BEFORE browser click; never issue a resend.

        A browser operator must separately confirm the live owner account,
        Project, exact URL, visible editor and owner permission to send.
        This storage transition itself is not permission to use ChatGPT.
        """
        if (type(ticket) is not PendingProjectTurn
                or type(attempt_sha256) is not str
                or not _DIGEST.fullmatch(attempt_sha256)):
            raise Web18MailDispatchHold("INVALID_SEND_INTENT")
        with self._lock:
            with self._db:
                self._pin_still_current(ticket)
                entry = self._db.execute(
                    """SELECT body,acked_at,expires_at FROM ae_agent_messages
                       WHERE owner_id=? AND project_id=? AND message_id=?
                       AND sender_id='gpt1' AND recipient_id='gpt2'""",
                    (self._bus.owner_id,self._bus.project_id,
                     ticket.message_id)).fetchone()
                if (entry is None or entry[1] is not None
                        or entry[2] <= self._clock()
                        or sha256(entry[0].encode("utf-8")).hexdigest()
                           != ticket.body_sha256):
                    raise Web18MailDispatchHold("MESSAGE_CHANGED_BEFORE_SEND")
                changed = self._db.execute(
                    """UPDATE ae_web18_mail_dispatch
                       SET state='UNKNOWN_SEND',attempt_sha256=?,
                           send_started_at=?,updated_at=?
                       WHERE owner_id=? AND project_id=? AND message_id=?
                         AND destination='gpt2' AND route_revision=?
                         AND conversation_sha256=? AND body_sha256=?
                         AND state='PREPARED' AND attempt_sha256 IS NULL""",
                    (attempt_sha256,self._clock(),self._clock(),self._bus.owner_id,
                     self._bus.project_id,ticket.message_id,
                     ticket.route_revision,ticket.conversation_sha256,
                     ticket.body_sha256)).rowcount
                if changed != 1:
                    raise Web18MailDispatchHold("SEND_ALREADY_ATTEMPTED")
        receipt = self.receipt(ticket.message_id)
        if receipt is None or receipt.state != "UNKNOWN_SEND":
            raise Web18MailDispatchHold("SEND_PERSISTENCE_UNVERIFIED")
        return receipt

    def record_candidate(self, message_id: str, *,
                         attempt_sha256: str,
                         candidate_sha256: str) -> ProjectTurnReceipt:
        """Store weak response correlation, not a provider ACK or mail reply."""
        if (type(attempt_sha256) is not str
                or not _DIGEST.fullmatch(attempt_sha256)
                or type(candidate_sha256) is not str
                or not _DIGEST.fullmatch(candidate_sha256)):
            raise Web18MailDispatchHold("INVALID_CANDIDATE_EVIDENCE")
        if attempt_sha256 == candidate_sha256:
            raise Web18MailDispatchHold("CANDIDATE_NOT_DISTINCT")
        if type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id):
            raise Web18MailDispatchHold("INVALID_MESSAGE_ID")
        with self._lock:
            with self._db:
                changed = self._db.execute(
                    """UPDATE ae_web18_mail_dispatch
                       SET state='CANDIDATE',candidate_sha256=?,updated_at=?
                       WHERE owner_id=? AND project_id=? AND message_id=?
                         AND state='UNKNOWN_SEND' AND attempt_sha256=?
                         AND candidate_sha256 IS NULL""",
                    (candidate_sha256,self._clock(),
                     self._bus.owner_id,self._bus.project_id,
                     message_id,attempt_sha256)).rowcount
                if changed != 1:
                    raise Web18MailDispatchHold("CANDIDATE_ALREADY_RECORDED")
        result = self.receipt(message_id)
        if result is None or result.state != "CANDIDATE":
            raise Web18MailDispatchHold("CANDIDATE_NOT_DURABLE")
        return result

    def hold(self, message_id: str) -> ProjectTurnReceipt:
        """Sticky hold. No retry token, mailbox ACK or route rotation."""
        if type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id):
            raise Web18MailDispatchHold("INVALID_MESSAGE_ID")
        with self._lock:
            with self._db:
                changed = self._db.execute(
                    """UPDATE ae_web18_mail_dispatch
                       SET state='HOLD',updated_at=?
                       WHERE owner_id=? AND project_id=? AND message_id=?
                         AND state IN ('PREPARED','UNKNOWN_SEND','CANDIDATE')
                         AND settled_reply_id IS NULL""",
                    (self._clock(),self._bus.owner_id,
                     self._bus.project_id,message_id)).rowcount
                if changed != 1:
                    raise Web18MailDispatchHold("DELIVERY_ALREADY_HELD")
        result = self.receipt(message_id)
        if result is None or result.state != "HOLD":
            raise Web18MailDispatchHold("HOLD_NOT_DURABLE")
        return result

    def recover_prepared(self, message_id: str) -> PendingProjectTurn:
        """Recover only a committed PREPARED ticket, never an uncertain send.

        This is a read-only operation. The existing mark_send_unknown CAS
        still must succeed before the authorized executor can perform an effect.
        """
        with self._lock:
            receipt = self.receipt(message_id)
            if (receipt is None or receipt.state != "PREPARED"
                    or receipt.attempt_sha256 is not None):
                raise Web18MailDispatchHold("RECOVERY_RECONCILIATION_ONLY")
            row = self._db.execute(
                """SELECT body,expires_at,acked_at FROM ae_agent_messages
                   WHERE owner_id=? AND project_id=? AND message_id=?
                     AND sender_id='gpt1' AND recipient_id='gpt2'""",
                (self._bus.owner_id,self._bus.project_id,message_id)).fetchone()
            if (row is None or type(row[0]) is not str
                    or row[2] is not None or row[1] <= self._clock()
                    or sha256(row[0].encode("utf-8")).hexdigest()
                       != receipt.body_sha256):
                raise Web18MailDispatchHold("MESSAGE_CHANGED_BEFORE_SEND")
            try:
                route = self._routes.active(agent_id=_DESTINATION)
            except ChatRouteHold:
                raise Web18MailDispatchHold("DESTINATION_ROUTE_CHANGED") from None
            if (route.revision != receipt.route_revision
                    or sha256(route.conversation_id.encode("ascii")).hexdigest()
                       != receipt.conversation_sha256):
                raise Web18MailDispatchHold("DESTINATION_ROUTE_CHANGED")
            return PendingProjectTurn(
                message_id,_DESTINATION,receipt.route_revision,
                receipt.conversation_sha256,receipt.body_sha256,
                row[0],route.direct_url)

    def settle_mailbox_result(self, message_id: str, *,
                              attempt_sha256: str,
                              reply_message_id: str) -> ProjectTurnReceipt:
        """Close the local lane using an already committed correlated result.

        Never generates a result, invokes a browser/model, creates a principal
        or ACKs a message. The trusted caller must have recorded the candidate
        digest as SHA256 of the actual reply body. The original recipient must
        explicitly ACK the original message. Logical mailbox identity alone
        does not prove provider/model identity; provider_ack remains False.
        """
        if (type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id)
                or type(reply_message_id) is not str
                or not _MESSAGE_ID.fullmatch(reply_message_id)
                or message_id == reply_message_id
                or type(attempt_sha256) is not str
                or not _DIGEST.fullmatch(attempt_sha256)):
            raise Web18MailDispatchHold("INVALID_SETTLEMENT_EVIDENCE")
        scope = (self._bus.owner_id,self._bus.project_id)
        with self._lock:
            with self._db:
                dispatch = self._db.execute(
                    """SELECT state,attempt_sha256,candidate_sha256,
                              send_started_at,settled_reply_id
                       FROM ae_web18_mail_dispatch
                       WHERE owner_id=? AND project_id=? AND message_id=?""",
                    (*scope,message_id)).fetchone()
                if dispatch is None or dispatch[1] != attempt_sha256:
                    raise Web18MailDispatchHold("SETTLEMENT_ATTEMPT_MISMATCH")
                if dispatch[4] is not None:
                    if dispatch[4] != reply_message_id:
                        raise Web18MailDispatchHold("SETTLEMENT_CONFLICT")
                    return self.receipt(message_id)
                if (dispatch[0] != "CANDIDATE"
                        or not isinstance(dispatch[3], (float,int))
                        or type(dispatch[2]) is not str):
                    raise Web18MailDispatchHold("RESULT_NOT_CORRELATED")
                parent = self._db.execute(
                    """SELECT sender_id,recipient_id,correlation_id,acked_at
                       FROM ae_agent_messages
                       WHERE owner_id=? AND project_id=? AND message_id=?""",
                    (*scope,message_id)).fetchone()
                reply = self._db.execute(
                    """SELECT sender_id,recipient_id,kind,correlation_id,
                              in_reply_to,body,created_at,expires_at,acked_at
                       FROM ae_agent_messages
                       WHERE owner_id=? AND project_id=? AND message_id=?""",
                    (*scope,reply_message_id)).fetchone()
                if (parent is None or parent[:2] != (_SOURCE,_DESTINATION)
                        or not isinstance(parent[3],(float,int))
                        or parent[3] < dispatch[3]):
                    raise Web18MailDispatchHold("RECIPIENT_ACK_REQUIRED")
                if (reply is None
                        or reply[:3] != (_DESTINATION,_SOURCE,"result")
                        or reply[3] != parent[2] or reply[4] != message_id
                        or type(reply[5]) is not str
                        or sha256(reply[5].encode("utf-8")).hexdigest()
                           != dispatch[2]
                        or reply[6] < dispatch[3]
                        or (reply[8] is None and reply[7] <= self._clock())):
                    raise Web18MailDispatchHold("RESULT_NOT_CORRELATED")
                changed = self._db.execute(
                    """UPDATE ae_web18_mail_dispatch
                       SET settled_reply_id=?,updated_at=?
                       WHERE owner_id=? AND project_id=? AND message_id=?
                         AND state='CANDIDATE' AND attempt_sha256=?
                         AND settled_reply_id IS NULL""",
                    (reply_message_id,self._clock(),*scope,
                     message_id,attempt_sha256)).rowcount
                if changed != 1:
                    raise Web18MailDispatchHold("SETTLEMENT_CONFLICT")
        result = self.receipt(message_id)
        if result is None or result.state != "MAILBOX_SETTLED":
            raise Web18MailDispatchHold("SETTLEMENT_NOT_DURABLE")
        return result
