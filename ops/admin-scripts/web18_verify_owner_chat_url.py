"""WEB-18: owner-scoped disposable ChatGPT chat URL verification on Netcup.

The owner supplied the exact two private URLs via the authenticated MCP
MessageBus, not GitHub. A read-only SQLite connection retrieves one pinned,
unexpired notice. This script opens at most ONE new Chromium tab after
checking the already logged-in Project tab. No prompts, clicks, chat text,
cookies, auth tokens, database writes, or production service changes.
Only finite booleans/status codes leave the host.
"""
from __future__ import annotations

import http.client
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import quote, urlsplit
from uuid import UUID
from hashlib import sha256


HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
DB = Path("/var/lib/ai-agent-engine/web18-mcp/tasks.sqlite")
EXPECTED_CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
EXPECTED_ADDON = "58fb7bfd780040ed4448f668a3c45f48f46da2c4"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PROJECT_PREFIX = "/g/" + PROJECT_ID + "-ai-agent-engine"
EXPECTED_CHAT_ID_SHA256 = "fd2b8aaee4ed61c175d8e63cccead00ed6874353d5caaa0ec192640f41ac2128"
MESSAGE_ID = "msg_541a5a3ce7b84d618d3071b0d3c32dcd"
MESSAGE_REQUEST_ID = "web18_owner_urls_20261123_001"
PORT = 9222


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("LOCAL_VERIFIER_UNAVAILABLE")
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def baseline() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED_CORE
            or not re.fullmatch("[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") !=
            "releases/" + EXPECTED_CORE
            or os.readlink(ROOT / "web18-mcp/current") !=
            "releases/" + EXPECTED_ADDON):
        raise RuntimeError("OWNER_RELEASE_PIN_HOLD")
    browser = module("web18_persistent_chromium")
    browser.baseline()
    if not module("web18_install_reboot_autostart").current_browser_healthy():
        raise RuntimeError("OWNER_BROWSER_NOT_HEALTHY")


def validate_owner_urls(body: object) -> tuple[str, str]:
    """Strict server-held URL values, not any arbitrary ChatGPT route."""
    if type(body) is not str or len(body.encode("utf-8")) > 1024:
        raise RuntimeError("OWNER_URL_PAYLOAD_INVALID")
    try:
        data = json.loads(body)
        if (type(data) is not dict or set(data) !=
                {"intent", "project_url", "chat_url"}
                or data["intent"] != "WEB18_OWNER_VERIFY_URLS"):
            raise ValueError("not the owner verification payload")
        project_url, chat_url = data["project_url"], data["chat_url"]
        if (type(project_url) is not str or type(chat_url) is not str
                or len(project_url) > 240 or len(chat_url) > 240):
            raise ValueError("invalid URL shape")
        project = urlsplit(project_url)
        chat = urlsplit(chat_url)
        for parsed in (project, chat):
            if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                    or parsed.username is not None
                    or parsed.password is not None
                    or parsed.fragment):
                raise ValueError("untrusted private URL origin")
        if (project.path != PROJECT_PREFIX + "/project"
                or project.query != "utm_source=chatgpt.com"
                or chat.query
                or not chat.path.startswith(PROJECT_PREFIX + "/c/")):
            raise ValueError("untrusted owner Project/Chat route")
        chat_id = chat.path.removeprefix(PROJECT_PREFIX + "/c/")
        if (str(UUID(chat_id)) != chat_id
                or sha256(chat_id.encode("ascii")).hexdigest() !=
                EXPECTED_CHAT_ID_SHA256):
            raise ValueError("unexpected owner conversation identity")
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise RuntimeError("OWNER_URL_PAYLOAD_INVALID") from None
    return project_url, chat_url


def read_owner_urls() -> tuple[str, str]:
    """Query only the previously supplied owner notice from the MCP DB."""
    path = "file:" + quote(str(DB), safe="/") + "?mode=ro"
    try:
        with closing(sqlite3.connect(path, uri=True, timeout=5)) as db:
            db.execute("PRAGMA query_only=ON")
            rows = db.execute(
                """SELECT body,sender_id,recipient_id,kind,expires_at,acked_at
                   FROM ae_agent_messages
                   WHERE message_id=? AND request_id=?""",
                (MESSAGE_ID, MESSAGE_REQUEST_ID)).fetchall()
        if (len(rows) != 1 or rows[0][1:4] !=
                ("gpt1", "gpt2", "notice")
                or rows[0][5] is not None or
                not isinstance(rows[0][4], (int, float)) or
                rows[0][4] <= time.time()):
            raise RuntimeError("OWNER_NOTICE_NOT_AVAILABLE")
        return validate_owner_urls(rows[0][0])
    except (sqlite3.Error, OSError):
        raise RuntimeError("OWNER_NOTICE_READ_HOLD") from None


