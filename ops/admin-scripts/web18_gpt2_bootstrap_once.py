"""WEB-18 / 7.11: owner-scoped one-shot GPT2 Project conversation bootstrap.

One authorized benign initial ChatGPT Send is required to receive a durable
Project /c/<uuid> URL. The EXISTING Project tab contains an owner draft and
MUST NOT be edited. Open exactly one new owner Project tab in the existing
authenticated Chromium, verify the new editor is empty, submit once, and
write only the resulting URL to a private owner route pin. The one-shot
marker is fsynced BEFORE browser activity. Never retry a Send, scrape the
model's Output, alter any original tab or write TaskInbox SQLite.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess
import time
from urllib.parse import urlsplit
from uuid import UUID

HERE=Path(__file__).resolve().parent
ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON="d083a0c5d20c6425754326bdd16a8debd7c9af34"
PROJECT_ID="g-p-6afb16c6a7e4819188b93bda33bccf59"
SLUG=PROJECT_ID+"-ai-agent-engine"
PREFIX="https://chatgpt.com/g/"+SLUG+"/"
INTENT=STATE/"owner-gpt2-bootstrap-once-v1.json"
PIN=STATE/"owner-route-gpt2-bootstrap.json"

# Fixed harmless private bootstrap, not a model workload, system instruction,
# privileged operation or use of a connected external application.
INITIAL_MESSAGE=(
    "WEB18 GPT2 bootstrap for the private AI Agent Engine Project. "
    "This is a one-time connection check. Reply with READY only. "
    "Do not perform any external actions."
)

CHILD=r'''
import json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID
from playwright.sync_api import sync_playwright
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_assignment import WorkspaceRoot,WorkspaceBusy

state=Path("/var/lib/ai-agent-engine/web18-mcp")
cfg=json.loads(private_file(state/"config.json"))
data=json.loads(sys.stdin.read(1500))
project=data["project_url"]
gpt1=data["gpt1_url"]
msg=data["message"]
pid="g-p-6afb16c6a7e4819188b93bda33bccf59"
prefix="https://chatgpt.com/g/"+pid+"-ai-agent-engine/"
output={"status":"OWNER_BROWSER_HOLD","direct_url":None,
        "original_tabs_preserved":False,"temporary_tab_opened":False,
        "send_attempted":False,"new_chat_url_verified":False}
def is_project(url):
 try:
  u=urlsplit(url)
  return u.scheme=="https" and u.netloc=="chatgpt.com" and not u.fragment and (
   u.path=="/g/"+pid+"-ai-agent-engine" or
   u.path=="/g/"+pid+"-ai-agent-engine/project")
 except (TypeError,ValueError):return False
def is_new_chat(url):
 try:
  u=urlsplit(url)
  if (u.scheme!="https" or u.netloc!="chatgpt.com" or
      u.query or u.fragment or not url.startswith(prefix+"c/")):return False
  tail=url.removeprefix(prefix+"c/")
  return "/" not in tail and str(UUID(tail))==tail and url!=gpt1
 except (TypeError,ValueError):return False
def ui(page):
 try:
  root=page.locator("#__next,#root,#app")
  editor=page.locator('[contenteditable="true"],textarea,[role="textbox"]')
  forbidden=page.locator(
    '[data-testid="login-button"],a[href*="/auth/login"],' +
    '#challenge-running,#cf-challenge-running,[id^="cf-chl"]')
  if (root.count()<1 or root.count()>3 or editor.count()!=1 or
      not editor.is_visible() or
      not editor.evaluate("e=>!!e.closest('main')") or
      forbidden.count()>8 or
      any(forbidden.nth(i).is_visible() for i in range(forbidden.count()))):
   return None
  return editor
 except Exception:return None
def unchanged(before,context):
 current=list(context.pages)
 return all(p in current and p.url==url for p,url in before)
def send_button(page):
 controls=page.locator(
  'button[data-testid="send-button"],button[aria-label="Send prompt"],' +
  'button[aria-label="Отправить"],button[aria-label="Send"]')
 if controls.count()!=1 or not controls.is_visible() or not controls.is_enabled():
  return None
 return controls
try:
 if (cfg["owner_id"]!="vl-ktk" or
     cfg["project_id"]!="ai-agent-engine" or
     "chatgpt.com" not in cfg["allowed_hosts"] or
     prefix not in cfg["allowed_url_prefixes"] or
     cfg["cdp_endpoint"]!="http://127.0.0.1:9222"):
  raise RuntimeError("scope")
 lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
 try:
  with sync_playwright() as p:
   browser=p.chromium.connect_over_cdp(cfg["cdp_endpoint"],timeout=15000)
   contexts=browser.contexts
   if len(contexts)!=1:raise RuntimeError("contexts")
   context=contexts[0]
   pages=list(context.pages)
   if not 1<=len(pages)<=29:raise RuntimeError("tabs")
   projects=[page for page in pages if is_project(page.url)]
   chats=[page for page in pages if page.url==gpt1]
   if len(projects)!=1 or len(chats)!=1 or ui(chats[0]) is None:
    raise RuntimeError("owner-tabs")
   # Original Project editor MAY contain the owner's draft. Do not inspect its
   # content or modify it. All work is in a separately created empty tab.
   if ui(projects[0]) is None:raise RuntimeError("project-editor")
   before=[(page,page.url) for page in pages]
   new=context.new_page()
   output["temporary_tab_opened"]=True
   try:
    new.goto(project,wait_until="domcontentloaded",timeout=18000)
    for _ in range(10):
     if is_project(new.url) and ui(new) is not None:break
     new.wait_for_timeout(300)
    editor=ui(new)
    if editor is None or not is_project(new.url):
     output["status"]="NEW_PROJECT_TAB_NOT_READY_NO_SEND"
    elif not editor.evaluate(
      "e=>!(e.textContent||'').trim()&&"
      "(!('value' in e)||!String(e.value||'').trim())"):
     output["status"]="NEW_PROJECT_TAB_HAS_EXISTING_DRAFT_NO_SEND"
    elif not unchanged(before,context):
     output["status"]="ORIGINAL_OWNER_TAB_CHANGED_NO_SEND"
    else:
     editor.fill(msg,timeout=3500)
     new.wait_for_timeout(400)
     button=send_button(new)
     if button is None or not unchanged(before,context):
      output["status"]="SUBMIT_CONTROL_UNVERIFIED_NO_SEND"
     else:
      # The root host already fsynced a stable one-shot intent marker.
      # No automatic fallback or second click, even after timeout.
      output["send_attempted"]=True
      try:
       button.click(timeout=4500)
      except Exception:
       output["status"]="SEND_OUTCOME_UNKNOWN"
      else:
       output["status"]="SEND_URL_NOT_YET_VERIFIED"
       for _ in range(40):
        if is_new_chat(new.url) and ui(new) is not None:
         output["status"]="NEW_PROJECT_CHAT_URL_VERIFIED"
         output["direct_url"]=new.url
         output["new_chat_url_verified"]=True
         break
        new.wait_for_timeout(500)
   finally:
    # Even after a pre-click exception the temporary tab belongs solely to
    # this job. Clean it up if no Send was attempted. Once clicked, do NOT
    # close or resend the uncertain conversation.
    if not output["send_attempted"]:
     try:new.close()
     except Exception:pass
    output["original_tabs_preserved"]=unchanged(before,context)
 except Exception:
  output["status"]="BROWSER_OPERATION_HOLD"
 finally:
  lease.close()
except Exception:
 output["status"]="BROWSER_LEASE_OR_POLICY_HOLD"

print("OWNER_GPT2_BOOTSTRAP_CHILD "+json.dumps(
 output,sort_keys=True,separators=(",",":")))
'''


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def valid_new_chat(url, gpt1_url):
    """Only exact owner Project conversation UUID is eligible for private pin."""
    if type(url) is not str or len(url)>240 or url==gpt1_url:
        return False
    try:
        u=urlsplit(url)
        if (u.scheme!="https" or u.netloc!="chatgpt.com"
                or u.query or u.fragment or not url.startswith(PREFIX+"c/")):
            return False
        part=url[len(PREFIX+"c/"):]
        return "/" not in part and str(UUID(part))==part
    except ValueError:
        return False


def child_receipt(raw):
    prefix="OWNER_GPT2_BOOTSTRAP_CHILD "
    if (type(raw) is not bytes or len(raw)>1024
            or raw.count(b"\n")>1 or not raw.startswith(prefix.encode())):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    try:
        result=json.loads(raw.decode("utf-8").removeprefix(prefix))
    except (UnicodeError,ValueError):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD") from None
    fields={"status","direct_url","original_tabs_preserved",
            "temporary_tab_opened","send_attempted","new_chat_url_verified"}
    allowed={
        "OWNER_BROWSER_HOLD","BROWSER_LEASE_OR_POLICY_HOLD",
        "BROWSER_OPERATION_HOLD","NEW_PROJECT_TAB_NOT_READY_NO_SEND",
        "NEW_PROJECT_TAB_HAS_EXISTING_DRAFT_NO_SEND",
        "ORIGINAL_OWNER_TAB_CHANGED_NO_SEND",
        "SUBMIT_CONTROL_UNVERIFIED_NO_SEND",
        "SEND_OUTCOME_UNKNOWN","SEND_URL_NOT_YET_VERIFIED",
        "NEW_PROJECT_CHAT_URL_VERIFIED",
    }
    if (type(result) is not dict or set(result)!=fields
            or result["status"] not in allowed
            or type(result["status"]) is not str
            or type(result["direct_url"]) not in (str,type(None))
            or any(type(result[k]) is not bool for k in
                fields-{"status","direct_url"})):
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    if result["status"]=="NEW_PROJECT_CHAT_URL_VERIFIED":
        if (not result["new_chat_url_verified"]
                or not result["send_attempted"]
                or not result["original_tabs_preserved"]
                or type(result["direct_url"]) is not str):
            raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    elif result["direct_url"] is not None or result["new_chat_url_verified"]:
        raise RuntimeError("OWNER_CHILD_RECEIPT_HOLD")
    return result


def baseline():
    if (os.geteuid()!=0
            or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_BASELINE_HOLD")
    pre=helper("web18_owner_route_preflight")
    if not(pre.service_active("ae-web18-browser.service")
           and pre.service_active("ae-web18-tunnel.service")):
        raise RuntimeError("OWNER_SERVICE_HOLD")


def create_durable_intent(request_id, expected_project):
    """An fsynced 0600 marker fences every later click across process death."""
    if INTENT.exists() or INTENT.is_symlink():
        raise RuntimeError("GPT2_ONE_SHOT_ALREADY_CLAIMED")
    info={
        "schema":1, "owner":"vl-ktk", "project":"ai-agent-engine",
        "request_id":request_id, "project_sha256":sha256(
            expected_project.encode("utf-8")).hexdigest(),
        "intent":"ONE_PROJECT_CHAT_BOOTSTRAP_SEND",
        "status":"ONE_SHOT_INTENT_FSYNCED",
    }
    owner=pwd.getpwnam("ae-runtime")
    fd=os.open(INTENT,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"wb") as out:
            os.fchown(out.fileno(),owner.pw_uid,owner.pw_gid)
            out.write((json.dumps(info,sort_keys=True)+"\n").encode())
            out.flush()
            os.fsync(out.fileno())
        dirfd=os.open(STATE,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
    except BaseException:
        # On any doubt retain durable marker: never permit a hidden resend.
        raise


def main():
    baseline()
    pre=helper("web18_owner_route_preflight")
    verify=helper("web18_verify_owner_chat_url")
    session=helper("web18_verify_browser_session")
    route_audit=helper("web18_gpt2_candidate_audit")
    route_match=helper("web18_live_tab_route")
    manager=helper("web18_authorized_project_bind")
    project_url,gpt1_url=pre.pinned_ack()
    config=pre.owner_config()
    rows=route_audit.inspect_route_rows()
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or PREFIX not in config.get("allowed_url_prefixes",())
            or "chatgpt.com" not in config.get("allowed_hosts",())
            or len(rows)!=1
            or rows[0]!=("gpt1",PROJECT_ID,gpt1_url,1)
            or PIN.exists() or PIN.is_symlink()):
        raise RuntimeError("GPT2_ROUTE_OR_SCOPE_HOLD")
    pages=session.local_pages()
    projects=[p for p in pages if route_match.target_project_url(p.get("url"))]
    originals=[p for p in pages if p.get("url")==gpt1_url]
    if (len(projects)!=1 or len(originals)!=1
            or not verify.ui_ready(session,projects[0])
            or not verify.ui_ready(session,originals[0])
            or not 1<=len(pages)<=29):
        raise RuntimeError("OWNER_UI_NOT_VERIFIED")
    python=ROOT/"web18-mcp/current/venv/bin/python"
    if not python.is_file():
        raise RuntimeError("OWNER_ADDON_INTERPRETER_HOLD")
    manager.mcp_idle(python)
    baseline()
    manager.compare_main()
    if {p.get("id"):p.get("url") for p in session.local_pages()} != {
         p.get("id"):p.get("url") for p in pages}:
        raise RuntimeError("OWNER_TABS_CHANGED_BEFORE_INTENT")

    create_durable_intent(os.environ["AE_REQUEST_ID"],project_url)
    payload=json.dumps({
        "project_url":project_url,"gpt1_url":gpt1_url,
        "message":INITIAL_MESSAGE
    },separators=(",",":")).encode()
    child=subprocess.run([
        "/usr/sbin/runuser","-u","ae-runtime","--",
        str(python),"-I","-c",CHILD,
    ],input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        check=False,timeout=75,
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8",
             "HOME":str(STATE)})
    if child.returncode:
        raise RuntimeError("GPT2_ONE_SHOT_CHILD_HOLD_NO_RETRY")
    result=child_receipt(child.stdout)
    url=result["direct_url"]
    verified=False
    if result["status"]=="NEW_PROJECT_CHAT_URL_VERIFIED":
        if not valid_new_chat(url,gpt1_url):
            raise RuntimeError("GPT2_NEW_URL_SCOPE_HOLD_NO_RETRY")
        # Independently confirm fresh new tab + exact UI in original CDP,
        # without reading the generated response or chat messages.
        for _ in range(12):
            tabs=session.local_pages()
            matching=[p for p in tabs if p.get("url")==url]
            gpt1=[p for p in tabs if p.get("url")==gpt1_url]
            project=[p for p in tabs if
                     route_match.target_project_url(p.get("url"))]
            if (len(matching)==1 and len(gpt1)==1 and len(project)==1
                    and verify.ui_ready(session,matching[0])
                    and verify.ui_ready(session,gpt1[0])
                    and verify.ui_ready(session,project[0])):
                verified=True
                break
            time.sleep(.5)
        if not verified:
            raise RuntimeError("GPT2_POSTSEND_URL_UI_HOLD_NO_RETRY")
        owner=pwd.getpwnam("ae-runtime")
        manager.private_write(PIN,(
            json.dumps({
                "agent_id":"gpt2","chatgpt_project_id":PROJECT_ID,
                "direct_url":url
            },sort_keys=True)+"\n").encode(),owner)
    # Do not export the URL (or UUID) to GitHub Actions or model.
    print("WEB18_GPT2_BOOTSTRAP "+json.dumps({
        "status":("GPT2_PROJECT_CHAT_PRIVATE_PIN_READY" if verified
                  else result["status"]),
        "original_tabs_preserved":result["original_tabs_preserved"],
        "temporary_tab_opened":result["temporary_tab_opened"],
        "browser_send_attempted":result["send_attempted"],
        "project_chat_url_verified":verified,
        "private_route_pin_written":verified,
        "gpt2_sqlite_route_registered":False,
        "model_output_read":False,"private_url_exported":False,
        "one_shot_intent_persisted":True,
        "sqlite_modified":False,
        "core_or_addon_changed":False,
    },sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    main()
