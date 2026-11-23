"""Upgrade only the existing browser MCP addon; preserve its sole-writer DB."""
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
PREVIOUS="releases/27fade1999fb2fd7591df6e307f40a6aee3f8932"
def run(args,timeout=120):
    result=subprocess.run(args,capture_output=True,timeout=timeout)
    if result.returncode:
        (Path(os.environ["AE_EVIDENCE"])/"upgrade-private-error").write_bytes(result.stdout+result.stderr)
        raise RuntimeError("MAIL_UPGRADE_COMMAND_FAILED")
    return result.stdout

CLIENT=r"""
import asyncio,json,os
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
state=Path("/var/lib/ai-agent-engine/web18-mcp")
evidence=Path(os.environ["MAIL_RECEIPT"])
stage=os.environ["MAIL_STAGE"]
async def main():
 async with httpx.AsyncClient(headers={"Authorization":"Bearer "+(state/"owner-token").read_text().strip()},timeout=30) as http:
  async with Client(streamable_http_client("http://127.0.0.1:9381/mcp",http_client=http)) as client:
   async def call(name,**args):
    result=await client.call_tool(name,args)
    if result.is_error: raise RuntimeError("MAIL_TOOL_FAILED_"+name)
    return json.loads(next(x.text for x in result.content if x.type=="text"))
   status=await call("browser_task_status")
   if status["status"]!="IDLE": raise RuntimeError("ACTIVE_BROWSER_TASK_HOLD")
   if stage=="preflight": return
   names={t.name for t in (await client.list_tools()).tools}
   assert {"message_send","message_receive","message_ack","message_status","message_list"}<=names
   if stage=="send":
    sent=await call("message_send",agent_id="gpt1",recipient_id="gpt2",body="Netcup durable mail acceptance",request_id="netcup_mail_"+os.environ["MAIL_REQUEST"])
    replay=await call("message_send",agent_id="gpt1",recipient_id="gpt2",body="Netcup durable mail acceptance",request_id="netcup_mail_"+os.environ["MAIL_REQUEST"])
    assert replay["message_id"]==sent["message_id"]
    evidence.write_text(json.dumps({"first":sent["message_id"]}))
   elif stage=="receive":
    ids=json.loads(evidence.read_text())
    messages=(await call("message_receive",agent_id="gpt2"))["messages"]
    assert next(m for m in messages if m["message_id"]==ids["first"])["body"]=="Netcup durable mail acceptance"
    await call("message_ack",agent_id="gpt2",message_id=ids["first"])
    reply=await call("message_send",agent_id="gpt2",recipient_id="gpt1",body="Netcup durable mail reply",request_id="netcup_reply_"+os.environ["MAIL_REQUEST"],in_reply_to=ids["first"])
    ids["reply"]=reply["message_id"]
    evidence.write_text(json.dumps(ids))
   else:
    ids=json.loads(evidence.read_text())
    assert (await call("message_status",agent_id="gpt1",message_id=ids["first"]))["status"]=="ACKED"
    messages=(await call("message_receive",agent_id="gpt1"))["messages"]
    assert next(m for m in messages if m["message_id"]==ids["reply"])["body"]=="Netcup durable mail reply"
    await call("message_ack",agent_id="gpt1",message_id=ids["reply"])
    assert (await call("message_ack",agent_id="gpt1",message_id=ids["reply"]))["status"]=="ALREADY_ACKED"
    assert not any(m["message_id"]==ids["reply"] for m in (await call("message_list",agent_id="gpt1"))["messages"])
    print("MAIL_NETCUP_ACCEPTANCE "+json.dumps(dict(ids,service_restart_persistence=True,idempotency=True,recipient_ack=True,chatgpt_two_chat_test=False)))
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
    receipt=STATE/("mail-acceptance-"+os.environ["AE_REQUEST_ID"]+".json")
    def client(stage, interpreter=python):
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8",
             "MAIL_STAGE":stage,"MAIL_RECEIPT":str(receipt),"MAIL_REQUEST":os.environ["AE_REQUEST_ID"]}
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
        client("send")
        run(["systemctl","restart",UNIT])
        healthy()
        client("receive")
        run(["systemctl","restart",UNIT])
        healthy()
        client("verify")
        if tunnel_active: run(["systemctl","start","ae-web18-tunnel.service"])
        print("MAIL_ADDON_DEPLOY "+json.dumps({"source":source,"previous":PREVIOUS,"core":expected,"db_preserved":True,"unauthenticated_401":True,"tools":27}))
    except BaseException:
        run(["systemctl","stop",UNIT])
        switch(PREVIOUS)
        run(["systemctl","start",UNIT])
        if tunnel_active: run(["systemctl","start","ae-web18-tunnel.service"])
        raise
if __name__=="__main__": main()
