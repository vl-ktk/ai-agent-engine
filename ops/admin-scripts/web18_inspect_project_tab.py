"""Inspect only UI-shape booleans of the newly opened owner project tab.

Never send, click, fill or navigate. No text, cookies, profile data or raw
conversation URLs are printed; exact project target is checked locally.
"""

from __future__ import annotations

import json
from pathlib import Path
import runpy


def main() -> None:
    navigation = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_project_navigation")
    navigation["baseline"]()
    funcs = navigation["helpers"]()
    pages = funcs["local_pages"]()
    exact = navigation["project_page"](pages)
    if len(exact) != 1:
        raise RuntimeError("one exact already opened owner project tab required")
    target = funcs["safe_target"](exact[0])
    if target is None:
        raise RuntimeError("owner project tab lacks safe loopback target")
    ui = funcs["probe_ui"](target)
    if not ui["project_route"] or not ui["valid_origin"]:
        raise RuntimeError("owner project route changed; HOLD")
    navigation["baseline"]()
    status = ("PROJECT_EDITOR_VISIBLE" if ui["generic_editor_visible"] else
              "PROJECT_NEW_CHAT_CONTROL_DETECTED" if
              ui["new_chat_named_controls"] or ui["new_chat_testid_controls"]
              or ui["project_new_chat_links"] else
              "PROJECT_LANDING_REQUIRES_UI_REVIEW")
    print("WEB18_PROJECT_UI " + json.dumps({
        "status": status,
        "project_url_validated_not_printed": True,
        "ui": ui,
        "production_unchanged": True,
        "browser_send": False,
        "browser_navigation": False,
        "credentials_or_conversation_read": False,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
