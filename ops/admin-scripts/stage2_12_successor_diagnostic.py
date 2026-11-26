"""Read-only successor-route diagnostics; bounded flags, no private URLs or chat text.

Use the active reviewed addon, read-only SQLite and existing owner browser lease.
No route mutation, navigation, sends, browser profile changes or credentials output.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "381bea58d1818d183ae1b38f8af67dabd52326b4"
ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")

CHILD = r'''
import json,sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.chatgpt_web_route_capture import (
    _conversation_id, _page_ui_ready, _visible_once, PinnedProjectChat,
    observe_selected_successor, BrowserRouteCaptureHold,
)
from playwright.sync_api import sync_playwright
stage = "CONFIG"
try:
 state=Path("/var/lib/ai-agent-engine/web18-mcp")
 cfg=json.loads(private_file(state/"config.json"))
 if (cfg.get("owner_id")!="vl-ktk" or cfg.get("project_id")!="ai-agent-engine"
     or cfg.get("database")!=str(state/"tasks.sqlite")
     or cfg.get("browser_leases")!=str(state/"browser-leases")
     or cfg.get("cdp_endpoint")!="http://127.0.0.1:9222"
     or "chatgpt.com" not in cfg.get("allowed_hosts",[])):
  raise RuntimeError("scope")
 stage="LEASE"
 lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
 try:
  stage="ROUTES"
  with sqlite3.connect((state/"tasks.sqlite").as_uri()+"?mode=ro",uri=True,timeout=5) as db:
   db.execute("PRAGMA query_only=ON")
   rows=db.execute("""SELECT agent_id,chatgpt_project_id,conversation_id,revision
                     FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=?
                     ORDER BY agent_id,revision""",("vl-ktk","ai-agent-engine")).fetchall()
   if len(rows)!=2 or [r[0] for r in rows]!=["gpt1","gpt2"] or any(r[3]!=1 for r in rows) or rows[0][1]!=rows[1][1]:
    raise RuntimeError("route baseline")
   project=rows[0][1]
   registered={r[2] for r in rows}
   stage="OBSERVE"
   with sync_playwright() as pw:
    browser=pw.chromium.connect_over_cdp(cfg["cdp_endpoint"],timeout=12000)
    if len(browser.contexts)!=1:
     raise RuntimeError("context")
    pages=browser.contexts[0].pages
    if not 1<=len(pages)<=32:
     raise RuntimeError("pages")
    # Find only the exact named UI link in already-open project pages.
    # Treat title as discovery, not membership evidence. Compare exact UUID,
    # project, current URL, registered history and visible DOM link.
    candidates=set()
    for page in pages:
     if urlsplit(page.url).netloc!="chatgpt.com":
      continue
     links=page.get_by_role("link",name="Инициализация GPT1",exact=True)
     if links.count()>8:
      raise RuntimeError("links")
     for i in range(links.count()):
      href=links.nth(i).get_attribute("href",timeout=2000)
      if type(href) is not str:
       continue
      if href.startswith("/g/"):
       href="https://chatgpt.com"+href
      try:
       cid=_conversation_id(href,project)
      except BrowserRouteCaptureHold:
       continue
      if cid not in registered:
       candidates.add(href)
    if len(candidates)!=1:
     raise RuntimeError("candidate")
    expected=candidates.pop()
    cid=_conversation_id(expected,project)
    exact=[p for p in pages if p.url==expected]
    project_matches=[]
    bare=[]
    for p in pages:
     try:
      if _conversation_id(p.url,project)==cid:
       project_matches.append(p)
     except BrowserRouteCaptureHold:
      if p.url=="https://chatgpt.com/c/"+cid:
       bare.append(p)
    matches=project_matches+bare
    if len(matches)!=1:
     output={"status":"OBSERVED","exact_tabs":len(exact),"project_id_tabs":len(project_matches),
             "bare_tabs":len(bare),"unique_candidate":True,"details":None}
    else:
     page=matches[0]
     path=urlsplit(expected).path
     selector='a[href="'+path+'"], a[href="'+expected+'"]'
     links=page.locator(selector)
     n=links.count()
     editor=page.locator('#prompt-textarea, [data-testid="prompt-textarea"], div[contenteditable="true"][data-lexical-editor="true"]')
     generic=page.locator('[contenteditable="true"], textarea, [role="textbox"]')
     forbidden=page.locator('#challenge-running, #cf-challenge-running, [id^="cf-chl"], [data-testid="login-button"], a[href*="/auth/login"]')
     try:
      observe_selected_successor(PinnedProjectChat("vl-ktk","ai-agent-engine","gpt1",project,expected),page,pages)
      accepted=True
     except BrowserRouteCaptureHold:
      accepted=False
     details={"exact_url":page.url==expected,"page_ui_ready":_page_ui_ready(page),
       "root_count":min(99,page.locator("#__next, #root, #app").count()),
       "main_visible":_visible_once(page,"main"),
       "recognized_editors":min(99,editor.count()),
       "recognized_visible":editor.count()==1 and editor.is_visible(),
       "generic_editors":min(99,generic.count()),
       "generic_visible":sum(generic.nth(i).is_visible() for i in range(min(99,generic.count()))),
       "forbidden_visible":any(forbidden.nth(i).is_visible() for i in range(min(99,forbidden.count()))),
       "link_count":min(99,n),"link_visible":any(links.nth(i).is_visible() for i in range(min(99,n))),
       "active_verifier_accepts":accepted}
     output={"status":"OBSERVED","exact_tabs":len(exact),"project_id_tabs":len(project_matches),
             "bare_tabs":len(bare),"unique_candidate":True,"details":details}
   if db.total_changes:
    raise RuntimeError("writer")
 finally:
  lease.close()
except Exception:
 output={"status":"HOLD","stage":stage}
print(json.dumps(output,sort_keys=True),flush=True)
'''

def baseline():
    if (os.geteuid()!=0 or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("SUCCESSOR_BASELINE_HOLD")

def main():
    baseline()
    result=subprocess.run(
        ["/usr/sbin/runuser","-u","ae-runtime","--",
         str(ROOT/"web18-mcp/current/venv/bin/python"),"-I","-c",CHILD],
        text=True,capture_output=True,timeout=80,
        env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","HOME":str(STATE)})
    baseline()
    if result.returncode or len(result.stdout)>2048:
        raise RuntimeError("SUCCESSOR_CHILD_HOLD")
    data=json.loads(result.stdout)
    if data.get("status")=="HOLD":
        if set(data)!={"status","stage"} or data["stage"] not in ("CONFIG","LEASE","ROUTES","OBSERVE"):
            raise RuntimeError("SUCCESSOR_RECEIPT_HOLD")
    else:
        if set(data)!={"status","exact_tabs","project_id_tabs","bare_tabs","unique_candidate","details"} or data["status"]!="OBSERVED" or data["unique_candidate"] is not True:
            raise RuntimeError("SUCCESSOR_RECEIPT_HOLD")
        for key in ("exact_tabs","project_id_tabs","bare_tabs"):
            if type(data[key]) is not int or not 0<=data[key]<=32:
                raise RuntimeError("SUCCESSOR_RECEIPT_HOLD")
        d=data["details"]
        if d is not None:
            counts={"root_count","recognized_editors","generic_editors","generic_visible","link_count"}
            flags={"exact_url","page_ui_ready","main_visible","recognized_visible","forbidden_visible","link_visible","active_verifier_accepts"}
            if set(d)!=counts|flags or any(type(d[k]) is not int or not 0<=d[k]<=99 for k in counts) or any(type(d[k]) is not bool for k in flags):
                raise RuntimeError("SUCCESSOR_RECEIPT_HOLD")
    print("SUCCESSOR_DIAGNOSTIC "+json.dumps(data,sort_keys=True),flush=True)

if __name__=="__main__":
    try:
        main()
    except Exception:
        print("SUCCESSOR_DIAGNOSTIC_HOLD",flush=True)
        raise SystemExit(1) from None
