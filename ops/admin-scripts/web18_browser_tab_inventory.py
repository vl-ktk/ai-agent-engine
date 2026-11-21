"""Classify live WEB-18 Chromium tabs without disclosing URL or page text.

Read-only CDP page enumeration on localhost. This distinguishes a project
redirect, home page, auth page or browser error before any UI click/send.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import runpy
from urllib.parse import urlsplit


PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"


def kind(url: str) -> str:
    if type(url) is not str or len(url) > 4096:
        return "unknown"
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "unknown"
    if parsed.scheme in ("about", "chrome", "chrome-error", "devtools"):
        return "browser_internal"
    if parsed.scheme == "https" and parsed.netloc in (
        "auth.openai.com", "auth.chatgpt.com"):
        return "openai_login"
    if parsed.scheme != "https" or parsed.netloc != "chatgpt.com":
        return "other_origin"
    if PROJECT_ID in parsed.path.split("/"):
        return "owner_project_path"
    if parsed.path == "/":
        return "chatgpt_home"
    if re.search(r"/c/[0-9a-f-]{32,36}/?$", parsed.path):
        return "chat_without_project_path"
    if parsed.path.startswith("/g/") or "/g-p-" in parsed.path:
        return "other_project_path"
    if parsed.path.startswith("/auth"):
        return "chatgpt_auth_path"
    return "other_chatgpt_path"


def main() -> None:
    navigation = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    navigation["baseline"]()
    funcs = navigation["helpers"]()
    pages = funcs["local_pages"]()
    if len(pages) > 8:
        raise RuntimeError("unexpected private browser tab count; HOLD")
    output = []
    for page in pages:
        route = kind(page.get("url"))
        ui = None
        safe = funcs["safe_target"](page)
        if safe:
            inspected = funcs["probe_ui"](safe)
            ui = {
                "origin_valid": inspected["valid_origin"],
                "app_root": inspected["app_root_present"],
                "title_chatgpt": inspected["title_chatgpt"],
                "title_challenge": inspected["title_challenge"],
                "editor_visible": inspected["generic_editor_visible"],
                "model_controls": inspected["model_controls"],
                "new_chat_named_controls": inspected["new_chat_named_controls"],
                "new_chat_testid_controls": inspected["new_chat_testid_controls"],
                "project_new_chat_links": inspected["project_new_chat_links"],
                "button_count": inspected["button_count"],
            }
        output.append({"route_kind": route, "ui": ui})
    navigation["baseline"]()
    print("WEB18_TAB_INVENTORY " + json.dumps({
        "status": "PRIVATE_BROWSER_TABS_CLASSIFIED",
        "tabs": output,
        "raw_urls_and_text_not_logged": True,
        "browser_send": False,
        "browser_navigation": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
