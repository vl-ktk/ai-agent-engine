"""Upgrade existing MCP addon for privacy-safe session metadata probing.

Owner-only, idle-only, one SQLite writer, guarded rollback to prior addon.
No browser action, no model turn and no actual ChatGPT session opened.
"""
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import time
import urllib.request
import urllib.error

ROOT=Path("/opt/ai-agent-engine")
APP=ROOT/"web18-mcp"
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT="ae-web18-browser.service"
PREVIOUS="releases/6de308261748448fc38cbb4a0378e2fd6543803b"
def run(args,timeout=120):
    result=subprocess.run(args,capture_output=True,timeout=timeout)
    if result.returncode:
        (Path(os.environ["AE_EVIDENCE"])/"upgrade-private-error").write_bytes(result.stdout+result.stderr)
        raise RuntimeError("MAIL_UPGRADE_COMMAND_FAILED")
    return result.stdout

CLIENT=r"""
import asyncio,json,os
import httpx2 as httpx
from pathlib import Path
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
state=Path("/var/lib/ai-agent-engine/web18-mcp")
stage=os.environ["SESSION_STAGE"]
async def main():
 async with httpx.AsyncClient(headers={"Authorization":"Bearer "+(state/"owner-token").read_text().strip()},timeout=30) as http:
  async with Client(streamable_http_client("http://127.0.0.1:9381/mcp",http_client=http)) as client:
   async def call(meta=None):
    result=await client.call_tool("browser_task_status",{},meta=meta)
    if result.is_error: raise RuntimeError("SESSION_HINT_TOOL_ERROR")
    return json.loads(next(x.text for x in result.content if x.type=="text"))
   base=await call()
   if base["status"]!="IDLE": raise RuntimeError("ACTIVE_BROWSER_TASK_HOLD")
   if stage=="preflight": return
   names={t.name for t in (await client.list_tools()).tools}
   if len(names)!=27: raise RuntimeError("MCP_TOOL_SET_CHANGED")
   a=await call({"openai/session":"synthetic-gpt-chat-alpha"})
   repeat=await call({"openai/session":"synthetic-gpt-chat-alpha"})
   b=await call({"openai/session":"synthetic-gpt-chat-beta"})
   empty=base["session_hint"]
   hint=a["session_hint"]
   for x in (a,repeat,b):
    if x["status"]!="IDLE" or not x["session_hint"]["present"]:
     raise RuntimeError("SESSION_HINT_MISSING")
    if x["session_hint"]["authenticated"] or x["session_hint"]["can_wake_chat"]:
     raise RuntimeError("UNSAFE_SESSION_TRUST")
   if empty["present"] or empty["correlation"] is not None:
    raise RuntimeError("EMPTY_META_NOT_EMPTY")
   if not hint["correlation"] or len(hint["correlation"])!=20:
    raise RuntimeError("INVALID_FINGERPRINT")
   if hint["correlation"]!=repeat["session_hint"]["correlation"]:
    raise RuntimeError("UNSTABLE_SESSION_FINGERPRINT")
   if hint["correlation"]==b["session_hint"]["correlation"]:
    raise RuntimeError("SESSION_COLLISION")
   print("WEB18_SESSION_META_PROBE "+json.dumps({
    "stage":stage,"mcp_tools":len(names),"same_session_stable":True,
    "different_session_distinct":True,"metadata_present":True,
    "chatgpt_cloud_test":False,"automatic_wakeup":False}))
asyncio.run(main())
"""
def main():
    source=os.environ["AE_SOURCE_SHA"]
    expected=os.environ["AE_EXPECTED_CURRENT"]
    if (os.geteuid()!=0 or not re.fullmatch("[a-f0-9]{40}",source)
            or os.readlink(ROOT/"current")!="releases/"+expected
            or os.readlink(APP/"current")!=PREVIOUS):
        raise RuntimeError("MAIL_BASELINE_CHANGED")
    spec=importlib.util.spec_from_file_location("promotion",Path("infra/deploy/promotion.py"))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    wheel,manifest=module.verified_bundle(Path.cwd()/"bundle",source)
    release=APP/"releases"/source
    release.mkdir(mode=0o755)
    release.chmod(0o755)
    run(["/usr/bin/python3","-m","venv",str(release/"venv")])
    python=str(release/"venv/bin/python")
    run([python,"-m","pip","install","--disable-pip-version-check",str(wheel),"mcp==2.3.0","playwright==1.62.0"],300)
    for folder,_,files in os.walk(release,followlinks=False):
        os.chmod(folder,0o755)
        for name in files:
            p=Path(folder)/name
            if not p.is_symlink(): p.chmod(0o755 if p.stat().st_mode&0o111 else 0o644)
    owner=pwd.getpwnam("ae-runtime")
    def client(stage, interpreter=python):
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8",
             "SESSION_STAGE":stage}
        result=subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",interpreter,"-I","-c",CLIENT],env=env,capture_output=True,timeout=100)
        if result.returncode:
            (Path(os.environ["AE_EVIDENCE"])/("client-"+stage+"-private")).write_bytes(result.stderr)
            raise RuntimeError("MAIL_CLIENT_"+stage.upper()+"_HOLD")
        if result.stdout: print(result.stdout.decode().strip())
    client("preflight",str(APP/"current/venv/bin/python"))
    def healthy():
        for _ in range(40):
            try:
                urllib.request.urlopen("http://127.0.0.1:9381/mcp",timeout=1)
            except urllib.error.HTTPError as exc:
                if exc.code==401: return
            except OSError: pass
            time.sleep(.5)
        raise RuntimeError("MAIL_AUTH_HEALTH_FAILED")
    tunnel_active=subprocess.run(["systemctl","is-active","--quiet","ae-web18-tunnel.service"]).returncode==0
    # Only switch an idle runtime. Never open a second SQLite writer.
    run(["systemctl","stop",UNIT])
    backup=Path(os.environ["AE_EVIDENCE"])/"tasks-backup.sqlite"
    import sqlite3
    try:
        with sqlite3.connect(STATE/"tasks.sqlite") as db, sqlite3.connect(backup) as target:
            db.backup(target)
        backup.chmod(0o600)
    except BaseException:
        run(["systemctl","start",UNIT])
        if tunnel_active: run(["systemctl","start","ae-web18-tunnel.service"])
        raise
    def switch(target):
        link=APP/("next-"+os.environ["AE_REQUEST_ID"])
        os.symlink(target,link)
        os.replace(link,APP/"current")
    try:
        switch("releases/"+source)
        run(["systemctl","start",UNIT])
        healthy()
        client("probe")
        run(["systemctl","restart",UNIT])
        healthy()
        client("verify")
        if tunnel_active: run(["systemctl","start","ae-web18-tunnel.service"])
        print("SESSION_HINT_ADDON_DEPLOY "+json.dumps({"source":source,"previous":PREVIOUS,"core":expected,"db_preserved":True,"unauthenticated_401":True,"tools":27}))
    except BaseException:
        run(["systemctl","stop",UNIT])
        switch(PREVIOUS)
        run(["systemctl","start",UNIT])
        if tunnel_active: run(["systemctl","start","ae-web18-tunnel.service"])
        raise
if __name__=="__main__": main()
