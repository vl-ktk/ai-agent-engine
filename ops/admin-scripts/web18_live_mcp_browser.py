"""Live owner MCP -> existing Chromium acceptance on allowlisted public pages.

Never sends a ChatGPT message. The two original pages are compared by hashes.
Only the test-created public pages are operated on through the core MCP.
"""
import json
import os
from pathlib import Path
import pwd
import re
import subprocess

ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
RUNTIME=ROOT/"web18-mcp/current/venv/bin/python"

CHILD=r'''
import asyncio,base64,hashlib,json,os,re
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from playwright.async_api import async_playwright
state=Path("/var/lib/ai-agent-engine/web18-mcp")
evidence=Path(os.environ["WEB18_ACCEPTANCE_DIR"])
request=os.environ["WEB18_ACCEPTANCE_REQUEST"]
def digest(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
async def originals():
 async with async_playwright() as p:
  browser=await p.chromium.connect_over_cdp("http://127.0.0.1:9222")
  if len(browser.contexts)!=1: raise RuntimeError("BROWSER_CONTEXT_HOLD")
  out={}
  context=browser.contexts[0]
  for page in context.pages:
   session=await context.new_cdp_session(page)
   target=(await session.send("Target.getTargetInfo"))["targetInfo"]["targetId"]
   await session.detach()
   draft=await page.evaluate("""() => Array.from(document.querySelectorAll(
      'textarea,[contenteditable=true],input[type=text],input[type=search],input:not([type])')).filter(e => e.getClientRects().length).slice(0,100)
      .map(e => e.tagName==='INPUT'||e.tagName==='TEXTAREA'?e.value:e.textContent)""")
   out[target]=digest({"url":page.url,"draft":draft})
  return out
async def main():
 before=await originals()
 shots=[]
 headers={"Authorization":"Bearer "+(state/"owner-token").read_text().strip()}
 async with httpx.AsyncClient(headers=headers,timeout=60) as http:
  async with Client(streamable_http_client("http://127.0.0.1:9381/mcp",http_client=http)) as client:
   async def call(name,/,**arguments):
    result=await client.call_tool(name,arguments)
    if result.is_error:
     # Print no page contents, arguments, token or raw remote error.
     raise RuntimeError("LIVE_MCP_TOOL_FAILED_"+name)
    text=next((x.text for x in result.content if x.type=="text"),None)
    return result,json.loads(text) if text else None
   async def shot(label):
    result,data=await call("browser_observe")
    image=next((x for x in result.content if x.type=="image"),None)
    if image is None: raise RuntimeError("LIVE_PNG_MISSING")
    png=base64.b64decode(image.data,validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"): raise RuntimeError("LIVE_PNG_INVALID")
    (evidence/(label+".png")).write_bytes(png)
    shots.append(hashlib.sha256(png).hexdigest())
    return data
   _,status=await call("browser_task_status")
   if status["status"]!="IDLE": raise RuntimeError("EXISTING_BROWSER_TASK_HOLD")
   _,started=await call("browser_task_start",request_id="acceptance_"+request,
      title="WEB-18 live multi-tab browser acceptance",
      prompt="Inspect public example and the owner's repository; verify result and preserve originals")
   _,first=await call("browser_open_tab",url="https://github.com/vl-ktk/ai-agent-engine",
                      operation_id="open_repository_01")
   first_id=first["tab_id"]
   await shot("repository")
   _,snapshot=await call("browser_snapshot")
   if "ai-agent-engine" not in snapshot["untrusted_accessibility"]:
    raise RuntimeError("REPOSITORY_RESULT_MISSING")
   # Choose the actual visible link label from the current accessibility tree.
   links=re.findall(r'- link "(Issues[^"]*)"',snapshot["untrusted_accessibility"])
   if len(links)!=1: raise RuntimeError("REPOSITORY_ISSUES_LINK_AMBIGUOUS")
   await call("browser_click",role="link",name=links[0],operation_id="repository_issues_link_01")
   await call("browser_wait",milliseconds=1000)
   await shot("issues")
   _,snapshot=await call("browser_snapshot")
   if "Issues" not in snapshot["untrusted_accessibility"]:
    raise RuntimeError("REPOSITORY_ISSUES_RESULT_MISSING")
   _,second=await call("browser_open_tab",url="https://www.iana.org/help/example-domains",
                       operation_id="open_iana_01")
   second_id=second["tab_id"]
   await shot("iana")
   _,iana=await call("browser_snapshot")
   if "Example Domains" not in iana["untrusted_accessibility"]:
    raise RuntimeError("IANA_RESULT_MISSING")
   await call("browser_select_tab",tab_id=first_id,operation_id="select_first_01")
   await call("browser_select_tab",tab_id=second_id,operation_id="select_second_01")
   await call("browser_navigate",url="https://github.com/vl-ktk/ai-agent-engine/issues/113",
              operation_id="navigate_issue_01")
   await shot("issue")
   await call("browser_close_tab",tab_id=first_id,operation_id="close_first_01")
   _,finished=await call("browser_task_finish",expected_text="WEB-18",
                         summary="Live owner repository Issues link, IANA and multi-tab navigation verified")
   if finished["task_state"]!="succeeded" or finished["verification"]!="EXACT_PAGE_TEXT":
    raise RuntimeError("LIVE_TASK_VERIFICATION_FAILED")
   _,stored=await call("browser_task_result",task_id=started["task_id"])
   if stored!=finished: raise RuntimeError("LIVE_RESULT_RECEIPT_CHANGED")
 after=await originals()
 if not all(after.get(key)==value for key,value in before.items()):
  raise RuntimeError("ORIGINAL_BROWSER_STATE_CHANGED")
 record={"task_id":started["task_id"],"task_state":finished["task_state"],
         "source":os.environ["WEB18_ACCEPTANCE_SOURCE"],
         "original_tabs":len(before),"original_drafts_unchanged":True,
         "retained_public_test_tabs":len(after)-len(before),
         "real_screenshots":len(shots),"png_sha256":shots,
         "verified_result_sha256":finished["snapshot_sha256"],
         "real_http_mcp":True,"real_chromium":True,
         "multi_tab_select":True,"real_link_click":True,"navigation_verified":True,
         "chatgpt_tool_call":False,"consumer_chatgpt_send":False}
 (evidence/"receipt.json").write_text(json.dumps(record,sort_keys=True))
 print("WEB18_LIVE_BROWSER_E2E "+json.dumps(record,sort_keys=True))
asyncio.run(main())
'''


