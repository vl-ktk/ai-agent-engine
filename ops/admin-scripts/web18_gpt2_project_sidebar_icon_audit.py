"""WEB-18 / 7.11: inspect Project-specific new-chat icon next to sidebar name.

Owner-visible ChatGPT Project UI, structure only. The global New chat
button is not Project-scoped, and fresh Project tabs inherit an unsent draft.
This read-only CDP probe examines only the exact owner Project navigation
row for a separate + / New chat button. It does not click, navigate, send,
read model Output/draft text or write SQLite. No raw titles/labels/URLs
or conversation UUIDs are exported.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
ROOT=Path("/opt/ai-agent-engine")
CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON="d083a0c5d20c6425754326bdd16a8debd7c9af34"
PID="g-p-6afb16c6a7e4819188b93bda33bccf59"

EXPRESSION=r"""(() => {
 const id='g-p-6afb16c6a7e4819188b93bda33bccf59';
 const slug=id+'-ai-agent-engine';
 const shown=e=>!!e&&e.getClientRects().length>0&&
   getComputedStyle(e).visibility!=='hidden';
 const projectLink=a=>{
  try {
    const u=new URL(a.href,location.href);
    return u.origin==='https://chatgpt.com' &&
      (u.pathname==='/g/'+slug ||
       u.pathname==='/g/'+slug+'/project') &&
      !u.hash;
  } catch (_) {return false;}
 };
 const links=[...document.querySelectorAll('a[href]')]
   .filter(a=>projectLink(a)&&shown(a));
 const uniqueControls=new Set();
 let rowCandidateCounts=[];
 let nearestDepths=[];
 for (const link of links.slice(0,5)){
  let parent=link.parentElement;
  for(let depth=1;depth<=4&&parent;depth++,parent=parent.parentElement){
    const children=[...parent.querySelectorAll('button,[role="button"]')]
      .filter(e=>shown(e)&&!link.contains(e));
    if(children.length>0&&children.length<=8){
      nearestDepths.push(depth);
      rowCandidateCounts.push(children.length);
      for(const c of children)uniqueControls.add(c);
      break;
    }
  }
 }
 const controls=[...uniqueControls].slice(0,8).map(el=>{
  const label=(el.getAttribute('aria-label')||'').toLowerCase();
  const title=(el.getAttribute('title')||'').toLowerCase();
  const testid=(el.getAttribute('data-testid')||'').toLowerCase();
  const icons=[...el.querySelectorAll('svg')];
  const iconNames=icons.map(svg=>
    [svg.getAttribute('data-lucide')||'',
     svg.getAttribute('class')||''].join(' ').toLowerCase());
  const pathData=icons.flatMap(svg=>
    [...svg.querySelectorAll('path')].map(p=>p.getAttribute('d')||''));
  const plusShape=pathData.some(d=>
    /M12\s*5\s*v14/i.test(d) ||
    /M5\s*12\s*h14/i.test(d) ||
    /M12\s+4\s*v16/i.test(d));
  const plusIcon=iconNames.some(name=>/(^|[^a-z])plus([^a-z]|$)/.test(name))
    ||plusShape;
  const menuIcon=iconNames.some(name=>
    /ellipsis|more-horizontal|more-vertical/i.test(name));
  const text=label+' '+title+' '+testid;
  const newChatHint=/new.{0,10}chat|chat.{0,10}new|нов.{0,12}чат/.test(text);
  const projectHint=/project|проект/.test(text);
  const globalHint=/global|quick.chat/.test(text);
  const menuHint=/more|options|menu|ещё|меню/.test(text);
  return {
    button:el.tagName==='BUTTON'||el.getAttribute('role')==='button',
    plus_icon:plusIcon,
    menu_icon:menuIcon,
    new_chat_hint:newChatHint,
    project_hint:projectHint,
    global_hint:globalHint,
    menu_hint:menuHint,
    disabled:!!el.disabled||el.getAttribute('aria-disabled')==='true',
    links_to_project:!!el.getAttribute('href')&&projectLink(el),
    in_nav:!!el.closest('nav,[role="navigation"],aside')
  };
 });
 return {
  owner_project_link_count:Math.min(99,links.length),
  project_navigation_present:links.length>0,
  navigation_role_present:!!document.querySelector('nav,[role="navigation"],aside'),
  candidate_count:Math.min(99,uniqueControls.size),
  nearest_depths:nearestDepths.slice(0,5),
  row_candidate_counts:rowCandidateCounts.slice(0,5),
  controls
 };
})()"""


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def schema(facts):
    keys={"owner_project_link_count","project_navigation_present",
          "navigation_role_present","candidate_count",
          "nearest_depths","row_candidate_counts","controls"}
    controls={
        "button","plus_icon","menu_icon","new_chat_hint",
        "project_hint","global_hint","menu_hint","disabled",
        "links_to_project","in_nav",
    }
    if (type(facts) is not dict or set(facts)!=keys
            or any(type(facts[k]) is not bool
                   for k in ("project_navigation_present","navigation_role_present"))
            or any(type(facts[k]) is not int or not 0<=facts[k]<=99
                   for k in ("owner_project_link_count","candidate_count"))
            or type(facts["nearest_depths"]) is not list
            or type(facts["row_candidate_counts"]) is not list
            or type(facts["controls"]) is not list
            or len(facts["nearest_depths"])>5
            or len(facts["row_candidate_counts"])!=len(facts["nearest_depths"])
            or len(facts["controls"])!=min(facts["candidate_count"],8)
            or any(type(v) is not int or not 1<=v<=4
                   for v in facts["nearest_depths"])
            or any(type(v) is not int or not 1<=v<=8
                   for v in facts["row_candidate_counts"])):
        raise RuntimeError("OWNER_PROJECT_ROW_SCHEMA_HOLD")
    for item in facts["controls"]:
        if type(item) is not dict or set(item)!=controls or any(
                type(item[field]) is not bool for field in controls):
            raise RuntimeError("OWNER_PROJECT_ROW_SCHEMA_HOLD")
    return facts


def candidate_status(facts):
    result=schema(facts)
    if result["owner_project_link_count"]!=1:
        return "OWNER_PROJECT_ROW_AMBIGUOUS"
    # Accept only controls in the immediate Project navigation row, never
    # global sidebar buttons several ancestor levels away.
    if (result["nearest_depths"]!=[1] and
            result["nearest_depths"]!=[2]) or (
            result["row_candidate_counts"] and
            result["row_candidate_counts"][0]>3):
        return "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED"
    candidates=[
        item for item in result["controls"]
        if item["button"] and not item["disabled"]
        and not item["global_hint"] and not item["menu_hint"]
        and not item["menu_icon"]
        and (item["plus_icon"] or item["new_chat_hint"])
        and item["in_nav"]
    ]
    if len(candidates)==1:
        return "PROJECT_ROW_NEW_CHAT_ICON_CANDIDATE"
    return "OWNER_PROJECT_NEW_CHAT_CONTROL_NOT_VERIFIED"


def main():
    if (os.geteuid()!=0
            or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_HOLD")
    pre=helper("web18_owner_route_preflight")
    audit=helper("web18_gpt2_candidate_audit")
    session=helper("web18_verify_browser_session")
    verify=helper("web18_verify_owner_chat_url")
    route=helper("web18_live_tab_route")
    config=pre.owner_config()
    _,gpt1=pre.pinned_ack()
    pages=session.local_pages()
    gpt1_tabs=[p for p in pages if p.get("url")==gpt1]
    project=[p for p in pages if route.target_project_url(p.get("url"))]
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or audit.PREFIX not in config.get("allowed_url_prefixes",())
            or audit.inspect_route_rows()!=[("gpt1",PID,gpt1,1)]
            or not pre.service_active("ae-web18-browser.service")
            or not pre.service_active("ae-web18-tunnel.service")
            or len(gpt1_tabs)!=1 or len(project)!=1
            or not verify.ui_ready(session,gpt1_tabs[0])
            or not verify.ui_ready(session,project[0])):
        raise RuntimeError("OWNER_PROJECT_ROW_PREFLIGHT_HOLD")
    target=session.safe_target(project[0])
    if target is None:
        raise RuntimeError("OWNER_PROJECT_CDP_HOLD")
    facts=schema(session.cdp_read_only_evaluate(target,EXPRESSION))
    print("WEB18_GPT2_PROJECT_SIDEBAR_ICON_AUDIT "+json.dumps({
        "status":candidate_status(facts),
        **facts,
        "read_only":True,"browser_send":False,
        "browser_click":False,"browser_navigation":False,
        "model_output_read":False,"sqlite_modified":False,
        "private_urls_exported":False,"services_changed":False,
    },sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
