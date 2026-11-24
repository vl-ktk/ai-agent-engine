"""Trusted host mailbox -> verified browser turn -> durable reply mailbox.

Requires an authorized CDPBrowserPort supplied by the owner host. This is not a
new public MCP tool, browser-policy override, deployment or live acceptance.
The same TaskInbox writer stores results before posting an idempotent reply.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from .agent_message_bus import MessagePrincipal
from .chatgpt_web import BrowserTurn
from .chatgpt_web_cdp import CDPBrowserPort
from .chatgpt_web_mail_dispatch import ChatGPTProjectMailDispatch, Web18MailDispatchHold
from .chatgpt_web_sessions import WebAgentProfile
from .core import Message


@dataclass(frozen=True, slots=True)
class KernelChatReply:
    message_id: str
    reply_message_id: str
    state: str = 'REPLIED'
    provider_ack: bool = False


class ChatGPTProjectMailWorker:
    """One trusted gpt2 worker; replies are delivered to gpt1 via MessageBus.

    A caller-created port must be bound to this owner's gpt2 profile and exact
    registered conversation. Live UI verification remains the port's job.
    An existing UNKNOWN_SEND without a stored response is never retried.
    Returning a reply to gpt1's mailbox does not wake a dormant source chat.
    """

    def __init__(self, dispatch: ChatGPTProjectMailDispatch, *,
                 profile: WebAgentProfile, port: CDPBrowserPort):
        if (type(dispatch) is not ChatGPTProjectMailDispatch
                or type(profile) is not WebAgentProfile or type(port) is not CDPBrowserPort
                or profile.owner_id != dispatch._bus.owner_id
                or profile.project_id != dispatch._bus.project_id
                or profile.agent_id != 'gpt2'
                or port.profile_key != profile.profile_key
                or port.mailbox_key != profile.mailbox_key):
            raise Web18MailDispatchHold('TRUSTED_RECIPIENT_PORT_REQUIRED')
        self._dispatch, self._port = dispatch, port
        self._bus = dispatch._bus
        self._db, self._lock = dispatch._db, dispatch._lock
        self._recipient = MessagePrincipal(profile.owner_id, profile.project_id,
                                           'gpt2', frozenset({'gpt1'}))
        with self._lock:
            with self._db:
                self._db.execute('''CREATE TABLE IF NOT EXISTS ae_web18_mail_responses (
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                    message_id TEXT NOT NULL, attempt_sha256 TEXT NOT NULL,
                    response TEXT NOT NULL, response_sha256 TEXT NOT NULL,
                    PRIMARY KEY(owner_id,project_id,message_id))''')

    def _saved(self, message_id):
        with self._lock:
            return self._db.execute('''SELECT attempt_sha256,response,response_sha256
                FROM ae_web18_mail_responses WHERE owner_id=? AND project_id=? AND message_id=?''',
                (self._bus.owner_id,self._bus.project_id,message_id)).fetchone()

    def run(self, message_id: str) -> KernelChatReply:
        # Validate canonical identity before SQL lookup or external operations.
        receipt = self._dispatch.receipt(message_id)
        saved = self._saved(message_id)
        if saved is not None:
            return self._publish(message_id, saved)
        if receipt is not None:
            raise Web18MailDispatchHold('EXISTING_OR_UNCERTAIN_DELIVERY')
        ticket = self._dispatch.prepare(message_id)
        config = self._port._config
        if (config.conversation_url != ticket.direct_url
                or config.chatgpt_project_id != self._dispatch._routes.chatgpt_project_id):
            self._dispatch.hold(message_id)
            raise Web18MailDispatchHold('RECIPIENT_PORT_ROUTE_MISMATCH')
        attempt = sha256(uuid4().bytes).hexdigest()
        # This commit precedes any call into the external browser. Even a crash
        # before click leaves an uncertainty fence rather than a resend token.
        self._dispatch.mark_send_unknown(ticket, attempt_sha256=attempt)
        try:
            answer = self._port.complete(model_id=config.model_id,
                                         messages=(Message('user',ticket.body),))
            if (type(answer) is not BrowserTurn or answer.model_id != config.model_id
                    or type(answer.text) is not str or not answer.text.strip()
                    or len(answer.text) > 8192 or '\x00' in answer.text):
                raise ValueError('invalid response')
            digest = sha256(answer.text.encode('utf-8')).hexdigest()
            with self._lock:
                with self._db:
                    self._db.execute('''INSERT INTO ae_web18_mail_responses VALUES(?,?,?,?,?,?)''',
                        (self._bus.owner_id,self._bus.project_id,message_id,
                         attempt,answer.text,digest))
        except Exception:
            # UNKNOWN_SEND remains durable; no automatic retry or fabricated ACK.
            raise Web18MailDispatchHold('BROWSER_TURN_UNCERTAIN') from None
        return self._publish(message_id, (attempt,answer.text,digest))

    def _publish(self, message_id, saved):
        attempt, response, digest = saved
        receipt = self._dispatch.receipt(message_id)
        if (receipt is None or receipt.attempt_sha256 != attempt
                or receipt.state not in ('UNKNOWN_SEND','CANDIDATE','REPLIED')
                or sha256(response.encode('utf-8')).hexdigest() != digest):
            raise Web18MailDispatchHold('RESPONSE_EVIDENCE_MISMATCH')
        if receipt.state == 'UNKNOWN_SEND':
            receipt = self._dispatch.record_candidate(message_id,
                attempt_sha256=attempt,candidate_sha256=digest)
        if receipt.candidate_sha256 != digest:
            raise Web18MailDispatchHold('RESPONSE_EVIDENCE_MISMATCH')
        posted = self._bus.post(self._recipient, recipient_id='gpt1', kind='result',
            body=response, in_reply_to=message_id,
            request_id='web18_reply_'+message_id, ttl_seconds=86400)
        final = self._dispatch.record_reply(message_id, reply_message_id=posted['message_id'])
        return KernelChatReply(message_id,final.reply_message_id)
