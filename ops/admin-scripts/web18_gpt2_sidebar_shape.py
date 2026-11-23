"""WEB-18: owner-only read-only examination of Project sidebar render state.

The previous URL-based audit found ZERO visible Project anchors, although
the owner Project tab/editor was verified. This checks whether the exact
KNOWN Project title is represented by a non-anchor sidebar element or the
sidebar is collapsed. It exports only counts and booleans, never text,
chat URLs, user content, cookies, tokens or images. No clicks or writes.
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
 const projectTitle='AI Agent Engine';
 const shown=e=>!!e&&e.getClientRects().length>0&&
  getComputedStyle(e).visibility!=='hidden';
 const navs=[...document.querySelectorAll('nav,aside,[role="navigation"]')];
 const visibleNavs=navs.filter(shown);
 const allLinks=[...document.querySelectorAll('a[href]')];
 const relevantLinks=allLinks.filter(e=>
    (e.getAttribute('href')||'').includes(id));
 const navElements=navs.flatMap(root=>
  [...root.querySelectorAll('*')]).filter(e=>shown(e));
 const textMatches=[...new Set(navElements.filter(e=>
  e.children.length===0&&(e.textContent||'').trim()===projectTitle))];
 const exactTitles=textMatches.slice(0,8);
 const candidates=[];
 const controlsNearText=[];
 for(const el of exactTitles){
  let parent=el;
  for(let depth=1;depth<=4;depth++){
   parent=parent.parentElement;
   if(!parent)break;
   const buttons=[...parent.querySelectorAll('button,[role="button"]')]
    .filter(e=>shown(e)&&!e.contains(el));
   if(buttons.length&&buttons.length<=8){
    controlsNearText.push(Math.min(99,buttons.length));
    for(const b of buttons){
      const name=(b.getAttribute('aria-label')||'').toLowerCase();
      const title=(b.getAttribute('title')||'').toLowerCase();
      const tid=(b.getAttribute('data-testid')||'').toLowerCase();
      const svgs=[...b.querySelectorAll('svg')];
      const shape=svgs.some(svg=>{
       const val=((svg.getAttribute('class')||'')+' '+
        (svg.getAttribute('data-lucide')||'')).toLowerCase();
       const p=[...svg.querySelectorAll('path')].map(e=>
         (e.getAttribute('d')||'').replace(/\s+/g,''));
       return /(^|[^a-z])plus([^a-z]|$)/.test(val)||
        p.some(d=>/M12,?5v14|M5,?12h14|M12,?4v16/i.test(d));
      });
      candidates.push({
       depth,
       plus_icon:shape,
       new_chat_label:/new.{0,10}chat|нов.{0,12}чат/.test(
        name+' '+title+' '+tid),
       disabled:!!b.disabled||b.getAttribute('aria-disabled')==='true',
       nav_member:!!b.closest('nav,aside,[role="navigation"]'),
       menu_label:/more|menu|options|ещё|меню/.test(
        name+' '+title+' '+tid)
      });
    }
    break;
   }
  }
 }
 const openButtons=[...document.querySelectorAll(
  'button[aria-label],button[title],[role="button"][aria-label]')]
   .filter(shown);
 const labels=openButtons.filter(e=>
  /open.{0,8}sidebar|show.{0,8}sidebar|expand.{0,8}sidebar|открыть.{0,10}(панель|меню)|показать.{0,10}(панель|меню)/i
   .test((e.getAttribute('aria-label')||'')+' '+(e.getAttribute('title')||'')));
 const projectsToggle=openButtons.filter(e=>
   /^(projects|проекты|проєкти)$/i.test(
    (e.getAttribute('aria-label')||'').trim()));
 return {
  visible_navigation_count:Math.min(99,visibleNavs.length),
  navigation_dom_count:Math.min(99,navs.length),
  project_title_in_navigation_count:Math.min(99,textMatches.length),
  project_url_link_dom_count:Math.min(99,relevantLinks.length),
  project_url_link_visible_count:Math.min(99,relevantLinks.filter(shown).length),
  project_title_candidate_count:Math.min(99,candidates.length),
  project_row_controls: candidates.slice(0,8),
  project_row_controls_per_match:controlsNearText.slice(0,8),
  sidebar_open_toggle_count:Math.min(99,labels.length),
  projects_header_toggle_count:Math.min(99,projectsToggle.length),
  project_title_visible_elsewhere: [...document.querySelectorAll('h1,h2,h3')]
   .some(e=>shown(e)&&(e.textContent||'').trim()===projectTitle)
 };
})()"""


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def validate(data):
    ints={
        "visible_navigation_count","navigation_dom_count",
        "project_title_in_navigation_count",
        "project_url_link_dom_count","project_url_link_visible_count",
        "project_title_candidate_count","sidebar_open_toggle_count",
        "projects_header_toggle_count"
    }
    fields=ints|{"project_row_controls","project_row_controls_per_match",
                 "project_title_visible_elsewhere"}
    cfields={"depth","plus_icon","new_chat_label","disabled",
             "nav_member","menu_label"}
    if (type(data) is not dict or set(data)!=fields
            or any(type(data[k]) is not int or not 0<=data[k]<=99
                   for k in ints)
            or type(data["project_title_visible_elsewhere"]) is not bool
            or type(data["project_row_controls"]) is not list
            or type(data["project_row_controls_per_match"]) is not list
            or len(data["project_row_controls"])!=min(
                data["project_title_candidate_count"],8)
            or len(data["project_row_controls_per_match"])>8):
        raise RuntimeError("OWNER_SIDEBAR_SHAPE_HOLD")
    if any(type(k) is not int or not 1<=k<=8
           for k in data["project_row_controls_per_match"]):
        raise RuntimeError("OWNER_SIDEBAR_SHAPE_HOLD")
    for x in data["project_row_controls"]:
        if (type(x) is not dict or set(x)!=cfields
                or type(x["depth"]) is not int or not 1<=x["depth"]<=4
                or any(type(x[k]) is not bool
                       for k in cfields-{"depth"})):
            raise RuntimeError("OWNER_SIDEBAR_SHAPE_HOLD")
    return data


