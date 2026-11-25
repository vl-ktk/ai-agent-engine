"""Owner-approved shared worker connector: reuse only GPT2 pilot.

No external secret export, provider ACL changes, new tunnel, browser action
or model invocation. Existing owner and GPT1 connections are preserved.
The new local bearer never replaces a legacy credential.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "d5e41e4ed45e4e5809b9116144762e961abc68f7"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
TUNNELS = ("ae-web18-tunnel.service","ae-web18-tunnel-gpt1.service","ae-web18-tunnel-gpt2.service")
KEEP = ("ae-controller.service","ae-backup.timer","ae-host-check.timer","ae-web18-chromium.service")
WORK = STATE / "tunnel-gpt2"
TOKEN = STATE / "task-connector-token"
HEADER = WORK / "task-connector-authorization"
CONFIG = WORK / "config.yaml"
BACKUP = WORK / "config.before-task-connector.yaml"
FLAG = " --task-connector-token-file " + str(TOKEN)
URL_OLD = b"      url: http://127.0.0.1:9381/mcp\n"
URL_NEW = b"      url: http://127.0.0.1:9381/task-mcp\n"
HEADER_OLD = ("    Authorization: file:" + str(WORK/"upstream-authorization") + "\n").encode()
HEADER_NEW = ("    Authorization: file:" + str(HEADER) + "\n").encode()


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def helper(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+".py"))
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def desired_config(raw, expected):
    need(raw==expected and raw.count(URL_OLD)==1 and raw.count(HEADER_OLD)==1
         and URL_NEW not in raw and HEADER_NEW not in raw,"PILOT_CONFIG_DRIFT")
    return raw.replace(URL_OLD,URL_NEW,1).replace(HEADER_OLD,HEADER_NEW,1)


def desired_unit(raw, exec_line):
    lines=raw.decode("utf-8").splitlines()
    need([s for s in lines if s.startswith("ExecStart=")]==[exec_line]
         and FLAG not in raw.decode("utf-8"),"UNIT_DRIFT")
    needle=(exec_line+"\n").encode()
    need(raw.count(needle)==1,"UNIT_LINE_HOLD")
    return raw.replace(needle,(exec_line+FLAG+"\n").encode(),1)


def replace_config(path, expected, desired, read, owner):
    need(read(path)==expected,"PILOT_CONFIG_CHANGED")
    fd,temp=tempfile.mkstemp(prefix=".worker-config-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o600)
            os.fchown(f.fileno(),owner.pw_uid,owner.pw_gid)
            f.write(desired)
            f.flush()
            os.fsync(f.fileno())
        need(read(path)==expected,"PILOT_CONFIG_CHANGED")
        os.replace(temp,path)
    finally:
        Path(temp).unlink(missing_ok=True)


def switch(ctl, stopped, unit_change, config_change, verify):
    unit_changed=config_changed=False
    try:
        ctl("stop",*TUNNELS)
        ctl("stop",UNIT)
        stopped()
        unit_change(False)
        unit_changed=True
        config_change(False)
        config_changed=True
        ctl("daemon-reload")
        ctl("start",UNIT)
        ctl("start",*TUNNELS)
        verify(True)
    except BaseException:
        ctl("stop",*TUNNELS)
        ctl("stop",UNIT)
        if config_changed:
            config_change(True)
        if unit_changed:
            unit_change(True)
        ctl("daemon-reload")
        ctl("start",UNIT)
        ctl("start",*TUNNELS)
        verify(False)
        print("WORKER_CONNECTOR ROLLBACK_PASS",flush=True)
        raise


# Executed inside the trusted runtime host only. Never print raw credential,
# request bodies, tool content or underlying errors.
PROBE=r'''
import asyncio,json
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.mailbox_http_binding import _validated_tokens
from ai_agent_engine.task_connector_http import validate_worker_token
s=Path("/var/lib/ai-agent-engine/web18-mcp")
owner=private_file(s/"owner-token").decode("ascii").strip()
legacy=_validated_tokens(json.loads(private_file(s/"mailbox-credentials.json")))
worker=private_file(s/"task-connector-token").decode("ascii").strip()
validate_worker_token(worker,other_tokens=(owner,*legacy.values()))
assert set(legacy)=={"gpt1","gpt2"}
origin="http://127.0.0.1:9381"
def header(token): return {"Authorization":"Bearer "+token}
async def main():
 async with httpx.AsyncClient(timeout=20) as http:
  for path,key in (("/task-mcp",owner),("/task-mcp",legacy["gpt1"]),
                  ("/task-mcp",legacy["gpt2"]),("/mcp",worker)):
   assert (await http.get(origin+path,headers=header(key))).status_code==401
  assert (await http.get(origin+"/task-mcp")).status_code==401
 for role,key in (("owner",owner),*legacy.items()):
  async with httpx.AsyncClient(headers=header(key),timeout=25) as http:
   async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as client:
    names={t.name for t in (await client.list_tools()).tools}
    admin={"task_delegate","task_revoke","task_collect"}
    assert (admin<=names and len(names)==30) if role=="owner" else (not admin&names and len(names)==27)
    result=await client.call_tool("browser_task_status",{})
    assert not result.is_error
    status=json.loads(result.content[0].text)
    assert status["status"]=="IDLE" and status["task_id"] is None
    assert status["mailbox_binding"]==dict(mode="SHARED_OWNER" if role=="owner" else "HOST_BOUND",
         agent_id=None if role=="owner" else role,conversation_attested=False)
 async with httpx.AsyncClient(headers=header(worker),timeout=25) as http:
  async with Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as client:
   assert {t.name for t in (await client.list_tools()).tools}=={"task_read","task_submit"}
   wrong=await client.call_tool("task_read",{"task_id":"msg_"+"0"*32,"capability":"x"*43})
   assert wrong.is_error and "CAPABILITY_DENIED" in str(wrong)
   assert (await client.call_tool("browser_task_status",{})).is_error
 print("WORKER_LOCAL_ISOLATION_PASS")
asyncio.run(main())
'''


def main():
    import pwd
    need(os.geteuid()==0 and os.environ.get("AE_EXPECTED_CURRENT")==CORE
         and re.fullmatch("[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID","")),"REQUEST_HOLD")
    base=helper("web18_authorized_project_bind")
    auth=helper("stage2_12_activate_mailbox_auth")
    rollout=helper("web18_mail_runtime_rollout")
    tunnel=helper("stage2_12_connect_agent_tunnels")
    owner=pwd.getpwnam("ae-runtime")
    for directory in (STATE,WORK):
        s=directory.lstat()
        need(stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700
             and s.st_uid==owner.pw_uid and s.st_gid==owner.pw_gid,"PRIVATE_DIRECTORY_HOLD")
    read=lambda p: tunnel.private_file(p,owner,read=True)
    raw=auth.unit_bytes(auth.UNIT_PATH)
    desired=desired_unit(raw,auth.AUTH_EXEC)
    cfg=read(CONFIG)
    raw1=read(STATE/"tunnel-gpt1/config.yaml")
    raw_owner=read(STATE/"tunnel/config.yaml")
    # The previously approved pilot polling migration changed managed:true
    # to managed:false. Reconstruct that exact baseline, not arbitrary YAML.
    polling=helper("stage2_12_pilot_polling")
    expected=polling.candidate(tunnel.config("gpt2"),tunnel.config("gpt2"),raw_owner)
    need(raw1==polling.candidate(tunnel.config("gpt1"),tunnel.config("gpt1"),raw_owner),
         "GPT1_CONFIG_DRIFT")
    next_cfg=desired_config(cfg,expected)
    main_cfg=read(STATE/"config.json")
    routes=rollout.fingerprint()
    before={u:base.system_active(u) for u in KEEP}
    need(all(before[u] for u in KEEP[:3]),"SERVICE_BASELINE_HOLD")
    for p in (TOKEN,HEADER,BACKUP):
        need(not p.exists() and not p.is_symlink(),"PREVIOUS_STAGING_HOLD")
    fields=base.external(["/usr/bin/systemctl","show",UNIT,"--no-pager",
        "--property=FragmentPath","--property=DropInPaths"]).decode().splitlines()
    need(set(fields)=={"FragmentPath="+str(auth.UNIT_PATH),"DropInPaths="},"EFFECTIVE_UNIT_HOLD")
    ctl=lambda *args:base.external(["/usr/bin/systemctl",*args],timeout=90)
    interpreter=APP/"current/venv/bin/python"
    env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8","HOME":str(STATE)}
    def unchanged():
        need(os.readlink(ROOT/"current")=="releases/"+CORE
             and os.readlink(APP/"current")=="releases/"+ADDON
             and rollout.fingerprint()==routes and read(STATE/"config.json")==main_cfg
             and read(STATE/"tunnel-gpt1/config.yaml")==raw1
             and read(STATE/"tunnel/config.yaml")==raw_owner
             and all(base.system_active(u)==before[u] for u in KEEP),"UNCHANGED_STATE_HOLD")
    def verify(enabled):
        unchanged()
        need(auth.unit_bytes(auth.UNIT_PATH)==(desired if enabled else raw)
             and read(CONFIG)==(next_cfg if enabled else cfg)
             and all(base.system_active(u) for u in (UNIT,*TUNNELS)),"CONFIG_OR_SERVICE_HOLD")
        base.http_health()
        if not enabled:
            base.mcp_idle(interpreter)
        probe=PROBE if enabled else auth.PROBE
        marker=b"WORKER_LOCAL_ISOLATION_PASS" if enabled else b"MAILBOX_AUTH_LOCAL_3_PASS"
        out=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(interpreter),"-I","-c",probe],
                          timeout=100,env=env)
        need(out.strip()==marker,"LOCAL_PROBE_HOLD")
        for port in (9382,9383,9384):
            tunnel.ready(port,attempts=20)
    def stopped():
        unchanged()
        need(not any(base.system_active(u) for u in (UNIT,*TUNNELS))
             and auth.unit_bytes(auth.UNIT_PATH)==raw and read(CONFIG)==cfg,"STOPPED_STATE_HOLD")
    base.compare_main()
    verify(False)
    # Generate exactly one new secret, never overwrite any existing credential.
    # The same bearer is represented in two private files required by the two
    # existing consumers. No output or shell command carries its value.
    token=secrets.token_urlsafe(32).encode("ascii")
    base.private_write(TOKEN,token,owner)
    base.private_write(HEADER,b"Bearer "+token,owner)
    del token
    base.private_write(BACKUP,cfg,owner)
    base.compare_main()
    verify(False)
    base.compare_main()
    print("WORKER_CONNECTOR PREFLIGHT_PASS",flush=True)
    switch(ctl,stopped,
        lambda back:auth.replace_unit(auth.UNIT_PATH,desired if back else raw,raw if back else desired),
        lambda back:replace_config(CONFIG,next_cfg if back else cfg,cfg if back else next_cfg,read,owner),
        verify)
    print("WORKER_CONNECTOR "+json.dumps({"status":"ACTIVE_PASS","core":CORE,"addon":ADDON,
          "worker_tunnel":"gpt2","worker_tools":2,"owner_preserved":True,"gpt1_preserved":True,
          "existing_credentials_changed":False,"routes_preserved":True,
          "ordinary_chat_verified":False,"new_tunnels":0},sort_keys=True),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        code=str(exc)
        print("WORKER_CONNECTOR HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,120}",code)
             else type(exc).__name__),flush=True)
        raise SystemExit(1) from None
