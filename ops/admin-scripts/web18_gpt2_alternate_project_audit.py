"""WEB-18 / 7.11: read-only alternate owner Project entrypoint probe.

Real Netcup #45265818681 established that a separate tab at the owner
Project /project URL inherits an unsent draft. This isolated probe opens
one different, still exactly scoped Project ROOT page, checks whether its
composer is empty, then closes ONLY the tab created by this probe.
Never read draft text, click Send, modify original tabs, update SQLite or
claim a new GPT2 conversation. Avoid inventing /new API endpoints.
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
ALT="https://chatgpt.com/g/"+PID+"-ai-agent-engine"

PROBE=r'''
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_assignment import WorkspaceRoot

state=Path("/var/lib/ai-agent-engine/web18-mcp")
cfg=json.loads(private_file(state/"config.json"))
gpt1=json.loads(__import__("sys").stdin.read(400))["gpt1"]
base="https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine"
result={
 "status":"ALTERNATE_PROJECT_UNVERIFIED",
 "temporary_tab_opened":False,"temporary_tab_closed":False,
 "original_tabs_preserved":False,
 "exact_owner_project":False,"login_ui":False,"challenge_ui":False,
 "editor_visible":False,"editor_empty":False,"editor_in_main":False,
 "new_chat_control_count":0,
}
def project(url):
 try:
  u=urlsplit(url)
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
          and not u.fragment and not u.username and not u.password
          and u.path in (base.removeprefix("https://chatgpt.com"),
                         base.removeprefix("https://chatgpt.com")+"/project"))
 except (TypeError,ValueError):return False
def shape(page):
 return page.evaluate(r"""() => {
  const visible=e=>!!e&&e.getClientRects().length>0&&
    getComputedStyle(e).visibility!=='hidden';
  const editors=[...document.querySelectorAll(
    '[contenteditable="true"],textarea,[role="textbox"]')].filter(visible);
  const editor=editors.length===1?editors[0]:null;
  const controls=[...document.querySelectorAll(
    'button[aria-label="New chat"],a[aria-label="New chat"],' +
    'button[aria-label="Новый чат"],a[aria-label="Новый чат"]')]
    .filter(visible);
  const auth=[...document.querySelectorAll(
    '[data-testid="login-button"],a[href*="/auth/login"]')].some(visible);
  return {
    login_ui:auth,challenge_ui:!!document.querySelector(
      '#challenge-running,#cf-challenge-running,[id^="cf-chl"]') ||
       /just a moment|attention required|checking your browser/i.test(document.title),
    editor_visible:!!editor,
    editor_empty:!!editor &&
      !(editor.textContent||'').trim() &&
      (!('value' in editor)||!String(editor.value||'').trim()),
    editor_in_main:!!editor&&!!editor.closest('main'),
    new_chat_control_count:Math.min(99,controls.length)
  };
 }""")
def preserved(before,ctx):
 now=list(ctx.pages)
 return all(p in now and p.url==url for p,url in before)
if (cfg["owner_id"]!="vl-ktk" or cfg["project_id"]!="ai-agent-engine"
    or "chatgpt.com" not in cfg["allowed_hosts"]
    or base+"/" not in cfg["allowed_url_prefixes"]
    or cfg["cdp_endpoint"]!="http://127.0.0.1:9222"):
 result["status"]="ALT_PROJECT_SCOPE_HOLD"
else:
 try:
  lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
  try:
   with sync_playwright() as p:
    browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
    if len(browser.contexts)!=1:raise RuntimeError("contexts")
    ctx=browser.contexts[0]
    old=list(ctx.pages)
    if not 1<=len(old)<=29:raise RuntimeError("tabs")
    projects=[page for page in old if project(page.url)]
    chats=[page for page in old if page.url==gpt1]
    if len(projects)!=1 or len(chats)!=1:raise RuntimeError("scope")
    before=[(page,page.url) for page in old]
    temp=ctx.new_page()
    result["temporary_tab_opened"]=True
    try:
     temp.goto(base,wait_until="domcontentloaded",timeout=18000)
     for _ in range(16):
      if project(temp.url):
       facts=shape(temp)
       if facts["editor_visible"]:break
      temp.wait_for_timeout(300)
     result["exact_owner_project"]=project(temp.url)
     if result["exact_owner_project"]:
      for key in ("login_ui","challenge_ui","editor_visible",
                  "editor_empty","editor_in_main","new_chat_control_count"):
       result[key]=facts[key]
      result["status"]=(
        "ALTERNATE_PROJECT_CLEAN_COMPOSER"
        if (result["editor_visible"] and result["editor_empty"] and
            result["editor_in_main"] and not result["login_ui"] and
            not result["challenge_ui"])
        else "ALTERNATE_PROJECT_SHARED_OR_UNREADY_DRAFT")
     else:
      result["status"]="ALTERNATE_URL_OUTSIDE_PROJECT"
    finally:
     # No Send/input ever performed. Closing this new tab is non-destructive.
     try:
      temp.close()
      result["temporary_tab_closed"]=True
     except Exception:
      result["status"]="TEMPORARY_TAB_CLOSE_HOLD"
     result["original_tabs_preserved"]=preserved(before,ctx)
  finally:
   lease.close()
 except Exception:
  result["status"]="ALT_BROWSER_PROBE_HOLD"
print("WEB18_GPT2_ALT_ENTRY_CHILD "+json.dumps(
 result,sort_keys=True,separators=(",",":")))
'''


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_HOLD")
    x=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(x)
    return x


def parse_child(raw):
    marker=b"WEB18_GPT2_ALT_ENTRY_CHILD "
    fields={
        "status","temporary_tab_opened","temporary_tab_closed",
        "original_tabs_preserved","exact_owner_project","login_ui",
        "challenge_ui","editor_visible","editor_empty","editor_in_main",
        "new_chat_control_count",
    }
    statuses={
        "ALTERNATE_PROJECT_UNVERIFIED","ALT_PROJECT_SCOPE_HOLD",
        "ALTERNATE_PROJECT_CLEAN_COMPOSER",
        "ALTERNATE_PROJECT_SHARED_OR_UNREADY_DRAFT",
        "ALTERNATE_URL_OUTSIDE_PROJECT",
        "TEMPORARY_TAB_CLOSE_HOLD","ALT_BROWSER_PROBE_HOLD",
    }
    if (type(raw) is not bytes or len(raw)>1000
            or not raw.startswith(marker) or raw.count(b"\n")>1):
        raise RuntimeError("OWNER_CHILD_OUTPUT_HOLD")
    try:
        data=json.loads(raw[len(marker):])
    except (UnicodeError,ValueError):
        raise RuntimeError("OWNER_CHILD_OUTPUT_HOLD") from None
    if (type(data) is not dict or set(data)!=fields
            or data["status"] not in statuses
            or type(data["status"]) is not str
            or any(type(data[k]) is not bool for k in fields-{
                "status","new_chat_control_count"})
            or type(data["new_chat_control_count"]) is not int
            or not 0<=data["new_chat_control_count"]<=99):
        raise RuntimeError("OWNER_CHILD_OUTPUT_HOLD")
    return data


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
    audit=helper("web18_gpt2_candidate_audit")
    route=helper("web18_live_tab_route")
    verify=helper("web18_verify_owner_chat_url")
    manager=helper("web18_authorized_project_bind")
    _,gpt1=pre.pinned_ack()
    cfg=pre.owner_config()
    rows=audit.inspect_route_rows()
    pages=session.local_pages()
    if (cfg.get("owner_id")!="vl-ktk"
            or cfg.get("project_id")!="ai-agent-engine"
            or ALT+"/" not in cfg.get("allowed_url_prefixes",())
            or rows!=[("gpt1",PID,gpt1,1)]
            or len([p for p in pages if p.get("url")==gpt1])!=1
            or len([p for p in pages if route.target_project_url(p.get("url"))])!=1
            or not pre.service_active("ae-web18-browser.service")
            or not pre.service_active("ae-web18-tunnel.service")):
        raise RuntimeError("OWNER_ALT_ENTRY_PREFLIGHT_HOLD")
    original=next(p for p in pages if p.get("url")==gpt1)
    if not verify.ui_ready(session,original):
        raise RuntimeError("OWNER_GPT1_NOT_READY")
    python=ROOT/"web18-mcp/current/venv/bin/python"
    manager.mcp_idle(python)
    raw=subprocess.run(
        ["/usr/sbin/runuser","-u","ae-runtime","--",str(python),
         "-I","-c",PROBE],
        input=json.dumps({"gpt1":gpt1}).encode(),stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,timeout=60,check=False,
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin",
             "LANG":"C.UTF-8","HOME":str(STATE)})
    if raw.returncode:
        raise RuntimeError("OWNER_ALT_ENTRY_CHILD_FAILED")
    output=parse_child(raw.stdout)
    print("WEB18_GPT2_ALTERNATE_PROJECT "+json.dumps({
        **output,
        "browser_send":False,"browser_fill":False,
        "model_output_read":False,"sqlite_modified":False,
        "private_urls_exported":False,"services_changed":False,
    },sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
