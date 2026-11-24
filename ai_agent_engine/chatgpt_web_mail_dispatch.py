"""WEB-18 / 7.11: trusted, single-writer MessageBus -> Project chat send gate.

The existing owner TaskInbox SQLite connection and lock are injected via the
already initialized AgentMessageBus and ChatGPTProjectRouteRegistry. This
module prepares exactly one gpt1 -> gpt2 private mailbox message, pins its
registered gpt2 ChatGPT Project route, and commits UNKNOWN_SEND before a
future caller could click Send. It NEVER navigates/clicks/reads ChatGPT, claims
an answer or ACKs the mailbox. A candidate is NOT provider confirmation.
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


class ChatGPTProjectMailDispatch:
    """Durably fence one owner-approved, pinned logical GPT-to-GPT delivery.

    Prepare is intentionally NON-idempotent: once a private message has been
    prepared, a second prepare is HOLD even if no browser click is recorded.
    Before any actual click, the host must durably call mark_send_unknown;
    a restart, exception or uncertain browser response must never re-send.

    The registered destination MUST be gpt2. A missing route causes HOLD
    without writing. A verified correlated reply releases the destination slot.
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
            with self._db:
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
                    PRIMARY KEY(owner_id,project_id,message_id)
                )""")
                columns = {row[1] for row in self._db.execute(
                    "PRAGMA table_info(ae_web18_mail_dispatch)")}
                if "reply_message_id" not in columns:
                    self._db.execute("ALTER TABLE ae_web18_mail_dispatch ADD COLUMN reply_message_id TEXT")
                self._db.execute("DROP INDEX IF EXISTS ae_web18_one_unsettled_per_destination")
                self._db.execute("""CREATE UNIQUE INDEX ae_web18_one_unsettled_per_destination
                    ON ae_web18_mail_dispatch(owner_id,project_id,destination)
                    WHERE reply_message_id IS NULL""")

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
                        """INSERT INTO ae_web18_mail_dispatch
                           (owner_id,project_id,message_id,destination,route_revision,
                            conversation_sha256,body_sha256,state,attempt_sha256,
                            candidate_sha256,created_at,updated_at)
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
                          CASE WHEN reply_message_id IS NOT NULL THEN 'REPLIED' ELSE state END,
                          conversation_sha256,body_sha256,attempt_sha256,
                          candidate_sha256,reply_message_id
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
                           updated_at=?
                       WHERE owner_id=? AND project_id=? AND message_id=?
                         AND destination='gpt2' AND route_revision=?
                         AND conversation_sha256=? AND body_sha256=?
                         AND state='PREPARED' AND attempt_sha256 IS NULL""",
                    (attempt_sha256,self._clock(),self._bus.owner_id,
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
                         AND reply_message_id IS NULL""",
                    (self._clock(),self._bus.owner_id,
                     self._bus.project_id,message_id)).rowcount
                if changed != 1:
                    raise Web18MailDispatchHold("DELIVERY_ALREADY_HELD")
        result = self.receipt(message_id)
        if result is None or result.state != "HOLD":
            raise Web18MailDispatchHold("HOLD_NOT_DURABLE")
        return result

    def record_reply(self, message_id: str, *, reply_message_id: str) -> ProjectTurnReceipt:
        """Release the destination slot only after a correlated reply is durable.

        This is kernel delivery evidence, never an assertion of provider ACK.
        """
        if (type(message_id) is not str or not _MESSAGE_ID.fullmatch(message_id)
                or type(reply_message_id) is not str or not _MESSAGE_ID.fullmatch(reply_message_id)):
            raise Web18MailDispatchHold("INVALID_REPLY_REFERENCE")
        with self._lock:
            with self._db:
                reply = self._db.execute("""SELECT body FROM ae_agent_messages
                    WHERE owner_id=? AND project_id=? AND message_id=?
                    AND sender_id='gpt2' AND recipient_id='gpt1' AND in_reply_to=?
                    AND kind='result'""", (self._bus.owner_id,self._bus.project_id,
                                          reply_message_id,message_id)).fetchone()
                current = self.receipt(message_id)
                if (reply is None or current is None or current.state not in ('CANDIDATE','REPLIED')
                        or sha256(reply[0].encode('utf-8')).hexdigest() != current.candidate_sha256
                        or current.reply_message_id not in (None,reply_message_id)):
                    raise Web18MailDispatchHold("REPLY_EVIDENCE_MISMATCH")
                self._db.execute("""UPDATE ae_web18_mail_dispatch SET reply_message_id=?,updated_at=?
                    WHERE owner_id=? AND project_id=? AND message_id=?""",
                    (reply_message_id,self._clock(),self._bus.owner_id,self._bus.project_id,message_id))
        return self.receipt(message_id)