def classify(data):
    facts=validate(data)
    if facts["project_title_in_navigation_count"]!=1:
        return ("OWNER_SIDEBAR_COLLAPSED_CANDIDATE"
                if facts["sidebar_open_toggle_count"]==1
                and facts["project_title_in_navigation_count"]==0
                else "OWNER_PROJECT_ROW_NOT_RENDERED")
    options=[
        item for item in facts["project_row_controls"]
        if item["depth"]<=2 and item["nav_member"]
        and not item["disabled"] and not item["menu_label"]
        and (item["plus_icon"] or item["new_chat_label"])
    ]
    return ("ONE_PROJECT_ROW_PLUS_CANDIDATE"
            if len(options)==1 else
            "PROJECT_ROW_PLUS_AMBIGUOUS")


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
    route=helper("web18_live_tab_route")
    verify=helper("web18_verify_owner_chat_url")
    config=pre.owner_config()
    _,gpt1=pre.pinned_ack()
    pages=session.local_pages()
    projects=[p for p in pages if route.target_project_url(p.get("url"))]
    chats=[p for p in pages if p.get("url")==gpt1]
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or audit.PREFIX not in config.get("allowed_url_prefixes",())
            or audit.inspect_route_rows()!=[("gpt1",PID,gpt1,1)]
            or not pre.service_active("ae-web18-browser.service")
            or not pre.service_active("ae-web18-tunnel.service")
            or len(projects)!=1 or len(chats)!=1
            or not verify.ui_ready(session,projects[0])
            or not verify.ui_ready(session,chats[0])):
        raise RuntimeError("OWNER_SIDEBAR_PREFLIGHT_HOLD")
    target=session.safe_target(projects[0])
    if target is None:
        raise RuntimeError("OWNER_SIDEBAR_TARGET_HOLD")
    facts=validate(session.cdp_read_only_evaluate(target,EXPRESSION))
    print("WEB18_GPT2_SIDEBAR_SHAPE "+json.dumps({
        "status":classify(facts),
        **facts,"read_only":True,"browser_click":False,
        "browser_send":False,"browser_navigation":False,
        "sqlite_modified":False,"model_output_read":False,
        "private_urls_exported":False,"services_changed":False
    },sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
