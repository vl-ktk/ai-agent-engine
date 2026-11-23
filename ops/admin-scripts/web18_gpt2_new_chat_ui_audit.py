"""WEB-18 / 7.11: classify the live Project's New chat control before click.

Read-only, owner-scoped Netcup Chrome CDP evaluation. No ChatGPT message
contents, URLs/UUIDs, cookies or credential data exported; no new tabs,
navigation, clicks, sends, DB writers or permission changes. Inspect only
structural presence, relative element location and empty-editor flag.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re

ROOT = Path("/opt/ai-agent-engine")
HERE = Path(__file__).resolve().parent
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "d083a0c5d20c6425754326bdd16a8debd7c9af34"

EXPRESSION = r"""(() => {
 const visible=e=>!!e && e.getClientRects().length>0 &&
   getComputedStyle(e).visibility!=='hidden';
 const root=document.querySelector('main');
 const candidates=[...document.querySelectorAll(
   'button[aria-label="New chat"],a[aria-label="New chat"],' +
   'button[aria-label="Новый чат"],a[aria-label="Новый чат"],' +
   '[data-testid*="new-chat"],[data-testid*="create-chat"]')];
 const uniques=[...new Set(candidates)].filter(visible);
 const scoped=u=>{
   try {
     const x=new URL(u,location.href);
     return x.origin==='https://chatgpt.com' &&
       x.pathname.startsWith(
         '/g/g-p-6afb16c6a7e4819188b93bda33bccf59-');
   } catch (_) {return false;}
 };
 const summary=uniques.slice(0,5).map(e=>{
   const label=(e.getAttribute('aria-label')||'').trim().toLowerCase();
   const testid=(e.getAttribute('data-testid')||'').toLowerCase();
   const href=e.getAttribute('href');
   const near=e.closest('[data-testid*="project"],[id*="project"],' +
     'aside,[role="navigation"],nav');
   return {
      in_main: !!root && root.contains(e),
      in_nav:!!e.closest('nav,[role="navigation"],aside'),
      project_ancestor:!!e.closest('[data-testid*="project"],[id*="project"]'),
      project_href:href!==null && scoped(href),
      outside_href:href!==null && !scoped(href),
      exact_new_label:label==='new chat'||label==='новый чат',
      project_label:label.includes('project')||label.includes('проект'),
      project_testid:testid.includes('project'),
      tag_kind:e.tagName==='BUTTON'?'button':e.tagName==='A'?'link':'other',
      disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true',
      menu_ancestor:!!e.closest('[role="menu"],[role="listbox"]')
   };
 });
 const edits=[...document.querySelectorAll(
   '[contenteditable="true"],textarea,[role="textbox"]')].filter(visible);
 const editor=edits.length===1?edits[0]:null;
 const editors_empty=!!editor &&
  (editor.textContent||'').trim().length===0 &&
  (!('value' in editor)||!String(editor.value||'').trim());
 const project='/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine';
 return {
  project_landing:location.origin==='https://chatgpt.com' &&
    [project,project+'/project'].includes(location.pathname),
  root_present:!!document.querySelector('#__next,#root,#app'),
  main_present:!!root,
  visible_editor_count:Math.min(edits.length,99),
  editor_empty:editors_empty,
  editor_in_main:!!root&&!!editor&&root.contains(editor),
  visible_new_chat_count:Math.min(uniques.length,99),
  controls:summary,
  login_visible:[...document.querySelectorAll(
    '[data-testid="login-button"],a[href*="/auth/login"]')].some(visible),
  challenge_present:!!document.querySelector(
    '#challenge-running,#cf-challenge-running,[id^="cf-chl"]'),
  title_challenge:/just a moment|attention required|checking your browser/i
    .test(document.title)
 };
})()"""


def helper(name: str):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_MISSING")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def shape(raw: object) -> dict:
    """Strict bounded output schema; fail closed if interface has shifted."""
    fields={
        "project_landing", "root_present", "main_present",
        "editor_empty", "editor_in_main", "login_visible",
        "challenge_present", "title_challenge",
    }
    ints={"visible_editor_count", "visible_new_chat_count"}
    item_fields={
        "in_main", "in_nav", "project_ancestor", "project_href",
        "outside_href", "exact_new_label", "project_label",
        "project_testid", "tag_kind", "disabled", "menu_ancestor",
    }
    if (type(raw) is not dict or set(raw)!=fields|ints|{"controls"}
            or any(type(raw[k]) is not bool for k in fields)
            or any(type(raw[k]) is not int or not 0<=raw[k]<=99 for k in ints)
            or type(raw["controls"]) is not list
            or len(raw["controls"])>5
            or len(raw["controls"])!=min(raw["visible_new_chat_count"],5)):
        raise RuntimeError("OWNER_CONTROL_SCHEMA_HOLD")
    for item in raw["controls"]:
        if (type(item) is not dict or set(item)!=item_fields
                or item["tag_kind"] not in ("button","link","other")
                or any(type(item[k]) is not bool
                    for k in item_fields-{"tag_kind"})):
            raise RuntimeError("OWNER_CONTROL_SCHEMA_HOLD")
    return raw


def classify(facts: dict)->str:
    """Never authorize a global-sidebar button to leave the owner Project."""
    a=shape(facts)
    if not(a["project_landing"] and a["root_present"] and
           a["visible_editor_count"]==1 and a["editor_empty"] and
           not a["login_visible"] and not a["challenge_present"]
           and not a["title_challenge"]):
        return "PROJECT_UI_NOT_SAFE_FOR_NEW_CHAT"
    if a["visible_new_chat_count"]!=1:
        return "PROJECT_NEW_CHAT_CONTROL_AMBIGUOUS"
    item=a["controls"][0]
    if item["disabled"] or item["outside_href"] or item["menu_ancestor"]:
        return "PROJECT_NEW_CHAT_CONTROL_UNSAFE"
    if ((item["in_main"] and (item["project_label"]
           or item["project_testid"] or item["project_href"]))
           or (item["project_ancestor"] and
               (item["project_label"] or item["project_testid"]
                or item["project_href"]))):
        return "PROJECT_SCOPED_NEW_CHAT_CONTROL_VERIFIED"
    return "NEW_CHAT_CONTROL_GLOBAL_OR_UNVERIFIED"


def main():
    if (os.geteuid()!=0
            or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_HOLD")
    pre=helper("web18_owner_route_preflight")
    session=helper("web18_verify_browser_session")
    routes=helper("web18_gpt2_candidate_audit")
    verifier=helper("web18_verify_owner_chat_url")
    classify_project=helper("web18_live_tab_route")
    project_url,gpt1_url=pre.pinned_ack()
    config=pre.owner_config()
    if (config.get("owner_id")!="vl-ktk" or
            config.get("project_id")!="ai-agent-engine" or
            routes.PREFIX not in config.get("allowed_url_prefixes",())
            or not pre.service_active("ae-web18-browser.service")
            or not pre.service_active("ae-web18-tunnel.service")):
        raise RuntimeError("OWNER_SCOPE_OR_SERVICE_HOLD")
    pages=session.local_pages()
    found=[p for p in pages
           if classify_project.target_project_url(p.get("url"))]
    chats=[p for p in pages if p.get("url")==gpt1_url]
    if len(found)!=1 or len(chats)!=1 or not verifier.ui_ready(
            session,chats[0]):
        raise RuntimeError("OWNER_PROJECT_OR_GPT1_TAB_HOLD")
    rows=routes.inspect_route_rows()
    if (len(rows)!=1 or rows[0][0]!="gpt1"
            or rows[0][1]!=routes.PROJECT_ID
            or rows[0][2]!=gpt1_url or rows[0][3]!=1):
        raise RuntimeError("OWNER_ROUTE_BASELINE_HOLD")
    target=session.safe_target(found[0])
    if target is None:
        raise RuntimeError("OWNER_PROJECT_CDP_HOLD")
    facts=shape(session.cdp_read_only_evaluate(target,EXPRESSION))
    result={
        "status":classify(facts),
        "controls":facts["controls"],
        "visible_editor_count":facts["visible_editor_count"],
        "visible_new_chat_count":facts["visible_new_chat_count"],
        "project_landing":facts["project_landing"],
        "editor_empty":facts["editor_empty"],
        "editor_in_main":facts["editor_in_main"],
        "read_only":True,
        "browser_navigation":False,
        "browser_click":False,
        "browser_send":False,
        "db_modified":False,
        "private_url_exported":False,
        "tab_count":len(pages),
    }
    print("WEB18_GPT2_NEW_CHAT_UI_AUDIT "+json.dumps(
        result,sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
