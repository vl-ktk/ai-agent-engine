"""WEB-18: bind already-open, exact ordinary ChatGPT Project chat to routes.

An owner-configured, authenticated browser and the existing TaskInbox SQLite
writer are mandatory inputs. This is a read-only browser observer: it does not
create/navigate/close tabs, Send, read chat text, access cookies or credentials.
No URL is logged or exported. The trusted backend supplies PinnedProjectChat;
the model and public MCP arguments must not construct this object.

The browser verifier corroborates visible ChatGPT UI and URL/Project identity.
That is not a provider-issued certificate of project membership.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

from .chatgpt_web_routes import (
    BrowserChatObservation, ChatGPTProjectRouteRegistry, ChatRoute,
    ChatRouteHold,
)


class BrowserRouteCaptureHold(ChatRouteHold):
    """Sanitized hold; never includes browser URLs, user text or tokens."""


@dataclass(frozen=True, slots=True)
class PinnedProjectChat:
    """Trusted backend pin, obtained separately from private owner config."""

    owner_id: str
    project_id: str
    agent_id: str
    chatgpt_project_id: str
    direct_url: str


def _slug_matches(segment: str, project_id: str) -> bool:
    return segment == project_id or segment.startswith(project_id + "-")


def _project_view(url: object, project_id: str) -> bool:
    if type(url) is not str or len(url) > 260:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    pieces = parsed.path.split("/")
    return (
        parsed.scheme == "https"
        and parsed.netloc == "chatgpt.com"
        and parsed.username is None and parsed.password is None
        and parsed.fragment == ""
        and parsed.query in ("", "utm_source=chatgpt.com")
        and len(pieces) in (3, 4)
        and pieces[0:2] == ["", "g"]
        and _slug_matches(pieces[2], project_id)
        and (len(pieces) == 3 or pieces[3] == "project")
    )


def _conversation_id(url: object, project_id: str) -> str:
    if type(url) is not str or len(url) > 260:
        raise BrowserRouteCaptureHold("CHAT_URL_PIN_INVALID")
    try:
        parsed = urlsplit(url)
        pieces = parsed.path.split("/")
        if (
            parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or len(pieces) != 5
            or pieces[0:2] != ["", "g"] or pieces[3] != "c"
            or not _slug_matches(pieces[2], project_id)
        ):
            raise BrowserRouteCaptureHold("CHAT_URL_PIN_INVALID")
        chat_id = pieces[4]
        if str(UUID(chat_id)) != chat_id:
            raise BrowserRouteCaptureHold("CHAT_URL_PIN_INVALID")
        return chat_id
    except ValueError:
        raise BrowserRouteCaptureHold("CHAT_URL_PIN_INVALID") from None


def _visible_once(page: object, selector: str) -> bool:
    try:
        elements = page.locator(selector)
        return elements.count() == 1 and elements.is_visible()
    except Exception:
        return False


def _page_ui_ready(page: object) -> bool:
    """Match the already-live-proven CDP structural editor contract.

    Some ordinary ChatGPT Project screens have a visible app root without a
    unique `main`, or use a ProseMirror/textbox editor rather than the legacy
    prompt-textarea selectors. In every branch require exactly ONE visible
    editor; never use text/content as evidence, and retain auth/challenge HOLD.
    """
    try:
        # The existing Netcup CDP verifier already proved app-root
        # *presence*, not a CSS rectangle for that wrapper. Root wrappers
        # can be display:contents even while the editor is visible.
        root_count = page.locator("#__next, #root, #app").count()
        if not (_visible_once(page, "main") or 1 <= root_count <= 3):
            return False
        editor = page.locator(
            '#prompt-textarea, [data-testid="prompt-textarea"], '
            'div[contenteditable="true"][data-lexical-editor="true"]'
        )
        recognized = editor.count() == 1 and editor.is_visible()
        if not recognized:
            generic = page.locator(
                '[contenteditable="true"], textarea, [role="textbox"]'
            )
            recognized = generic.count() == 1 and generic.is_visible()
        if not recognized:
            return False
        forbidden = page.locator(
            '#challenge-running, #cf-challenge-running, [id^="cf-chl"], '
            '[data-testid="login-button"], a[href*="/auth/login"]'
        )
        count = forbidden.count()
        return count <= 8 and not any(forbidden.nth(i).is_visible()
                                      for i in range(count))
    except Exception:
        return False


def observe_selected_successor(pin: PinnedProjectChat, page: object,
                               pages: list) -> BrowserChatObservation:
    """Match the exact project/conversation identity and a visible expected link.

    ChatGPT can use a bare project ID in the sidebar and append a project slug
    in the address bar. Both must resolve to the same validated Project UUID
    and conversation UUID. Persist the actual observed direct URL, not the
    sidebar alias, so exact registered-chat selection keeps working.
    No navigation, message inspection or additional browser connection.
    """
    chat_id = _conversation_id(pin.direct_url, pin.chatgpt_project_id)

    def matching(candidate):
        try:
            return _conversation_id(candidate.url, pin.chatgpt_project_id) == chat_id
        except BrowserRouteCaptureHold:
            return False

    try:
        if type(pages) is not list or not 1 <= len(pages) <= 32 or page not in pages:
            raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED")
        # Uniqueness must cover aliases, not only identical URL strings.
        observed_url = page.url
        if (not matching(page)
                or sum(matching(candidate) for candidate in pages) != 1
                or any(candidate.url == "https://chatgpt.com/c/" + chat_id
                       for candidate in pages)
                or not _page_ui_ready(page)):
            raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED")
        path = urlsplit(pin.direct_url).path
        if any(c in path for c in ('"', "\\", "<", ">")):
            raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED")
        links = page.locator('a[href="' + path + '"], a[href="' +
                             pin.direct_url + '"]')
        count = links.count()
        if not 1 <= count <= 8 or not any(
                links.nth(i).is_visible() for i in range(count)):
            raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED")
        if page.url != observed_url:
            raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED")
    except BrowserRouteCaptureHold:
        raise
    except Exception:
        raise BrowserRouteCaptureHold("SUCCESSOR_CHAT_UNVERIFIED") from None
    return BrowserChatObservation(
        pin.owner_id, pin.project_id, pin.agent_id, pin.chatgpt_project_id,
        chat_id, observed_url, True,
    )


class BrowserVerifiedRouteCapture:
    """Browser observation + durable CAS on the registry's ONE TaskInbox writer.

    Only already-open tabs are inspected; a separate owner-authorized browser
    process must navigate/verify the private URLs first. No second SQLite
    writer, shadow database, or independent Send API is created.
    """

    def __init__(self, registry: ChatGPTProjectRouteRegistry, browser: object):
        if not isinstance(registry, ChatGPTProjectRouteRegistry):
            raise TypeError("trusted route registry required")
        self._routes = registry
        self._browser = browser

    def _observe(self, pin: PinnedProjectChat, *,
                 allow_duplicate_project_views: bool = False) -> BrowserChatObservation:
        if (type(pin) is not PinnedProjectChat
                or pin.owner_id != self._routes.owner_id
                or pin.project_id != self._routes.project_id
                or pin.chatgpt_project_id != self._routes.chatgpt_project_id):
            raise BrowserRouteCaptureHold("UNTRUSTED_PROJECT_PIN")
        chat_id = _conversation_id(pin.direct_url, pin.chatgpt_project_id)
        try:
            contexts = self._browser.contexts
            if type(contexts) is not list or len(contexts) != 1:
                raise BrowserRouteCaptureHold("OWNER_BROWSER_CONTEXT_UNVERIFIED")
            pages = contexts[0].pages
            if type(pages) is not list or not 1 <= len(pages) <= 32:
                raise BrowserRouteCaptureHold("OWNER_BROWSER_TABS_UNVERIFIED")
            project = [p for p in pages
                       if _project_view(p.url, pin.chatgpt_project_id)]
            chat = [p for p in pages if p.url == pin.direct_url]
            if ((not project if allow_duplicate_project_views else len(project) != 1) or len(chat) != 1
                    or project[0] is chat[0]
                    or not (any(_page_ui_ready(p) for p in project) if allow_duplicate_project_views
                            else _page_ui_ready(project[0]))
                    or not _page_ui_ready(chat[0])):
                raise BrowserRouteCaptureHold("PROJECT_CHAT_EDITOR_UNVERIFIED")
        except BrowserRouteCaptureHold:
            raise
        except Exception:
            raise BrowserRouteCaptureHold("OWNER_BROWSER_UNAVAILABLE") from None
        return BrowserChatObservation(
            owner_id=pin.owner_id, project_id=pin.project_id,
            agent_id=pin.agent_id,
            chatgpt_project_id=pin.chatgpt_project_id,
            conversation_id=chat_id, direct_url=pin.direct_url,
            project_membership_verified=True,
        )

    def bind_initial(self, pin: PinnedProjectChat) -> ChatRoute:
        observation = self._observe(pin)
        return self._routes.bind_initial(agent_id=pin.agent_id,
                                         observation=observation)

    def rotate(self, pin: PinnedProjectChat, *,
               expected_conversation_id: str,
               expected_revision: int, rotation_key: str) -> ChatRoute:
        """No URL update before the replacement chat is visibly verified."""
        observation = self._observe(pin)
        return self._routes.rotate(
            agent_id=pin.agent_id, observation=observation,
            expected_conversation_id=expected_conversation_id,
            expected_revision=expected_revision, rotation_key=rotation_key,
        )
