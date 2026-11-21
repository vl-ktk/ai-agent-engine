"""Open an extra WEB-18 project tab only after read-only login verification.

Never modifies the home tab, login/profile files, controller, SQLite, models
or conversation; never clicks/fills/sends. No private URL or DOM text is logged.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import time


HERE = Path(__file__).resolve().parent
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def authorize_ui(ui: dict, route: dict) -> bool:
    """These observed facts are a login/UI preflight, not policy attestation."""
    return (route["route_kind"] == "chatgpt_home"
            and ui["valid_origin"] and ui["home_route"]
            and ui["app_root_present"] and ui["main_present"]
            and ui["generic_editor_visible"]
            and ui["current_engine_project_link"]
            and not ui["title_challenge"]
            and not ui["challenge_marker_present"]
            and not ui["login_button_visible"])


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    route = module("web18_live_tab_route")
    helpers = module("web18_verify_browser_session")
    navigation = module("web18_open_project_tab")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner tab operation required")
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium unhealthy; HOLD")
    pages = helpers.local_pages()
    if len(pages) != 1 or route.classify(pages[0].get("url"))["route_kind"] != "chatgpt_home":
        raise RuntimeError("exactly one original ChatGPT home tab required; HOLD")
    original_id = pages[0].get("id")
    original = helpers.safe_target(pages[0])
    if (type(original_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9-]{8,100}", original_id)
            or original is None):
        raise RuntimeError("untrusted original owner CDP target; HOLD")
    ui = helpers.probe_ui(original)  # DOM booleans/counts only, no text.
    authenticated = authorize_ui(ui, route.classify(pages[0]["url"]))
    output = {"original_home_preserved": True,
              "editor_visible_on_home": ui["generic_editor_visible"],
              "owner_sidebar_link_present": ui["current_engine_project_link"],
              "login_ui_preflight_passed": authenticated,
              "project_tab_created": False, "project_ui_ready": False,
              "browser_send": False, "browser_navigation_only_new_tab": False,
              "credentials_or_conversation_read": False,
              "production_unchanged": True}
    if not authenticated:
        browser.baseline()
        if not installer.current_browser_healthy():
            raise RuntimeError("browser changed during auth check; HOLD")
        output["status"] = "LOGIN_UI_HOLD_NO_NAVIGATION"
        print("WEB18_OWNER_PROJECT_TAB " + json.dumps(output, sort_keys=True,
              separators=(",", ":")), flush=True)
        return

    # The only browser mutation: PUT /json/new to the reviewed, fixed project
    # URL, never a conversation. Recheck identity and baseline right before it.
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed before project navigation; HOLD")
    again = helpers.local_pages()
    if (len(again) != 1 or again[0].get("id") != original_id
            or route.classify(again[0].get("url"))["route_kind"] != "chatgpt_home"):
        raise RuntimeError("owner tab inventory changed before navigation; HOLD")
    created = navigation.open_exact_tab()
    new_id = created.get("id")
    if (type(new_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9-]{8,100}", new_id)
            or new_id == original_id or created.get("type") != "page"):
        raise RuntimeError("new project tab identity not verified; HOLD")
    output["project_tab_created"] = True
    output["browser_navigation_only_new_tab"] = True
    for _ in range(20):
        all_pages = helpers.local_pages()
        still_home = any(page.get("id") == original_id
                         and route.classify(page.get("url"))["route_kind"] == "chatgpt_home"
                         for page in all_pages)
        target = next((page for page in all_pages if page.get("id") == new_id), None)
        if not still_home or target is None:
            raise RuntimeError("original or new project tab changed; HOLD")
        parsed = route.classify(target.get("url"))
        if parsed["owner_project_slug"]:
            ws = helpers.safe_target(target)
            if ws is not None:
                project = helpers.probe_ui(ws)
                if (project["valid_origin"] and project["project_route"]
                        and project["generic_editor_visible"]
                        and not project["title_challenge"]):
                    output["project_ui_ready"] = True
                    break
        time.sleep(1)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium changed after navigation; HOLD")
    output["status"] = ("PROJECT_TAB_READY_NO_SEND" if output["project_ui_ready"]
                        else "PROJECT_TAB_OPENED_UI_HOLD")
    print("WEB18_OWNER_PROJECT_TAB " + json.dumps(output, sort_keys=True,
          separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
