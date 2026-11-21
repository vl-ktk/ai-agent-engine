"""Inventory only model/effort controls in the existing WEB-18 project tab.

No menus opened, browser actions, chat text, draft text, secrets, cookies,
profile reads, messages, controller promotion or production data changes.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
FIELDS_BOOL = {"valid_origin", "owner_project_route", "challenge_visible",
               "model_is_effort_candidate"}
FIELDS_COUNT = {"model_count", "effort_count", "distinct_effort_count", "editor_count",
                "project_link_count", "message_count"}
FIELDS_TEXT = {"model_label", "model_aria", "model_testid", "effort_label",
               "effort_aria", "effort_testid", "project_label"}


def expression() -> str:
    return r'''(() => {
      const id='g-p-6afb16c6a7e4819188b93bda33bccf59';
      const prefix='/g/'+id;
      const owner=location.origin==='https://chatgpt.com' &&
        (location.pathname===prefix || location.pathname.startsWith(prefix+'-') ||
         location.pathname.startsWith(prefix+'/'));
      const shown=e=>!!e && e.getClientRects().length>0 &&
        getComputedStyle(e).visibility!=='hidden';
      const safe=s=>typeof s==='string' && s.length<=80 &&
        /^[A-Za-z0-9 ._+:/-]*$/.test(s.trim()) ? s.trim() : null;
      const visibleModel=[...document.querySelectorAll(
        'button[data-testid*="model"],button[aria-label*="model"]')].filter(shown);
      const model=visibleModel.length===1 ? visibleModel[0] : null;
      const buttons=[...document.querySelectorAll('button')].filter(shown);
      const text=b=>(b.innerText||'').trim();
      const efforts=buttons.filter(b=>
        /reasoning|thinking time|effort/i.test(b.getAttribute('aria-label')||'') ||
        /reasoning|thinking|effort/i.test(b.getAttribute('data-testid')||'') ||
        /^(instant|thinking|extended thinking|auto|standard|advanced)$/i.test(text(b)));
      const effort=efforts.length===1 ? efforts[0] : null;
      const independentEfforts=efforts.filter(e=>e!==model);
      const projectLinks=[...document.querySelectorAll('a[href*="'+id+'"]')]
        .filter(shown);
      const project=projectLinks.length===1 ? projectLinks[0] : null;
      return {
        valid_origin:location.origin==='https://chatgpt.com',
        owner_project_route:owner,
        challenge_visible:/just a moment|attention required|checking your browser/i
          .test(document.title),
        model_count:Math.min(99,visibleModel.length),
        model_label:model ? safe(text(model)) : null,
        model_aria:model ? safe(model.getAttribute('aria-label')) : null,
        model_testid:model ? safe(model.getAttribute('data-testid')) : null,
        effort_count:Math.min(99,efforts.length),
        model_is_effort_candidate:!!model && efforts.includes(model),
        distinct_effort_count:Math.min(99,independentEfforts.length),
        effort_label:effort ? safe(text(effort)) : null,
        effort_aria:effort ? safe(effort.getAttribute('aria-label')) : null,
        effort_testid:effort ? safe(effort.getAttribute('data-testid')) : null,
        project_link_count:Math.min(99,projectLinks.length),
        project_label:project ? safe(text(project)) : null,
        editor_count:Math.min(99,document.querySelectorAll(
          '[contenteditable="true"][role="textbox"]').length),
        message_count:Math.min(99,document.querySelectorAll(
          '[data-message-author-role="assistant"],[data-message-author-role="user"]').length)
      };
    })()'''


def validate(value) -> dict:
    if (type(value) is not dict or set(value) !=
            FIELDS_BOOL | FIELDS_COUNT | FIELDS_TEXT
            or any(type(value[name]) is not bool for name in FIELDS_BOOL)
            or any(type(value[name]) is not int or not 0 <= value[name] <= 99
                   for name in FIELDS_COUNT)
            or any(value[name] is not None and
                   (type(value[name]) is not str or len(value[name]) > 80
                    or re.fullmatch(r"[A-Za-z0-9 ._+:/-]*", value[name]) is None)
                   for name in FIELDS_TEXT)):
        raise RuntimeError("unsafe model-control metadata from Chromium; HOLD")
    return value


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    route = module("web18_live_tab_route")
    helper = module("web18_verify_browser_session")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner UI inventory required")
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium unhealthy; HOLD")
    pages = helper.local_pages()
    if len(pages) > 8:
        raise RuntimeError("unexpected number of browser tabs; HOLD")
    targets = [page for page in pages
               if route.classify(page.get("url"))["owner_project_slug"]]
    if len(targets) != 1:
        raise RuntimeError("exactly one owner project tab required; HOLD")
    ws = helper.safe_target(targets[0])
    if ws is None:
        raise RuntimeError("untrusted owner project CDP target; HOLD")
    result = validate(helper.cdp_read_only_evaluate(ws, expression()))
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium changed during model inventory; HOLD")
    ready = (result["valid_origin"] and result["owner_project_route"]
             and result["model_count"] == 1 and result["editor_count"] == 1
             and not result["challenge_visible"])
    print("WEB18_MODEL_UI_READONLY " + json.dumps({
        "status": "VISIBLE_MODEL_CONTROL_FOUND" if ready else "MODEL_UI_HOLD",
        "ui": result, "effort_selected_verified": False,
        "independent_effort_control_present": result["distinct_effort_count"] > 0,
        "conversation_pinned": False, "browser_send": False,
        "browser_navigation": False, "conversation_text_read": False,
        "browser_profile_read": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
