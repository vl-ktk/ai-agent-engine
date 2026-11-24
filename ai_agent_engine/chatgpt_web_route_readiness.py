"""Host-only read-only readiness inspection of registered Project chats.

Caller must already hold the authorized owner browser lease. No public tool,
connection, permissions, navigation, route mutation or message delivery here.
The structural evidence is not provider authentication or authorization to Send.
"""
from dataclasses import dataclass

_GENERIC_EDITOR = '[contenteditable="true"], textarea, [role="textbox"]'

from .chatgpt_web_route_capture import BrowserVerifiedRouteCapture, PinnedProjectChat
from .chatgpt_web_routes import ChatGPTProjectRouteRegistry, ChatRouteHold


_EDITOR = ('#prompt-textarea, [data-testid="prompt-textarea"], '
           'div[contenteditable="true"][data-lexical-editor="true"]')
# Only a boolean about editor text leaves the page, never its contents.
_DRAFT = '''el => {
    if (el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement)
        return el.value.length > 0;
    if (el.isContentEditable) return (el.textContent || '').length > 0;
    return null;
}'''


@dataclass(frozen=True, slots=True)
class RouteReadiness:
    agent_id: str
    revision: int | None
    route_editor: str
    draft_text: str


def inspect_registered_routes(registry, browser, *, agents):
    """Use existing verifier; return statuses, never private URLs or drafts.

    `agents` is trusted host configuration, not model-supplied. EMPTY_TEXT
    does not attest absence of attachments or readiness to send.
    """
    if (type(registry) is not ChatGPTProjectRouteRegistry
            or type(agents) is not tuple or not agents
            or any(type(a) is not str or a not in registry._allowed for a in agents)
            or len(set(agents)) != len(agents)):
        raise ChatRouteHold('TRUSTED_READINESS_SCOPE_REQUIRED')
    capture = BrowserVerifiedRouteCapture(registry, browser)
    result = []
    with registry._lock:
        for agent in agents:
            revision = None
            try:
                route = registry.active(agent_id=agent)
                revision = route.revision
                observation = capture._observe(PinnedProjectChat(
                    route.owner_id, route.project_id, agent,
                    route.chatgpt_project_id, route.direct_url),
                    allow_duplicate_project_views=True)
                if observation.conversation_id != route.conversation_id:
                    raise ChatRouteHold('ROUTE_CHANGED')
                pages = [p for p in browser.contexts[0].pages if p.url == route.direct_url]
                if len(pages) != 1:
                    raise ChatRouteHold('ROUTE_CHANGED')
                page = pages[0]
                editor = page.locator(_EDITOR)
                if editor.count() == 0:
                    editor = page.locator(_GENERIC_EDITOR)
                draft = 'UNVERIFIED'
                if editor.count() == 1 and editor.is_visible() and editor.is_editable():
                    value = editor.evaluate(_DRAFT, timeout=1500)
                    if type(value) is bool:
                        draft = 'PRESENT' if value else 'EMPTY_TEXT'
                if page.url != route.direct_url or registry.active(agent_id=agent) != route:
                    raise ChatRouteHold('ROUTE_CHANGED')
                result.append(RouteReadiness(agent, revision, 'OBSERVED', draft))
            except Exception:
                # Do not disclose arbitrary driver messages or URL/text content.
                result.append(RouteReadiness(agent, revision, 'UNVERIFIED', 'UNVERIFIED'))
    return tuple(result)