def ui_ready(helper, page: dict) -> bool:
    target = helper.safe_target(page)
    if target is None:
        return False
    try:
        observed = helper.probe_ui(target)
    except Exception:
        return False
    return bool(
        observed["valid_origin"] and observed["app_root_present"]
        and (observed["composer_visible"] or observed["generic_editor_visible"])
        and not observed["login_button_visible"]
        and not observed["title_challenge"]
        and not observed["challenge_marker_present"]
        and not observed["auth_route"])


def open_one_chat_tab(url: str) -> str:
    """A single CDP new-tab operation, no click/fill/Send and no retries."""
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    try:
        conn.request("PUT", "/json/new?" + quote(url, safe=""))
        response = conn.getresponse()
        raw = response.read(16385)
        if response.status != 200 or len(raw) > 16384:
            raise RuntimeError("OWNER_NEW_TAB_DENIED")
        payload = json.loads(raw)
        tab_id = payload.get("id") if type(payload) is dict else None
        if (type(tab_id) is not str
                or not re.fullmatch("[A-Za-z0-9-]{8,100}", tab_id)
                or payload.get("type") != "page"):
            raise RuntimeError("OWNER_NEW_TAB_UNVERIFIED")
        return tab_id
    except (OSError, ValueError, http.client.HTTPException):
        raise RuntimeError("OWNER_NEW_TAB_DENIED") from None
    finally:
        conn.close()


def main() -> None:
    baseline()
    project_url, chat_url = read_owner_urls()
    helpers = module("web18_verify_browser_session")
    pages = helpers.local_pages()
    if not 1 <= len(pages) <= 32:
        raise RuntimeError("OWNER_TABS_UNEXPECTED")
    route = module("web18_live_tab_route")
    project = [p for p in pages if route.target_project_url(p.get("url"))]
    if len(project) != 1 or not ui_ready(helpers, project[0]):
        raise RuntimeError("OWNER_PROJECT_EDITOR_NOT_VERIFIED")
    previous = {p.get("id"): p.get("url") for p in pages}
    if any(type(key) is not str or type(value) is not str
           for key, value in previous.items()) or len(previous) != len(pages):
        raise RuntimeError("OWNER_TABS_UNVERIFIED")
    existing = [p for p in pages if p.get("url") == chat_url]
    if len(existing) > 1:
        raise RuntimeError("OWNER_CHAT_TAB_AMBIGUOUS")
    opened = False
    if existing:
        tab_id = existing[0]["id"]
    else:
        baseline()
        again = helpers.local_pages()
        if {p.get("id"): p.get("url") for p in again} != previous:
            raise RuntimeError("OWNER_TABS_CHANGED_BEFORE_NAV")
        tab_id = open_one_chat_tab(chat_url)
        if tab_id in previous:
            raise RuntimeError("NEW_TAB_COLLIDES_WITH_EXISTING")
        opened = True

    verified = False
    target_found = False
    old_tabs_preserved = True
    for _ in range(25):
        current = helpers.local_pages()
        by_id = {p.get("id"): p for p in current}
        if any(by_id.get(key, {}).get("url") != value
               for key, value in previous.items()):
            old_tabs_preserved = False
            break
        target = by_id.get(tab_id)
        if target is not None:
            target_found = True
            # Only one exact owner Project conversation URL is acceptable.
            if target.get("url") == chat_url and ui_ready(helpers, target):
                verified = True
                break
        time.sleep(1)

    baseline()
    result = {
        "status": ("OWNER_PROJECT_CHAT_URL_EDITOR_VERIFIED" if verified and
                   old_tabs_preserved else "OWNER_CHAT_URL_UI_HOLD"),
        "project_url_was_verified": True,
        "chat_tab_opened": opened,
        "exact_chat_url_verified": verified,
        "target_tab_still_present": target_found,
        "original_tabs_preserved": old_tabs_preserved,
        "browser_send": False,
        "browser_navigation_only_new_tab": opened,
        "private_links_exported": False,
        "conversation_text_read": False,
        "credentials_read": False,
        "working_sqlite_modified": False,
        "production_unchanged": True,
    }
    print("WEB18_OWNER_URLS " + json.dumps(
        result, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
