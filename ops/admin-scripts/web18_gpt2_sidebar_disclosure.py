"""WEB-18/7.11: reveal only an exact Projects sidebar disclosure on a disposable tab.

Existing Netcup readonly audit found zero visible exact owner-Project anchors.
Do not mistake the global New chat button for a Project-scoped composer.
One optional UI-only click on a UNIQUE collapsed Projects/sidebar disclosure
in a TEMPORARY owner Project tab, then inspect anchored project row controls.
No Send, chat-body/draft read or change, account tokens, SQLite write, new
provider conversation, or modification of original tab navigation.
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
PROJECT_ID="g-p-6afb16c6a7e4819188b93bda33bccf59"

# Child runs as existing nonroot Chromium owner, using the already installed
# addon Playwright. It is not a public MCP action or an arbitrary URL opener.
CHILD=r'''
import json,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_assignment import WorkspaceRoot

state=Path("/var/lib/ai-agent-engine/web18-mcp")
cfg=json.loads(private_file(state/"config.json"))
arg=json.loads(sys.stdin.read(800))
project=arg["project"]
gpt1=arg["gpt1"]
pid="g-p-6afb16c6a7e4819188b93bda33bccf59"
prefix="https://chatgpt.com/g/"+pid+"-ai-agent-engine/"
out=dict(
 status="PROJECTS_DISCLOSURE_HOLD",click_attempted=False,
 temporary_tab_opened=False,temporary_tab_closed=False,
 original_tabs_preserved=False,one_context=False,
 project_editor_ready=False,login_or_challenge=False,
 sidebar_disclosure_candidates=0,project_section_candidates=0,
 owner_project_anchors_before=0,owner_project_anchors_after=0,
 project_row_button_candidates=0,
)
def owner_landing(url):
 try:
  u=urlsplit(url)
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
          and u.username is None and u.password is None and
          not u.fragment and not u.query and u.path in (
           "/g/"+pid+"-ai-agent-engine",
           "/g/"+pid+"-ai-agent-engine/project"))
 except (TypeError,ValueError):return False
def project_page(url):
 try:
  u=urlsplit(url)
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
          and u.username is None and u.password is None and
          u.path in ("/g/"+pid+"-ai-agent-engine",
                     "/g/"+pid+"-ai-agent-engine/project")
          and u.query in ("","utm_source=chatgpt.com")
          and not u.fragment)
 except (TypeError,ValueError):return False
def facts(page):
 return page.evaluate("""() => {
  const pid='g-p-6afb16c6a7e4819188b93bda33bccf59';
  const shown=e=>!!e&&e.getClientRects().length>0&&
    getComputedStyle(e).visibility!=='hidden';
  const scope=a=>{
    try{
      const u=new URL(a.href,location.href);
      return u.origin==='https://chatgpt.com' &&
        (u.pathname==='/g/'+pid+'-ai-agent-engine' ||
         u.pathname==='/g/'+pid+'-ai-agent-engine/project');
    }catch(_){return false;}
  };
  const anchors=[...document.querySelectorAll('a[href]')]
    .filter(a=>shown(a)&&scope(a));
  const buttons=[...document.querySelectorAll('button,[role="button"]')];
  const nav=b=>!!b.closest('nav,aside,[role="navigation"]');
  const text=e=>(e.getAttribute('aria-label')||e.getAttribute('title')||
                  (e.textContent||'')).replace(/\\s+/g,' ').trim().toLowerCase();
  const projects=['projects','проекты','проєкти'];
  const open=['open sidebar','show sidebar','expand sidebar',
              'открыть боковую панель','показать боковую панель',
              'відкрити бічну панель'];
  const proj=buttons.filter(b=>shown(b)&&nav(b) &&
      projects.includes(text(b)) && b.getAttribute('aria-expanded')==='false');
  const sidebar=buttons.filter(b=>shown(b) && open.includes(text(b)));
  const login=[...document.querySelectorAll(
    '[data-testid="login-button"],a[href*="/auth/login"]')].some(shown);
  const edit=[...document.querySelectorAll(
    '[contenteditable="true"],textarea,[role="textbox"]')].filter(shown);
  const near=new Set();
  for(const anchor of anchors){
    const par=anchor.parentElement?.parentElement;
    if(!par)continue;
    [...par.querySelectorAll('button,[role="button"]')]
      .filter(shown).forEach(b=>near.add(b));
  }
  return {
    root:!!document.querySelector('#__next,#root,#app'),
    editor:edit.length===1,
    login:login||/\\/auth(\\/|$)/.test(location.pathname),
    challenge:!!document.querySelector(
      '#challenge-running,#cf-challenge-running,[id^="cf-chl"]') ||
      /just a moment|attention required|checking your browser/i
        .test(document.title),
    anchor_count:Math.min(99,anchors.length),
    projects_count:Math.min(99,proj.length),
    sidebar_count:Math.min(99,sidebar.length),
    project_row_buttons:Math.min(99,near.size),
    disclosure_kind:proj.length===1?'projects':
                    sidebar.length===1?'sidebar':'none',
    button_index:proj.length===1?buttons.indexOf(proj[0]):
                 sidebar.length===1?buttons.indexOf(sidebar[0]):-1,
  };
 }""")
def valid(x):
 b=("root","editor","login","challenge")
 nums=("anchor_count","projects_count","sidebar_count",
       "project_row_buttons")
 return (type(x) is dict and set(x)==set(b)|set(nums)|
         {"disclosure_kind","button_index"} and
         all(type(x[k]) is bool for k in b) and
         all(type(x[k]) is int and 0<=x[k]<=99 for k in nums) and
         x["disclosure_kind"] in ("projects","sidebar","none") and
         type(x["button_index"]) is int and
         -1<=x["button_index"]<=500)
try:
 if (cfg.get("owner_id")!="vl-ktk" or
     cfg.get("project_id")!="ai-agent-engine" or
     prefix not in cfg.get("allowed_url_prefixes",[]) or
     cfg.get("cdp_endpoint")!="http://127.0.0.1:9222"):
  raise RuntimeError("scope")
 lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.connect_over_cdp(cfg["cdp_endpoint"],timeout=15000)
   out["one_context"]=len(browser.contexts)==1
   if not out["one_context"]:raise RuntimeError("contexts")
   ctx=browser.contexts[0]
   old=list(ctx.pages)
   if not 1<=len(old)<=25:raise RuntimeError("tab_count")
   projects=[p for p in old if project_page(p.url)]
   chats=[p for p in old if p.url==gpt1]
   if len(projects)!=1 or len(chats)!=1:
    raise RuntimeError("owner_project_tabs")
   before=[(p,p.url) for p in old]
   temp=ctx.new_page()
   out["temporary_tab_opened"]=True
   try:
    temp.goto(project,wait_until="domcontentloaded",timeout=18000)
    if not project_page(temp.url):raise RuntimeError("off_project")
    for _ in range(10):
     current=facts(temp)
     if valid(current) and current["root"] and current["editor"]:break
     temp.wait_for_timeout(250)
    if not valid(current):raise RuntimeError("ui_shape")
    out["project_editor_ready"]=current["root"] and current["editor"]
    out["login_or_challenge"]=current["login"] or current["challenge"]
    out["owner_project_anchors_before"]=current["anchor_count"]
    out["project_section_candidates"]=current["projects_count"]
    out["sidebar_disclosure_candidates"]=current["sidebar_count"]
    if (not out["project_editor_ready"] or out["login_or_challenge"]):
     out["status"]="PROJECT_UI_HOLD_NO_CLICK"
    elif current["anchor_count"]==1:
     out["status"]="PROJECT_LINK_ALREADY_VISIBLE"
    elif current["disclosure_kind"]=="none" or current["button_index"]<0:
     out["status"]="NO_UNIQUE_PROJECTS_DISCLOSURE"
    else:
     buttons=temp.locator('button,[role="button"]')
     index=current["button_index"]
     if index>=buttons.count() or not buttons.nth(index).is_visible():
      out["status"]="DISCLOSURE_CHANGED_NO_CLICK"
     elif not all(p in ctx.pages and p.url==url for p,url in before):
      out["status"]="OWNER_TABS_CHANGED_NO_CLICK"
     else:
      out["click_attempted"]=True
      try:
       buttons.nth(index).click(timeout=4000)
      except Exception:
       out["status"]="DISCLOSURE_CLICK_UNCERTAIN"
      else:
       temp.wait_for_timeout(350)
       after=facts(temp)
       if not valid(after):
        out["status"]="DISCLOSURE_POST_UI_HOLD"
       else:
        out["owner_project_anchors_after"]=after["anchor_count"]
        out["project_row_button_candidates"]=after["project_row_buttons"]
        out["status"]=(
          "PROJECT_ROW_REVEALED" if after["anchor_count"]==1
          else "PROJECT_ROW_NOT_VISIBLE_AFTER_CLICK")
   finally:
    try:temp.close()
    except Exception:out["status"]="TEMP_TAB_CLOSE_UNCERTAIN"
    else:out["temporary_tab_closed"]=True
    out["original_tabs_preserved"]=all(
      p in ctx.pages and p.url==url for p,url in before)
 finally:lease.close()
except Exception:
 out["status"]="OWNER_CHROME_OR_LEASE_HOLD"
print("WEB18_GPT2_SIDEBAR_DISCLOSURE_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_HOLD")
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def parse_child(raw):
    marker=b"WEB18_GPT2_SIDEBAR_DISCLOSURE_CHILD "
    bools={"click_attempted","temporary_tab_opened","temporary_tab_closed",
           "original_tabs_preserved","one_context",
           "project_editor_ready","login_or_challenge"}
    nums={"sidebar_disclosure_candidates","project_section_candidates",
          "owner_project_anchors_before","owner_project_anchors_after",
          "project_row_button_candidates"}
    statuses={
        "PROJECTS_DISCLOSURE_HOLD","PROJECT_UI_HOLD_NO_CLICK",
        "PROJECT_LINK_ALREADY_VISIBLE","NO_UNIQUE_PROJECTS_DISCLOSURE",
        "DISCLOSURE_CHANGED_NO_CLICK","OWNER_TABS_CHANGED_NO_CLICK",
        "DISCLOSURE_CLICK_UNCERTAIN","DISCLOSURE_POST_UI_HOLD",
        "PROJECT_ROW_REVEALED","PROJECT_ROW_NOT_VISIBLE_AFTER_CLICK",
        "TEMP_TAB_CLOSE_UNCERTAIN","OWNER_CHROME_OR_LEASE_HOLD",
    }
    if (type(raw) is not bytes or len(raw)>1600
            or raw.count(b"\n")>1 or not raw.startswith(marker)):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    try:row=json.loads(raw[len(marker):])
    except (UnicodeError,ValueError):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD") from None
    if (type(row) is not dict or set(row)!=bools|nums|{"status"}
            or type(row["status"]) is not str or row["status"] not in statuses
            or any(type(row[k]) is not bool for k in bools)
            or any(type(row[k]) is not int or not 0<=row[k]<=99 for k in nums)):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    return row


def main():
    if (os.geteuid()!=0
            or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_CHANGED_HOLD")
    pre=helper("web18_owner_route_preflight")
    audit=helper("web18_gpt2_candidate_audit")
    route=helper("web18_live_tab_route")
    session=helper("web18_verify_browser_session")
    verify=helper("web18_verify_owner_chat_url")
    config=pre.owner_config()
    project,gpt1=pre.pinned_ack()
    pages=session.local_pages()
    first=[p for p in pages if p.get("url")==gpt1]
    owners=[p for p in pages if route.target_project_url(p.get("url"))]
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or audit.PREFIX not in config.get("allowed_url_prefixes",())
            or audit.inspect_route_rows()!=[("gpt1",PROJECT_ID,gpt1,1)]
            or not pre.service_active("ae-web18-browser.service")
            or not pre.service_active("ae-web18-tunnel.service")
            or len(first)!=1 or len(owners)!=1
            or not verify.ui_ready(session,first[0])
            or not verify.ui_ready(session,owners[0])):
        raise RuntimeError("OWNER_ROUTE_BASELINE_HOLD")
    python=ROOT/"web18-mcp/current/venv/bin/python"
    if not python.is_file():
        raise RuntimeError("OWNER_ADDON_RUNTIME_HOLD")
    p=subprocess.run(
        ["/usr/sbin/runuser","-u","ae-runtime","--",
         str(python),"-I","-c",CHILD],
        input=json.dumps({"project":project,"gpt1":gpt1}).encode(),
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False,
        timeout=85,env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin",
                        "LANG":"C.UTF-8","HOME":str(STATE)},
    )
    if p.returncode:
        raise RuntimeError("OWNER_BROWSER_PROBE_HOLD")
    result=parse_child(p.stdout)
    if not result["original_tabs_preserved"]:
        raise RuntimeError("OWNER_TABS_NOT_PRESERVED_HOLD")
    print("WEB18_GPT2_SIDEBAR_DISCLOSURE "+json.dumps({
        **result,"browser_send":False,"browser_fill":False,
        "chat_history_read":False,"private_urls_exported":False,
        "sqlite_modified":False,"services_changed":False,
    },sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
