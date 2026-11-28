"""One owner-authorized restart of the existing dispatcher with one queued task.

No release, config, credentials, browser tabs or task rows are changed here.
The owner dispatches the same pending task through MCP only after this receipt.
"""
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "d56118d6de2d3743cd98a1da1c480a12b5bd40c2"
TASK = "msg_80c527f14b404365bf7321aa56c3cb41"
REQUEST = "live_221_restart_077_01"
ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
APP = ROOT / "web18-mcp"

CHILD = r'''
import asyncio, json, sqlite3, time
from pathlib import Path
from contextlib import closing
from hashlib import sha256
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file

TASK = "msg_80c527f14b404365bf7321aa56c3cb41"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
ORIGIN = "http://127.0.0.1:9381"
SCOPE = ("vl-ktk", "ai-agent-engine")
def need(ok, code):
    if not ok:
        raise RuntimeError(code)

def snapshot():
    path = STATE / "tasks.sqlite"
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=ro",
                                  uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        need(db.execute("PRAGMA quick_check").fetchone()==("ok",), "DB_INTEGRITY_HOLD")
        now = time.time()
        live = db.execute("""SELECT a.owner_id,a.project_id,a.task_id,a.sender_id,
            a.recipient_id,a.request_id,a.expires_at,c.generation
            FROM ae_task_assignments a LEFT JOIN ae_task_capabilities c
            ON a.owner_id=c.owner_id AND a.project_id=c.project_id AND a.task_id=c.task_id
            WHERE a.expires_at>? AND c.completed_at IS NULL ORDER BY a.task_id""",
            (now,)).fetchall()
        need(len(live)==1 and live[0][:6]==(*SCOPE,TASK,"gpt2","gpt1","live_221_restart_077_01")
             and live[0][6]>now+120 and live[0][7] is None, "PENDING_SCOPE_HOLD")
        need(db.execute("""SELECT count(*) FROM ae_task_capabilities WHERE
            completed_at IS NULL AND revoked=0 AND expires_at>?""",(now,)).fetchone()==(0,),
            "OTHER_LIVE_GRANT_HOLD")
        need(db.execute("SELECT count(*) FROM ae_capability_dispatch WHERE task_id=?",
                        (TASK,)).fetchone()==(0,), "TEST_ALREADY_DISPATCHED_HOLD")
        route = db.execute("""SELECT max(revision) FROM ae_chatgpt_routes
            WHERE owner_id=? AND project_id=? AND agent_id='gpt1'""",SCOPE).fetchone()
        need(route==(3,), "ROUTE_REVISION_HOLD")
        # Compare logical metadata, never read capability hashes or tokens.
        queries = (
            "SELECT owner_id,project_id,task_id,sender_id,recipient_id,request_id,payload_sha256,expires_at FROM ae_task_assignments ORDER BY owner_id,project_id,task_id",
            "SELECT owner_id,project_id,task_id,agent_id,correlation_id,generation,expires_at,revoked,result_kind,completed_at FROM ae_task_capabilities ORDER BY owner_id,project_id,task_id",
            "SELECT owner_id,project_id,task_id,recipient_id,route_revision,generation,attempt_id,status FROM ae_capability_dispatch ORDER BY owner_id,project_id,task_id",
            "SELECT owner_id,project_id,agent_id,revision,conversation_id FROM ae_chatgpt_routes ORDER BY owner_id,project_id,agent_id,revision",
            "SELECT owner_id,project_id,chain_id,spec_sha256 FROM ae_task_chains ORDER BY owner_id,project_id,chain_id",
            "SELECT operation_id,command,outcome FROM web18_commands WHERE command='_dispatch_capability_task' ORDER BY rowid",
        )
        rows = [db.execute(q).fetchall() for q in queries]
        digest = sha256(json.dumps(rows,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
        chain_ids = db.execute("""SELECT chain_id FROM ae_task_chains
            WHERE owner_id=? AND project_id=?""", SCOPE).fetchall()
        return {"task_id":TASK,"expires_at":live[0][6],"route_revision":3,
                "pending":True,"dispatch_count":0,"metadata_digest":digest,
                "counts":[len(x) for x in rows]}, chain_ids

async def main():
    state, chains = snapshot()
    owner = private_file(STATE/"owner-token").decode("ascii").strip()
    worker = private_file(STATE/"task-connector-token").decode("ascii").strip()
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+owner},timeout=30) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp",http_client=http)) as client:
            async def call(name, arguments):
                r = await client.call_tool(name,arguments)
                need(not r.is_error,"OWNER_MCP_HOLD")
                return json.loads(next(x.text for x in r.content if x.type=="text"))
            status = await call("browser_task_status",{})
            need(status["status"]=="IDLE" and status["task_id"] is None,"OWNER_NOT_IDLE_HOLD")
            result = await call("task_collect",{"task_id":TASK})
            need(result["task_id"]==TASK and result["result"] is None,"TEST_RESULT_HOLD")
            for (cid,) in chains:
                chain = await call("task_chain_status",{"chain_id":cid})
                need(chain.get("phase") in ("COMPLETE","HOLD"),"OTHER_CHAIN_ACTIVE_HOLD")
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+worker},timeout=25) as http:
        async with Client(streamable_http_client(ORIGIN+"/task-mcp",http_client=http)) as client:
            names = {x.name for x in (await client.list_tools()).tools}
            need({"task_read","task_submit"} <= names and
                 not {"task_assign","task_delegate","browser_task_start"} & names,"WORKER_SCOPE_HOLD")
    # Recheck after probes, avoiding a stale precondition.
    check,_ = snapshot()
    need(check==state,"QUEUE_CHANGED_HOLD")
    print(json.dumps(state,sort_keys=True))
asyncio.run(main())
'''

