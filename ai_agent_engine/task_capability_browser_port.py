"""Single owner-approved, leased browser delivery for capability tasks.

The caller supplies the existing scoped TaskBrowserTools and verified registry.
No new browser connection, tab creation, public endpoint, provider permission
changes, or transcript export. A native confirmation or uncertain UI is not
an authorization to continue.
"""
import json
from hashlib import sha256
from hmac import compare_digest
import re
from .browser_operator import BrowserHold
from .chatgpt_web_route_capture import (
    PinnedProjectChat, observe_selected_successor, _conversation_id,
    BrowserRouteCaptureHold,
)
from .chatgpt_web_residual_draft import (
    CLEAR_RESIDUAL_DRAFT, decide_residual_draft, dispatch_prompt,
    inspect_residual_draft,
)
from .chatgpt_web_send_only import SendStatus
from .task_capability_dispatch import ActivationReceipt, ActivationRequest


class LeasedCapabilityPort:
    def __init__(self, tools, store, routes):
        self._tools, self._store, self._routes = tools, store, routes
        self._browser = tools._browser

    def _route_verified(self, route):
        browser = self._browser
        _, page, host = browser._current()
        if host != "chatgpt.com" or page.url != route.direct_url:
            raise BrowserHold("DISPATCH_ROUTE_UNVERIFIED")
        # The sidebar can present either alias of the same project URL.
        # Derive only the same validated project/conversation identity.
        canonical = ("https://chatgpt.com/g/" + route.chatgpt_project_id
                     + "/c/" + route.conversation_id)
        for url in dict.fromkeys((route.direct_url, canonical)):
            try:
                observation = observe_selected_successor(
                    PinnedProjectChat(route.owner_id, route.project_id,
                                      route.agent_id, route.chatgpt_project_id, url),
                    page, browser._context.pages)
                if (observation.conversation_id == route.conversation_id
                        and observation.direct_url == route.direct_url):
                    return
            except BrowserRouteCaptureHold:
                continue
        raise BrowserHold("DISPATCH_ROUTE_UNVERIFIED")

    def _composer(self, *, expected=None, residual=False):
        # Snapshot stays inside the leased host. No untrusted page text or
        # capability is returned to the owner model.
        snapshot = self._browser.snapshot()
        if snapshot.get("truncated") or snapshot.get("host") != "chatgpt.com":
            raise BrowserHold("DISPATCH_COMPOSER_UNVERIFIED")
        lines = snapshot["untrusted_accessibility"].splitlines()
        # Do not click native app consent, challenge or in-flight controls.
        if any('Allow ChatGPT to use' in line or 'button "Stop generating"' in line
               or 'button "Continue generating"' in line for line in lines):
            raise BrowserHold("DISPATCH_COMPOSER_BUSY")
        matches = [i for i,line in enumerate(lines)
                   if line.strip().rstrip(":") == '- textbox "Ask ChatGPT"']
        if len(matches) != 1 or matches[0] + 1 >= len(lines):
            raise BrowserHold("DISPATCH_COMPOSER_UNVERIFIED")
        line = lines[matches[0]+1].strip()
        if expected is None:
            if line != "- paragraph":
                if residual:
                    # Our own provably undelivered draft: the fill of this
                    # dispatch replaces it, and the exact content is verified
                    # again before the send button is pressed.
                    return
                raise BrowserHold("DISPATCH_COMPOSER_NOT_EMPTY")
        else:
            # The exact fixed prompt must occupy the single editor paragraph.
            if line not in ("- paragraph: "+expected,
                            '- paragraph: "'+expected+'"'):
                raise BrowserHold("DISPATCH_COMPOSER_CHANGED")
            if sum(line.strip().rstrip(":") == '- button "Send"' for line in lines) != 1:
                raise BrowserHold("DISPATCH_SEND_UNVERIFIED")

    def _check_grant(self, request):
        route, grant = request.route, request.grant
        if self._routes.active(agent_id=route.agent_id) != route:
            raise BrowserHold("DISPATCH_ROUTE_CHANGED")
        row = self._store._row(grant.task_id)
        if (row is None or row[0] != route.agent_id or row[2] != grant.generation
                or row[5] or row[6] is not None
                or row[4] <= self._store._now()
                or not compare_digest(row[3], sha256(grant.token.encode("ascii")).digest())):
            raise BrowserHold("DISPATCH_GRANT_CHANGED")

    def _known_assignment(self, task_id, agent_id):
        """The task id must be an assignment of this scope for this agent."""
        if type(task_id) is not str or not task_id or type(agent_id) is not str:
            return False
        try:
            assignment = self._store._assignment(task_id)
        except Exception:
            return False
        return bool(assignment and assignment[0] == agent_id
                    and assignment[2] == "task")

    def _recover_residual_draft(self, request):
        """Recognise our own provably undelivered residual draft.

        An uncertain delivery is never sent again and never re-filled. Only
        the exact dispatch prompt of this engine whose task provably never
        reached the chat may be replaced by the next dispatch; any other
        content of the owner is left untouched and the dispatch holds.
        """
        route = request.route
        _, page, _ = self._browser._current()
        facts = inspect_residual_draft(page)
        if facts["editor_count"] == 0 or facts["draft_length"] == 0:
            # An empty composer is the normal case: nothing to recover.
            return False
        decision = decide_residual_draft(
            ours=facts["ours"],
            task_id=facts["draft_task_id"],
            known_task=self._known_assignment(facts["draft_task_id"],
                                              route.agent_id),
            transcript_has_task_id=facts["transcript_has_task_id"],
            transcript_scanned=facts["transcript_scanned"],
            generating=facts["generating"])
        if decision != CLEAR_RESIDUAL_DRAFT:
            raise BrowserHold("DISPATCH_RESIDUAL_DRAFT_" + decision)
        with self._store._lock:
            self._check_grant(request)
        return True

    def _snapshot_signature(self):
        """A sanitized shape of the composer snapshot for the owner log."""
        try:
            snapshot = self._browser.snapshot()
        except Exception:
            return {"snapshot": "UNAVAILABLE"}
        lines = str(snapshot.get("untrusted_accessibility", "")).splitlines()
        editors = [i for i, line in enumerate(lines)
                   if line.strip().rstrip(":") == '- textbox "Ask ChatGPT"']
        signature = {"truncated": bool(snapshot.get("truncated")),
                     "host_ok": snapshot.get("host") == "chatgpt.com",
                     "lines": len(lines), "editors": len(editors),
                     "send_buttons": sum(
                         1 for line in lines
                         if line.strip().rstrip(":") == '- button "Send"')}
        if len(editors) == 1:
            index = editors[0]
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            signature["following_kind"] = following.split(":")[0].strip()[:40]
            signature["following_length"] = len(following)
        return signature

    def activate(self, request):
        if type(request) is not ActivationRequest:
            raise BrowserHold("UNTRUSTED_DISPATCH_REQUEST")
        route = request.route
        grant = request.grant
        attempt = request.attempt_id
        status = SendStatus.NOT_SENT
        try:
            self._tools._assert_running()
            browser = self._browser
            browser._sync_tabs()
            matches = [key for key,page in browser._tabs.items()
                       if page.url == route.direct_url]
            if len(matches) != 1:
                raise BrowserHold("DISPATCH_ROUTE_UNAVAILABLE")
            browser.select_tab(matches[0])
            self._route_verified(route)
            print("AE_DISPATCH_STEP ROUTE_VERIFIED", flush=True)
            residual = self._recover_residual_draft(request)
            print("AE_DISPATCH_STEP RESIDUAL_CHECKED", flush=True)
            self._composer(residual=residual)
            print("AE_DISPATCH_STEP COMPOSER_EMPTY", flush=True)
            with self._store._lock:
                self._check_grant(request)
            prompt = dispatch_prompt(route.agent_id, grant.task_id, grant.token)
            # Once fill starts, an uncertain outcome includes a residual draft.
            # Never clear, re-fill or re-send it automatically.
            status = SendStatus.UNKNOWN_SEND
            browser.fill("textbox","Ask ChatGPT",prompt)
            print("AE_DISPATCH_STEP FILLED", flush=True)
            self._route_verified(route)
            print("AE_DISPATCH_STEP ROUTE_VERIFIED_AFTER_FILL", flush=True)
            self._composer(expected=prompt)
            print("AE_DISPATCH_STEP COMPOSER_VERIFIED", flush=True)
            self._tools._assert_running()
            with self._store._lock:
                self._check_grant(request)
                self._route_verified(route)
                if browser.click("button","Send")["status"] == "CLICK_ATTEMPTED":
                    status = SendStatus.SUBMITTED
            print("AE_DISPATCH_STEP CLICKED", flush=True)
        except Exception as exc:
            # Sanitized receipt; no error text, page URL or capability. Only
            # the internal code of the hold is logged for the owner.
            code = getattr(exc, "code", None)
            if type(code) is str and re.fullmatch("[A-Z0-9_]{1,60}", code):
                print("AE_DISPATCH_HOLD " + code, flush=True)
            else:
                kind = type(exc).__name__.upper()[:40]
                print("AE_DISPATCH_HOLD EXCEPTION_" + kind, flush=True)
            print("AE_DISPATCH_SIGNATURE " + json.dumps(
                self._snapshot_signature(), sort_keys=True), flush=True)
        return ActivationReceipt(attempt,status)
