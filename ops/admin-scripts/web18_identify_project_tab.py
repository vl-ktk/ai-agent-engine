"""Identify the owner's exact ChatGPT project from a live sidebar link.

Privacy boundary: all URLs stay in Chromium. Only booleans and bounded counts
leave Runtime.evaluate; no page text, conversation, credentials or clicks.
"""

from __future__ import annotations

import json
from pathlib import Path
import runpy


PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"


def expression() -> str:
    return """(() => {
      const id = 'g-p-6afb16c6a7e4819188b93bda33bccf59';
      const ownerPrefix = '/g/' + id;
      const paths = [...document.querySelectorAll('a[href*="' + id + '"]')]
        .map(a => { try { return new URL(a.href); } catch { return null; } })
        .filter(u => !!u && u.origin === 'https://chatgpt.com' &&
          (u.pathname === ownerPrefix ||
           u.pathname.startsWith(ownerPrefix + '-') ||
           u.pathname.startsWith(ownerPrefix + '/')));
      const here = location.origin === 'https://chatgpt.com' ?
        location.pathname : '';
      const owned = here === ownerPrefix ||
        here.startsWith(ownerPrefix + '-') || here.startsWith(ownerPrefix + '/');
      return {
        trusted_origin: location.origin === 'https://chatgpt.com',
        sidebar_owner_link_found: paths.length > 0,
        sidebar_owner_link_count: Math.min(99, paths.length),
        sidebar_owner_link_project_suffix: paths.some(
          u => u.pathname.endsWith('/project')),
        current_tab_owner_prefix: owned,
        current_tab_link_path_exact: paths.some(u => u.pathname === here),
        current_tab_link_path_child: paths.some(u =>
          here.startsWith(u.pathname + '/')),
        current_tab_is_home: here === '/',
        current_tab_project_suffix: here.endsWith('/project'),
        current_tab_has_slug: owned && here.startsWith(ownerPrefix + '-'),
        visible_editor: [...document.querySelectorAll(
          '[contenteditable="true"][role="textbox"]')].some(e =>
            e.getClientRects().length > 0 &&
            getComputedStyle(e).visibility !== 'hidden'),
        title_challenge: /just a moment|attention required|checking your browser/i
          .test(document.title)
      };
    })()"""


def validate(value) -> dict:
    bool_fields = {
        "trusted_origin", "sidebar_owner_link_found",
        "sidebar_owner_link_project_suffix", "current_tab_owner_prefix",
        "current_tab_link_path_exact", "current_tab_link_path_child",
        "current_tab_is_home", "current_tab_project_suffix",
        "current_tab_has_slug", "visible_editor", "title_challenge"}
    if (type(value) is not dict or set(value) !=
            bool_fields | {"sidebar_owner_link_count"}
            or any(type(value[k]) is not bool for k in bool_fields)
            or type(value["sidebar_owner_link_count"]) is not int
            or not 0 <= value["sidebar_owner_link_count"] <= 99):
        raise RuntimeError("invalid privacy-bounded project comparison")
    return value


def main() -> None:
    navigation = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    navigation["baseline"]()
    functions = navigation["helpers"]()
    tabs = functions["local_pages"]()
    if len(tabs) > 8:
        raise RuntimeError("unexpected number of browser tabs; HOLD")
    results = []
    for tab in tabs:
        target = functions["safe_target"](tab)
        if target:
            value = functions["cdp_read_only_evaluate"](target, expression())
            results.append(validate(value))
    navigation["baseline"]()
    confirmed = any(e["current_tab_owner_prefix"] and e["visible_editor"]
                    and e["trusted_origin"] and not e["title_challenge"]
                    for e in results)
    print("WEB18_PROJECT_IDENTITY " + json.dumps({
        "status": "OWNER_PROJECT_EDITOR_VERIFIED" if confirmed else
                  "OWNER_PROJECT_NOT_YET_VERIFIED",
        "tabs": results,
        "raw_urls_and_page_content_not_logged": True,
        "browser_send": False,
        "browser_navigation": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