def need(ok, code):
    if not ok:
        raise RuntimeError(code)

def helper(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

def pins():
    need(os.geteuid()==0 and os.environ.get("AE_EXPECTED_CURRENT")==CORE
         and re.fullmatch("[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID",""))
         and os.readlink(ROOT/"current")=="releases/"+CORE
         and os.readlink(APP/"current")=="releases/"+ADDON,"RELEASE_HOLD")
    s = (STATE/"tasks.sqlite").lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_uid==pwd.getpwnam("ae-runtime").pw_uid
         and stat.S_IMODE(s.st_mode)==0o600,"PRIVATE_DB_HOLD")

def probe():
    env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE)}
    r=subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",
        str(APP/"current/venv/bin/python"),"-I","-c",CHILD],env=env,
        capture_output=True,stdin=subprocess.DEVNULL,timeout=240)
    if r.returncode:
        # Only bounded fixed error codes, never child output or secrets.
        codes=re.findall(rb"RuntimeError: ([A-Z_]{1,80}_HOLD)",r.stderr)
        raise RuntimeError(codes[-1].decode() if codes else "LOCAL_PROBE_HOLD")
    return json.loads(r.stdout)

def main():
    pins()
    base=helper("web18_authorized_project_bind")
    restart=helper("web18_guarded_restart_acceptance")
    tunnel=helper("stage2_12_connect_agent_tunnels")
    worker=helper("stage2_12_enable_task_connector")
    units=(*worker.KEEP,worker.UNIT,*worker.TUNNELS)
    flags={u:base.system_active(u) for u in units}
    print("RESTART_221_UNIT_FLAGS "+json.dumps(flags,sort_keys=True),flush=True)
    # Use the same baseline as the successful .77 release activation.
    # Chromium may be running outside its named unit; require the real CDP
    # browser and preserve its exact tab inventory and service state.
    need(all(flags[u] for u in (*worker.KEEP[:3],worker.UNIT,*worker.TUNNELS)),
         "SERVICE_BASELINE_HOLD")
    for port in (9382,9383,9384):
        tunnel.ready(port,attempts=5)
    before=probe()
    tabs=restart.cdp_page_ids()
    pid=restart.mcp_pid()
    pins()
    base.compare_main()
    print("RESTART_221_BEFORE "+json.dumps({"task_id":TASK,"pending":True,
          "dispatch_count":0,"route_revision":3,"counts":before["counts"]},sort_keys=True),flush=True)
    need(restart.systemctl("restart",worker.UNIT).returncode==0,"RESTART_COMMAND_HOLD")
    base.http_health()
    for port in (9382,9383,9384):
        tunnel.ready(port,attempts=30)
    pins()
    need(restart.mcp_pid()!=pid,"PID_UNCHANGED_HOLD")
    need({u:base.system_active(u) for u in units}==flags,"SERVICE_STATE_HOLD")
    need(restart.cdp_page_ids()==tabs,"BROWSER_TABS_CHANGED_HOLD")
    after=probe()
    need(after==before,"DURABLE_QUEUE_CHANGED_HOLD")
    print("RESTART_221 "+json.dumps({"status":"RESTART_PENDING_PASS","task_id":TASK,
        "route_revision":3,"same_assignment":True,"queue_and_journal_unchanged":True,
        "dispatch_count":0,"result_pending":True,"pid_changed":True,
        "owner_and_worker_mcp":True,"ingress_ready":True,"same_browser_tabs":True,
        "version":"0.3.77a0","full_vps_reboot":False},sort_keys=True),flush=True)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        code=str(exc)
        print("RESTART_221_HOLD "+(code if re.fullmatch("[A-Z0-9_]{1,100}",code)
             else type(exc).__name__),flush=True)
        raise SystemExit(1) from None
