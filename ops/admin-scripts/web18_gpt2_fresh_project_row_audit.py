"""WEB-18 / 7.11: read-only exact Project row + button audit in a fresh tab.

The existing Project tab has no visible sidebar Project anchor; live Netcup
#45272159327 proved a NEW temporary Project tab has exactly one. This checks
the button beside that anchor, not the GLOBAL New Chat button. No clicks,
no sends, draft/chat text reads, SQLite writes, or changes to original tabs.
The temporary tab is closed and output contains only bounded metadata.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

HERE=Path(__file__).resolve().parent
ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON="d083a0c5d20c6425754326bdd16a8debd7c9af34"
PID="g-p-6afb16c6a7e4819188b93bda33bccf59"

CHILD=r'''
import json,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_assignment import WorkspaceRoot

state=Path("/var/lib/ai-agent-engine/web18-mcp")
cfg=json.loads(private_file(state/"config.json"))
args=json.loads(sys.stdin.read(1000))
project=args["project"];gpt1=args["gpt1"]
pid="g-p-6afb16c6a7e4819188b93bda33bccf59"
base="https://chatgpt.com/g/"+pid+"-ai-agent-engine"
res={"status":"OWNER_PROJECT_ROW_HOLD","one_context":False,
 "temporary_tab_opened":False,"temporary_tab_closed":False,
 "original_tabs_preserved":False,"project_page_ready":False,
 "exact_owner_anchor_count":0,"project_anchor_in_nav":False,
 "row_button_count":0,"nearest_depth":0,"plus_candidate_count":0,
 "new_chat_label_count":0,"menu_candidate_count":0,
 "global_button_count":0,"button_details":[]}
def owner_page(url):
 try:
  u=urlsplit(url)
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
    and not u.fragment and u.path in (
      "/g/"+pid+"-ai-agent-engine",
      "/g/"+pid+"-ai-agent-engine/project")
    and u.query in ("","utm_source=chatgpt.com"))
 except (TypeError,ValueError):return False
def read(page):
 return page.evaluate(r"""() => {
 const pid='g-p-6afb16c6a7e4819188b93bda33bccf59';
 const base='/g/'+pid+'-ai-agent-engine';
 const shown=e=>!!e&&e.getClientRects().length>0&&
   getComputedStyle(e).visibility!=='hidden';
 const scoped=a=>{
   try {
    const u=new URL(a.href,location.href);
    return u.origin==='https://chatgpt.com' &&
      (u.pathname===base||u.pathname===base+'/project') &&
      !u.hash&&!u.search;
   }catch(_){return false;}
 };
 const links=[...document.querySelectorAll('a[href]')].filter(
   x=>shown(x)&&scoped(x));
 const editor=[...document.querySelectorAll(
   '[contenteditable="true"],textarea,[role="textbox"]')].filter(shown);
 const forbid=[...document.querySelectorAll(
   '[data-testid="login-button"],a[href*="/auth/login"],' +
   '#challenge-running,#cf-challenge-running,[id^="cf-chl"]')]
   .some(shown);
 const ready=!!document.querySelector('#__next,#root,#app')&&
   editor.length===1&&!forbid &&
   !/just a moment|attention required|checking your browser/i.test(
     document.title);
 const result={ready,anchors:Math.min(99,links.length),
   in_nav:links.length===1&&!!links[0].closest(
     'nav,aside,[role="navigation"]'),
   nearest_depth:0,buttons:[],global_buttons:0};
 if(links.length!==1)return result;
 const link=links[0];
 let root=link.parentElement;
 for(let depth=1;depth<=4&&root;depth++,root=root.parentElement){
  const bs=[...root.querySelectorAll('button,[role="button"]')].filter(
    e=>shown(e)&&!link.contains(e));
  if(bs.length&&bs.length<=6){
   result.nearest_depth=depth;
   result.buttons=bs.map(e=>{
    const label=((e.getAttribute('aria-label')||'')+' '+
      (e.getAttribute('title')||'')+' '+
      (e.getAttribute('data-testid')||'')).toLowerCase();
    const icons=[...e.querySelectorAll('svg')];
    const plus=icons.some(svg=>{
      const hints=((svg.getAttribute('class')||'')+' '+
        (svg.getAttribute('data-lucide')||'')).toLowerCase();
      const paths=[...svg.querySelectorAll('path')].map(p=>
        (p.getAttribute('d')||'').replace(/\s+/g,''));
      return /(^|[^a-z])plus([^a-z]|$)/.test(hints)||
        paths.some(d=>/M12,?5v14|M5,?12h14|M12,?4v16/i.test(d));
    });
    const menu=icons.some(svg=>/ellipsis|more-horizontal|more-vertical/i
       .test((svg.getAttribute('class')||'')+' '+
             (svg.getAttribute('data-lucide')||''))) ||
       /more|menu|options|ещё|меню/.test(label);
    return {
      plus_icon:plus,
      new_chat_label:/new.{0,12}chat|нов.{0,12}чат/.test(label),
      menu_icon:menu,
      disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true',
      nav_member:!!e.closest('nav,aside,[role="navigation"]'),
      project_label:/project|проект|проєкт/.test(label),
      has_href:!!e.getAttribute('href'),
    };
   });
   break;
  }
 }
 result.global_buttons=Math.min(99,[...document.querySelectorAll(
   'button[aria-label="New chat"],button[aria-label="Новый чат"]')]
   .filter(shown).length);
 return result;
 }""")
def preserved(before,ctx):
 return all(p in ctx.pages and p.url==url for p,url in before)
try:
 if(cfg.get("owner_id")!="vl-ktk" or
    cfg.get("project_id")!="ai-agent-engine" or
    base+"/" not in cfg.get("allowed_url_prefixes",[]) or
    cfg.get("cdp_endpoint")!="http://127.0.0.1:9222"):
  raise RuntimeError("scope")
 lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.connect_over_cdp(cfg["cdp_endpoint"],timeout=15000)
   res["one_context"]=len(browser.contexts)==1
   if not res["one_context"]:raise RuntimeError("contexts")
   ctx=browser.contexts[0]
   original=list(ctx.pages)
   if not 1<=len(original)<=29:raise RuntimeError("tabs")
   if len([p for p in original if owner_page(p.url)])!=1 or \
      len([p for p in original if p.url==gpt1])!=1:
    raise RuntimeError("owner_tabs")
   before=[(p,p.url) for p in original]
   temp=ctx.new_page()
   res["temporary_tab_opened"]=True
   try:
    temp.goto(project,wait_until="domcontentloaded",timeout=18000)
    for _ in range(12):
     f=read(temp)
     if f["ready"]:break
     temp.wait_for_timeout(250)
    if not f["ready"] or not owner_page(temp.url):
     res["status"]="TEMP_PROJECT_EDITOR_HOLD"
    else:
     res["project_page_ready"]=True
     res["exact_owner_anchor_count"]=f["anchors"]
     res["project_anchor_in_nav"]=f["in_nav"]
     res["nearest_depth"]=f["nearest_depth"]
     res["row_button_count"]=len(f["buttons"])
     res["plus_candidate_count"]=sum(
       b["plus_icon"] and not b["disabled"] and not b["menu_icon"]
       for b in f["buttons"])
     res["new_chat_label_count"]=sum(
       b["new_chat_label"] and not b["disabled"] and not b["menu_icon"]
       for b in f["buttons"])
     res["menu_candidate_count"]=sum(b["menu_icon"] for b in f["buttons"])
     res["global_button_count"]=f["global_buttons"]
     res["button_details"]=f["buttons"]
     res["status"]=("EXACT_PROJECT_ROW_PLUS_FOUND" if
        f["anchors"]==1 and f["in_nav"] and
        f["nearest_depth"]<=2 and
        len(f["buttons"])<=3 and
        len([b for b in f["buttons"] if b["plus_icon"] and
         not b["menu_icon"] and not b["disabled"] and b["nav_member"]])==1
        else "NO_UNAMBIGUOUS_PROJECT_ROW_PLUS")
   finally:
    try:temp.close()
    except Exception:res["status"]="TEMP_TAB_CLOSE_HOLD"
    else:res["temporary_tab_closed"]=True
    res["original_tabs_preserved"]=preserved(before,ctx)
 finally:lease.close()
except Exception:
 res["status"]="PROJECT_ROW_BROWSER_OR_LEASE_HOLD"
print("WEB18_GPT2_FRESH_ROW_CHILD "+
 json.dumps(res,sort_keys=True,separators=(",",":")))
'''


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_HOLD")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parsed(raw):
    marker=b"WEB18_GPT2_FRESH_ROW_CHILD "
    bools={"one_context","temporary_tab_opened","temporary_tab_closed",
           "original_tabs_preserved","project_page_ready",
           "project_anchor_in_nav"}
    nums={"exact_owner_anchor_count","row_button_count","nearest_depth",
          "plus_candidate_count","new_chat_label_count",
          "menu_candidate_count","global_button_count"}
    controls={"plus_icon","new_chat_label","menu_icon","disabled",
              "nav_member","project_label","has_href"}
    statuses={"OWNER_PROJECT_ROW_HOLD","TEMP_PROJECT_EDITOR_HOLD",
        "EXACT_PROJECT_ROW_PLUS_FOUND","NO_UNAMBIGUOUS_PROJECT_ROW_PLUS",
        "TEMP_TAB_CLOSE_HOLD","PROJECT_ROW_BROWSER_OR_LEASE_HOLD"}
    try:
        if(type(raw) is not bytes or len(raw)>4096 or
                raw.count(b"\n")>1 or not raw.startswith(marker)):
            raise ValueError("envelope")
        info=json.loads(raw[len(marker):])
        if(type(info) is not dict or set(info)!=bools|nums|{"status","button_details"}
           or type(info["status"]) is not str
           or info["status"] not in statuses
           or any(type(info[k]) is not bool for k in bools)
           or any(type(info[k]) is not int or not 0<=info[k]<=99 for k in nums)
           or type(info["button_details"]) is not list
           or len(info["button_details"])>6
           or len(info["button_details"])!=info["row_button_count"]
           or any(type(b) is not dict or set(b)!=controls or
                  any(type(b[k]) is not bool for k in controls)
                  for b in info["button_details"])):
            raise ValueError("shape")
        return info
    except (ValueError,UnicodeError,TypeError):
        raise RuntimeError("OWNER_FRESH_ROW_RECEIPT_HOLD") from None


def main():
    if (os.geteuid()!=0 or
        os.environ.get("AE_EXPECTED_CURRENT")!=CORE or
        not re.fullmatch(r"[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID","")) or
        os.readlink(ROOT/"current")!="releases/"+CORE or
        os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_HOLD")
    pre=helper("web18_owner_route_preflight")
    audit=helper("web18_gpt2_candidate_audit")
    route=helper("web18_live_tab_route")
    verify=helper("web18_verify_owner_chat_url")
    session=helper("web18_verify_browser_session")
    project,gpt1=pre.pinned_ack()
    cfg=pre.owner_config()
    pages=session.local_pages()
    first=[p for p in pages if p.get("url")==gpt1]
    owners=[p for p in pages if route.target_project_url(p.get("url"))]
    if(cfg.get("owner_id")!="vl-ktk" or
       cfg.get("project_id")!="ai-agent-engine" or
       audit.PREFIX not in cfg.get("allowed_url_prefixes",()) or
       audit.inspect_route_rows()!=[("gpt1",PID,gpt1,1)] or
       not pre.service_active("ae-web18-browser.service") or
       not pre.service_active("ae-web18-tunnel.service") or
       len(first)!=1 or len(owners)!=1 or
       not verify.ui_ready(session,first[0]) or
       not verify.ui_ready(session,owners[0])):
        raise RuntimeError("OWNER_FRESH_ROW_BASELINE_HOLD")
    python=ROOT/"web18-mcp/current/venv/bin/python"
    if not python.is_file():
        raise RuntimeError("OWNER_ADDON_RUNTIME_HOLD")
    proc=subprocess.run(
      ["/usr/sbin/runuser","-u","ae-runtime","--",
       str(python),"-I","-c",CHILD],
      input=json.dumps({"project":project,"gpt1":gpt1}).encode(),
      stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False,
      timeout=80,env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin",
                      "LANG":"C.UTF-8","HOME":str(STATE)})
    if proc.returncode:
        raise RuntimeError("OWNER_FRESH_ROW_PROBE_HOLD")
    info=parsed(proc.stdout)
    if not info["original_tabs_preserved"] or not info["temporary_tab_closed"]:
        raise RuntimeError("OWNER_ORIGINAL_TABS_PRESERVATION_HOLD")
    print("WEB18_GPT2_FRESH_ROW_AUDIT "+json.dumps(
      {**info,"read_only":True,"browser_click":False,
       "browser_send":False,"draft_read":False,
       "model_output_read":False,"sqlite_modified":False,
       "private_urls_exported":False,"services_changed":False},
      sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
