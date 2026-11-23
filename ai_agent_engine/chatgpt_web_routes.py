"""WEB-18 / 7.11: private durable URL-first mapping for ordinary Project chats.

One authenticated owner/project host owns the existing TaskInbox SQLite
connection and lock. This module neither opens a second database writer nor
creates ChatGPT chats or claims browser authentication. A trusted browser
verifier must establish real account/project/conversation membership before
producing a BrowserChatObservation; model text and MCP arguments never do.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3
import threading
import time
from typing import Callable
from urllib.parse import urlsplit
from uuid import UUID


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_EXT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_OP_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}\Z")
_CHAT_PATH = re.compile(r"/c/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\Z")


class ChatRouteHold(RuntimeError):
    """Sanitized refusal; does not reveal account, URL, or chat contents."""


def _id(value: object, *, external: bool = False) -> str:
    pat = _EXT_ID if external else _ID
    if type(value) is not str or not pat.fullmatch(value):
        raise ChatRouteHold("INVALID_ROUTE_ID")
    return value


def _direct_chat_url(value: object, conversation_id: str,
                     chatgpt_project_id: str) -> str:
    """Accept private /c/ and Project /g/<project>/c/ URLs, not /share/.

    Project-scoped URLs are bound to the trusted project ID. A bare /c/
    permalink still requires separate real membership evidence before bind.
    """
    if type(value) is not str or not 1 <= len(value) <= 240:
        raise ChatRouteHold("INVALID_CHAT_URL")
    try:
        parts = urlsplit(value)
        if (parts.scheme != "https" or parts.netloc != "chatgpt.com"
                or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment):
            raise ChatRouteHold("INVALID_CHAT_URL")
        if parts.path != "/c/" + conversation_id:
            pieces = parts.path.split("/")
            if (len(pieces) != 5 or pieces[0] != "" or pieces[1] != "g"
                    or pieces[3] != "c" or pieces[4] != conversation_id
                    or not (pieces[2] == chatgpt_project_id or
                            pieces[2].startswith(chatgpt_project_id + "-"))):
                raise ChatRouteHold("INVALID_CHAT_URL")
    except ValueError:
        raise ChatRouteHold("INVALID_CHAT_URL") from None
    return value


def _chat_id(value: object) -> str:
    if (type(value) is not str or not _CHAT_PATH.fullmatch("/c/" + value)):
        raise ChatRouteHold("INVALID_CONVERSATION_ID")
    try:
        if str(UUID(value)) != value:
            raise ChatRouteHold("INVALID_CONVERSATION_ID")
    except ValueError:
        raise ChatRouteHold("INVALID_CONVERSATION_ID") from None
    return value


@dataclass(frozen=True, slots=True)
class BrowserChatObservation:
    """Trusted host's browser-verification input, NOT an authorization token.

    Only owner-authenticated backend code may construct this after checking
    the active account, Project membership, exact conversation and composer.
    The registry checks scope consistency, not the truth of a web page.
    """
    owner_id: str
    project_id: str
    agent_id: str
    chatgpt_project_id: str
    conversation_id: str
    direct_url: str
    project_membership_verified: bool


@dataclass(frozen=True, slots=True)
class ChatRoute:
    owner_id: str
    project_id: str
    agent_id: str
    chatgpt_project_id: str
    conversation_id: str
    direct_url: str
    revision: int
    predecessor_id: str | None
    rotation_key: str | None


class ChatGPTProjectRouteRegistry:
    """Exact owner/project/agent routes persisted on an existing SQLite writer.

    The trusted host must inject the SAME SQLite connection and RLock as its
    TaskInbox/MessageBus. The registry grants no project or browser rights;
    callers must still reverify live project membership before every Send.
    """

    def __init__(
        self, connection: sqlite3.Connection, lock: threading.RLock,
        *, owner_id: str, project_id: str, chatgpt_project_id: str,
        allowed_agents: frozenset[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.owner_id = _id(owner_id)
        self.project_id = _id(project_id)
        self.chatgpt_project_id = _id(chatgpt_project_id, external=True)
        if (not isinstance(connection, sqlite3.Connection)
                or not callable(getattr(lock, "acquire", None))
                or not callable(getattr(lock, "release", None))
                or type(allowed_agents) is not frozenset or not allowed_agents
                or any(type(a) is not str or not _ID.fullmatch(a)
                       for a in allowed_agents)
                or not callable(clock)):
            raise ChatRouteHold("TRUSTED_ROUTE_HOST_REQUIRED")
        self._db = connection
        self._lock = lock
        self._allowed = allowed_agents
        self._clock = clock
        with self._lock:
            with self._db:
                self._db.execute("""CREATE TABLE IF NOT EXISTS ae_chatgpt_routes (
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    chatgpt_project_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    direct_url TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK(revision >= 1),
                    predecessor_id TEXT,
                    rotation_key TEXT,
                    created_at REAL NOT NULL,
                    PRIMARY KEY(owner_id, project_id, agent_id, revision),
                    UNIQUE(owner_id, conversation_id),
                    UNIQUE(owner_id, project_id, agent_id, rotation_key)
                )""")
                self._db.execute("""CREATE INDEX IF NOT EXISTS
                    ae_chatgpt_routes_scope
                    ON ae_chatgpt_routes(owner_id, project_id, agent_id, revision)""")

    def _agent(self, agent_id: str) -> str:
        if _id(agent_id) not in self._allowed:
            raise ChatRouteHold("ROUTE_AGENT_DENIED")
        return agent_id

    def _observation(self, agent_id: str,
                     observation: BrowserChatObservation) -> tuple[str, str]:
        if (type(observation) is not BrowserChatObservation
                or observation.owner_id != self.owner_id
                or observation.project_id != self.project_id
                or observation.agent_id != agent_id
                or observation.chatgpt_project_id != self.chatgpt_project_id
                or observation.project_membership_verified is not True):
            raise ChatRouteHold("CHAT_PROJECT_UNVERIFIED")
        conversation = _chat_id(observation.conversation_id)
        url = _direct_chat_url(observation.direct_url, conversation,
                               observation.chatgpt_project_id)
        return conversation, url

    def _latest(self, agent_id: str):
        return self._db.execute("""SELECT owner_id, project_id, agent_id,
                chatgpt_project_id, conversation_id, direct_url, revision,
                predecessor_id, rotation_key FROM ae_chatgpt_routes
                WHERE owner_id=? AND project_id=? AND agent_id=?
                ORDER BY revision DESC LIMIT 1""",
                (self.owner_id, self.project_id, agent_id)).fetchone()

    @staticmethod
    def _record(row) -> ChatRoute:
        return ChatRoute(*row)

    def active(self, *, agent_id: str) -> ChatRoute:
        agent_id = self._agent(agent_id)
        with self._lock:
            row = self._latest(agent_id)
        if row is None:
            raise ChatRouteHold("ROUTE_NOT_BOUND")
        return self._record(row)

    def history(self, *, agent_id: str) -> tuple[ChatRoute, ...]:
        agent_id = self._agent(agent_id)
        with self._lock:
            rows = self._db.execute("""SELECT owner_id, project_id, agent_id,
                chatgpt_project_id, conversation_id, direct_url, revision,
                predecessor_id, rotation_key FROM ae_chatgpt_routes
                WHERE owner_id=? AND project_id=? AND agent_id=?
                ORDER BY revision""",
                (self.owner_id, self.project_id, agent_id)).fetchall()
        return tuple(self._record(row) for row in rows)

    def bind_initial(self, *, agent_id: str,
                     observation: BrowserChatObservation) -> ChatRoute:
        """First trusted capture; identical retry returns existing route."""
        agent_id = self._agent(agent_id)
        conversation, url = self._observation(agent_id, observation)
        with self._lock:
            with self._db:
                latest = self._latest(agent_id)
                if latest is not None:
                    row = self._record(latest)
                    if row.revision == 1 and row.conversation_id == conversation and row.direct_url == url:
                        return row
                    raise ChatRouteHold("ROUTE_ALREADY_BOUND")
                try:
                    self._db.execute("""INSERT INTO ae_chatgpt_routes
                        VALUES(?,?,?,?,?,?,?,?,?,?)""",
                        (self.owner_id, self.project_id, agent_id,
                         self.chatgpt_project_id, conversation, url,
                         1, None, None, self._clock()))
                except sqlite3.IntegrityError:
                    raise ChatRouteHold("CONVERSATION_ALREADY_ASSIGNED") from None
                return self._record(self._latest(agent_id))

    def rotate(self, *, agent_id: str,
               observation: BrowserChatObservation,
               expected_conversation_id: str, expected_revision: int,
               rotation_key: str) -> ChatRoute:
        """Atomic compare-and-swap after externally verified new Project chat.

        This records a completed rotation only. Browser creation and recovery
        from a potentially successful-but-unobserved creation belong to the
        later dispatcher and must never blindly retry ChatGPT Send/create.
        """
        agent_id = self._agent(agent_id)
        conversation, url = self._observation(agent_id, observation)
        _chat_id(expected_conversation_id)
        if (type(expected_revision) is not int or expected_revision < 1
                or type(rotation_key) is not str or not _OP_ID.fullmatch(rotation_key)):
            raise ChatRouteHold("INVALID_ROTATION")
        with self._lock:
            with self._db:
                existing = self._db.execute("""SELECT owner_id, project_id,
                    agent_id, chatgpt_project_id, conversation_id, direct_url,
                    revision, predecessor_id, rotation_key FROM ae_chatgpt_routes
                    WHERE owner_id=? AND project_id=? AND agent_id=?
                      AND rotation_key=?""",
                    (self.owner_id, self.project_id, agent_id, rotation_key)).fetchone()
                if existing is not None:
                    prev = self._record(existing)
                    if (prev.conversation_id == conversation and prev.direct_url == url
                            and prev.predecessor_id == expected_conversation_id
                            and prev.revision == expected_revision + 1):
                        return prev
                    raise ChatRouteHold("ROTATION_KEY_CONFLICT")
                current = self._latest(agent_id)
                if current is None:
                    raise ChatRouteHold("ROUTE_NOT_BOUND")
                route = self._record(current)
                if (route.conversation_id != expected_conversation_id
                        or route.revision != expected_revision):
                    raise ChatRouteHold("ROUTE_REVISION_CHANGED")
                if conversation == expected_conversation_id:
                    raise ChatRouteHold("ROTATION_REQUIRES_NEW_CHAT")
                try:
                    self._db.execute("""INSERT INTO ae_chatgpt_routes
                        VALUES(?,?,?,?,?,?,?,?,?,?)""",
                        (self.owner_id, self.project_id, agent_id,
                         self.chatgpt_project_id, conversation, url,
                         expected_revision + 1, expected_conversation_id,
                         rotation_key, self._clock()))
                except sqlite3.IntegrityError:
                    raise ChatRouteHold("CONVERSATION_ALREADY_ASSIGNED") from None
                return self._record(self._latest(agent_id))
