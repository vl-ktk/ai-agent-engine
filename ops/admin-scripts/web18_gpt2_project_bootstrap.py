"""WEB-18: restore one owner Project landing tab, without a model Send.

Owner-approved one-tab operation on live Netcup. Existing gpt1 route is the
sole registered chat. No other project conversation was visible in the
read-only audit. Reopen only the previously owner-pinned Project URL in a
NEW Chromium tab if no ready pinned Project tab exists. Never alter old
tabs, ChatGPT messages, tokens, browser profile or TaskInbox SQLite.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import time

HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "d083a0c5d20c6425754326bdd16a8debd7c9af34"


def helper(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_MISSING")
    item = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(item)
    return item


def baseline():
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + CORE
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON):
        raise RuntimeError("OWNER_RELEASE_CHANGED_HOLD")
    readiness = helper("web18_owner_route_preflight")
    if not (readiness.service_active("ae-web18-browser.service")
            and readiness.service_active("ae-web18-tunnel.service")):
        raise RuntimeError("OWNER_SERVICE_HOLD")


def inventory(pages):
    if (type(pages) is not list or not 1 <= len(pages) <= 31
            or any(type(p) is not dict or type(p.get("id")) is not str
                   or type(p.get("url")) is not str
                   for p in pages)):
        raise RuntimeError("OWNER_TAB_INVENTORY_HOLD")
    rows = {p["id"]: p["url"] for p in pages}
    if len(rows) != len(pages):
        raise RuntimeError("OWNER_TAB_DUPLICATE_HOLD")
    return rows


def read_ui(helper_module, verifier, page):
    """Untrusted DOM structure, no text. Only input for an explicit HOLD."""
    try:
        target = helper_module.safe_target(page)
        if target is None:
            return None
        ui = helper_module.probe_ui(target)
        if (type(ui) is not dict or
                any(type(ui.get(key)) is not bool for key in (
                    "valid_origin","project_route","app_root_present",
                    "generic_editor_visible","composer_visible","auth_route",
                    "title_challenge","challenge_marker_present",
                    "login_button_visible"
                ))):
            return None
        ready = (ui["valid_origin"] and ui["project_route"]
                 and ui["app_root_present"]
                 and (ui["generic_editor_visible"] or ui["composer_visible"])
                 and not any(ui[key] for key in (
                     "auth_route","title_challenge",
                     "challenge_marker_present","login_button_visible"
                 )))
        return {
            "ready": bool(ready),
            "origin_valid": ui["valid_origin"],
            "project_route": ui["project_route"],
            "app_root_present": ui["app_root_present"],
            "editor_visible": bool(ui["generic_editor_visible"]
                                   or ui["composer_visible"]),
            "login_detected": bool(ui["login_button_visible"] or ui["auth_route"]),
            "challenge_detected": bool(ui["title_challenge"]
                                       or ui["challenge_marker_present"]),
            "named_new_chat_controls": min(int(ui.get("new_chat_named_controls", 0)), 99),
            "testid_new_chat_controls": min(int(ui.get("new_chat_testid_controls", 0)), 99),
            "project_new_chat_links": min(int(ui.get("project_new_chat_links", 0)), 99),
        }
    except Exception:
        return None


def main():
    baseline()
    previous = helper("web18_owner_route_preflight")
    verification = helper("web18_verify_owner_chat_url")
    session = helper("web18_verify_browser_session")
    route_audit = helper("web18_gpt2_candidate_audit")
    project, gpt1 = previous.pinned_ack()
    config = previous.owner_config()
    if (config.get("owner_id") != "vl-ktk" or
            config.get("project_id") != "ai-agent-engine" or
            route_audit.PREFIX not in config.get("allowed_url_prefixes", ())):
        raise RuntimeError("OWNER_PROJECT_POLICY_HOLD")
    pages = session.local_pages()
    original = inventory(pages)
    if len([p for p in pages if p["url"] == gpt1]) != 1:
        raise RuntimeError("OWNER_GPT1_TAB_HOLD")
    gpt1_page = next(p for p in pages if p["url"] == gpt1)
    if not verification.ui_ready(session, gpt1_page):
        raise RuntimeError("OWNER_GPT1_AUTH_HOLD")
    rows = route_audit.inspect_route_rows()
    summary = route_audit.classify(
        pages, rows, gpt1, project,
        lambda p: verification.ui_ready(session,p),
    )
    if (summary["registered_owner_routes"] != 1 or
            not summary["gpt1_route_registered"] or
            summary["gpt2_route_registered"] or
            summary["unregistered_project_chat_tabs"]):
        raise RuntimeError("OWNER_GPT2_ROUTE_BASELINE_HOLD")

    # A Project tab can have a changed UTM query or canonical URL. The
    # verified route binder requires exactly ONE Project tab: never create
    # a duplicate simply because the old one lacks a visible editor.
    route = helper("web18_live_tab_route")
    existing = [p for p in pages
                if route.target_project_url(p["url"])]
    if len(existing) > 1:
        raise RuntimeError("OWNER_PROJECT_TAB_AMBIGUOUS_HOLD")
    if existing:
        known = read_ui(session, verification, existing[0])
        ready = bool(known and known["ready"])
        receipt = {
            "status": ("PROJECT_TAB_ALREADY_READY" if ready
                       else "EXISTING_PROJECT_UI_HOLD_NO_NEW_TAB"),
            "new_tab_created": False,
            "project_ui_ready": ready,
            "original_tabs_preserved": True,
            "named_new_chat_controls": (known or {}).get(
                "named_new_chat_controls", 0),
            "testid_new_chat_controls": (known or {}).get(
                "testid_new_chat_controls", 0),
            "project_new_chat_links": (known or {}).get(
                "project_new_chat_links", 0),
            "origin_valid": (known or {}).get("origin_valid", False),
            "project_route": (known or {}).get("project_route", False),
            "app_root_present": (known or {}).get("app_root_present", False),
            "editor_visible": (known or {}).get("editor_visible", False),
            "login_detected": (known or {}).get("login_detected", False),
            "challenge_detected": (known or {}).get("challenge_detected", False),
        }
        receipt.update(browser_send=False, browser_model_invoked=False,
                       sqlite_modified=False, private_urls_exported=False)
        print("WEB18_GPT2_PROJECT_BOOTSTRAP "+json.dumps(
            receipt, sort_keys=True, separators=(",", ":")), flush=True)
        return

    baseline()
    if inventory(session.local_pages()) != original:
        raise RuntimeError("OWNER_TAB_CHANGED_BEFORE_NEW_TAB_HOLD")

    # Only mutate Chromium by creating ONE new exact owner Project tab.
    # Reuse the previously reviewed CDP /json/new helper; never pass URLs to
    # logs and never issue any input to the ChatGPT prompt.
    new_id = verification.open_one_chat_tab(project)
    if type(new_id) is not str or new_id in original:
        raise RuntimeError("OWNER_NEW_TAB_UNVERIFIED")
    result = {"status":"NEW_PROJECT_TAB_UI_HOLD",
              "new_tab_created":True, "project_ui_ready":False,
              "original_tabs_preserved":False,
              "named_new_chat_controls":0,"testid_new_chat_controls":0,
              "project_new_chat_links":0,
              "origin_valid":False,"project_route":False,
              "app_root_present":False,"editor_visible":False,
              "login_detected":False,"challenge_detected":False}
    for _ in range(25):
        current_pages = session.local_pages()
        current = {p.get("id"):p for p in current_pages
                   if type(p) is dict}
        if any(current.get(x,{}).get("url") != url
               for x,url in original.items()):
            raise RuntimeError("ORIGINAL_OWNER_TAB_CHANGED_HOLD")
        result["original_tabs_preserved"] = True
        candidate = current.get(new_id)
        if candidate is not None and candidate.get("url") == project:
            facts = read_ui(session, verification, candidate)
            if facts and facts["ready"]:
                result.update({
                    "status":"ONE_OWNER_PROJECT_TAB_READY",
                    "project_ui_ready":True,
                    **{k:v for k,v in facts.items() if k != "ready"},
                })
                break
        time.sleep(.5)

    # The source/owner browser must still be healthy after our one operation.
    baseline()
    result.update(browser_send=False, browser_model_invoked=False,
                  sqlite_modified=False, private_urls_exported=False,
                  other_tabs_not_navigated=True)
    print("WEB18_GPT2_PROJECT_BOOTSTRAP "+json.dumps(
        result,sort_keys=True,separators=(",", ":")),flush=True)


if __name__ == "__main__":
    main()