def main():
    expected=os.environ.get("AE_EXPECTED_CURRENT","")
    if (os.geteuid()!=0 or not re.fullmatch("[0-9a-f]{40}",expected)
            or os.readlink(ROOT/"current")!="releases/"+expected):
        raise RuntimeError("WEB18_CORE_BASELINE_CHANGED")
    request=os.environ["AE_REQUEST_ID"]
    if not re.fullmatch("[0-9a-f]{32}",request):
        raise RuntimeError("WEB18_REQUEST_INVALID")
    owner=pwd.getpwnam("ae-runtime")
    for unit in ("ae-controller.service","ae-backup.timer","ae-web18-browser.service"):
        subprocess.run(["systemctl","is-active","--quiet",unit],check=True)
    folder=STATE/("acceptance-"+request)
    folder.mkdir(mode=0o700)
    os.chown(folder,owner.pw_uid,owner.pw_gid)
    env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","HOME":str(STATE),
         "WEB18_ACCEPTANCE_DIR":str(folder),"WEB18_ACCEPTANCE_REQUEST":request,
         "WEB18_ACCEPTANCE_SOURCE":os.readlink(ROOT/"web18-mcp/current").split("/")[-1]}
    result=subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",str(RUNTIME),"-I","-c",CHILD],
                          env=env,capture_output=True,timeout=180)
    # Never forward raw child stderr containing any browser page data.
    (Path(os.environ["AE_EVIDENCE"])/"browser-child-stderr").write_bytes(result.stderr)
    if result.returncode:
        # Report the final fixed error code only, if it came from our own code.
        codes=re.findall(rb"RuntimeError: ([A-Za-z_]{5,120})",result.stderr)
        print("WEB18_LIVE_BROWSER_HOLD "+(codes[-1].decode() if codes else "CHILD_FAILED"))
        raise SystemExit(1)
    line=next((x for x in result.stdout.decode().splitlines()
               if x.startswith("WEB18_LIVE_BROWSER_E2E ")),None)
    if line is None:
        raise RuntimeError("WEB18_LIVE_RECEIPT_MISSING")
    print(line)


if __name__=="__main__":
    main()
