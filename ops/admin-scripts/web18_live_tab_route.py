"""Classify existing WEB-18 tab URL structures without revealing their URLs.

No CDP navigation, click, Send, page text, cookies, profile access or browser
state mutation. Read only /json/list metadata from the existing loopback port.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
CHAT_PATH = re.compile(r"/c/[0-9a-f-]{32,36}/?\Z")


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def classify(url: str) -> dict:
    """Only a fixed enum and booleans can leave the host; no actual URL data."""
    result = {"route_kind": "unknown", "owner_project_slug": False,
              "chat_id_suffix": False, "has_query": False,
              "has_fragment": False}
    if type(url) is not str or not 1 <= len(url) <= 4096:
        return result
    try:
        parts = urlsplit(url)
    except ValueError:
        return result
    result["has_query"] = bool(parts.query)
    result["has_fragment"] = bool(parts.fragment)
    if parts.scheme in ("about", "chrome", "chrome-error", "devtools"):
        result["route_kind"] = "browser_internal"
        return result
    if parts.scheme == "https" and parts.netloc in ("auth.openai.com", "auth.chatgpt.com"):
        result["route_kind"] = "openai_auth"
        return result
    if (parts.scheme != "https" or parts.netloc != "chatgpt.com"
            or parts.username is not None or parts.password is not None):
        result["route_kind"] = "other_origin"
        return result
    pieces = parts.path.split("/")
    slug = pieces[2] if len(pieces) > 2 and pieces[1] == "g" else ""
    result["owner_project_slug"] = (slug == PROJECT_ID
                                    or slug.startswith(PROJECT_ID + "-"))
    result["chat_id_suffix"] = CHAT_PATH.search(parts.path) is not None
    if result["owner_project_slug"]:
        result["route_kind"] = ("owner_project_conversation"
                                if result["chat_id_suffix"] else "owner_project_other")
    elif parts.path in ("", "/"):
        result["route_kind"] = "chatgpt_home"
    elif result["chat_id_suffix"]:
        result["route_kind"] = "other_conversation"
    elif parts.path.startswith("/g/"):
        result["route_kind"] = "other_project"
    elif parts.path.startswith("/auth"):
        result["route_kind"] = "chatgpt_auth"
    else:
        result["route_kind"] = "other_chatgpt_path"
    return result


def list_pages() -> list[dict]:
    connection = http.client.HTTPConnection("127.0.0.1", 9222, timeout=8)
    try:
        connection.request("GET", "/json/list")
        response = connection.getresponse()
        payload = response.read(65537)
        if response.status != 200 or len(payload) > 65536:
            raise RuntimeError("untrusted local browser tab metadata; HOLD")
        result = json.loads(payload)
    finally:
        connection.close()
    if type(result) is not list or len(result) > 8:
        raise RuntimeError("unexpected local browser tab count; HOLD")
    if any(type(page) is not dict or type(page.get("type")) is not str
           or type(page.get("url")) is not str for page in result):
        raise RuntimeError("unexpected browser metadata fields; HOLD")
    return result


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner read-only check required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing browser unhealthy; HOLD")
    pages = [classify(page["url"]) for page in list_pages()
             if page["type"] == "page"]
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("existing browser changed during route check; HOLD")
    print("WEB18_LIVE_TAB_ROUTE " + json.dumps({
        "status": "READONLY_TAB_ROUTES_CLASSIFIED", "pages": pages,
        "raw_urls_exported": False, "browser_send": False,
        "browser_navigation": False, "conversation_text_read": False,
        "browser_profile_read": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
