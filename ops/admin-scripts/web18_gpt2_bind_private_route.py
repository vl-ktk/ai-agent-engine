"""WEB-18 / 7.11: bind the already-created private GPT2 Project chat once.

This is NOT a ChatGPT Send step. The owner-admin host takes a preexisting
0600 private owner GPT2 URL pin, checks the corresponding Chromium Project
chat UI, stops the existing browser MCP addon, and uses the SAME TaskInbox
SQLite writer in a one-shot trusted process. It does not create another DB,
navigate or read conversation/model Output. No automatic bind retry after an
uncertain outcome. Restart addon and tunnel, verify exact gpt1+gpt2 routes.
"""
from __future__ import annotations

from contextlib import closing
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

HERE=Path(__file__).resolve().parent
ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON="d083a0c5d20c6425754326bdd16a8debd7c9af34"
PROJECT_ID="g-p-6afb16c6a7e4819188b93bda33bccf59"
PIN=STATE/"owner-route-gpt2-bootstrap.json"
INTENT=STATE/"owner-gpt2-bootstrap-once-v1.json"
UNIT="ae-web18-browser.service"
TUNNEL="ae-web18-tunnel.service"

BIND=r'''
import asyncio,json
from pathlib import Path
from ai_agent_engine.browser_runtime import OwnerBrowserRuntime,private_file
from ai_agent_engine.browser_operator import BrowserPolicy
from ai_agent_engine.chatgpt_web_route_host import bind_private_owner_project_chat
from ai_agent_engine.task_api import OwnerScope,TaskInbox
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_storage import SQLiteTaskStore

state=Path("/var/lib/ai-agent-engine/web18-mcp")
cfg=json.loads(private_file(state/"config.json"))
scope=OwnerScope(cfg["owner_id"],frozenset({cfg["project_id"]}))
inbox=TaskInbox(store=SQLiteTaskStore(cfg["database"]),
  workspace_root=WorkspaceRoot(Path(cfg["workspaces"])))
runtime=OwnerBrowserRuntime(inbox,scope,project_id=cfg["project_id"],
  worker_id=cfg["worker_id"],
  policy=BrowserPolicy(tuple(cfg["allowed_hosts"]),
    allowed_url_prefixes=tuple(cfg["allowed_url_prefixes"]),
    cdp_endpoint=cfg["cdp_endpoint"]),
  browser_lock_root=WorkspaceRoot(Path(cfg["browser_leases"])),
  browser_lock_name="web18",grant_seconds=cfg["grant_seconds"])
try:
  route=bind_private_owner_project_chat(
    runtime,state/"owner-route-gpt2-bootstrap.json")
  if route.agent_id!="gpt2" or route.revision!=1:
   raise RuntimeError("gpt2 route not first revision")
  print("GPT2_OWNER_ROUTE_BOUND_ONCE")
finally:
  asyncio.run(runtime.aclose())
'''


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_MISSING")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def baseline():
    if (os.geteuid()!=0
            or os.environ.get("AE_EXPECTED_CURRENT")!=CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(ROOT/"current")!="releases/"+CORE
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_CHANGED_HOLD")
    pre=helper("web18_owner_route_preflight")
    if not (pre.service_active(UNIT) and pre.service_active(TUNNEL)):
        raise RuntimeError("OWNER_SERVICE_CHANGED_HOLD")


def owner_private_json(path):
    owner=pwd.getpwnam("ae-runtime")
    try:
        info=path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
                or stat.S_IMODE(info.st_mode)!=0o600
                or info.st_uid!=owner.pw_uid or info.st_gid!=owner.pw_gid
                or not 0<info.st_size<=4096):
            raise ValueError("private file shape")
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            raw=os.read(fd,4097)
        finally:
            os.close(fd)
        value=json.loads(raw)
        if type(value) is not dict:
            raise ValueError("private file payload")
        return value
    except (OSError,ValueError,UnicodeError):
        raise RuntimeError("OWNER_PRIVATE_PIN_HOLD") from None


def pinned_new_chat(gpt1_url):
    pin=owner_private_json(PIN)
    intent=owner_private_json(INTENT)
    bootstrap=helper("web18_gpt2_bootstrap_once")
    if (set(pin)!={"agent_id","chatgpt_project_id","direct_url"}
            or pin["agent_id"]!="gpt2"
            or pin["chatgpt_project_id"]!=PROJECT_ID
            or not bootstrap.valid_new_chat(pin["direct_url"],gpt1_url)
            or intent.get("schema")!=1
            or intent.get("owner")!="vl-ktk"
            or intent.get("project")!="ai-agent-engine"
            or intent.get("status")!="ONE_SHOT_INTENT_FSYNCED"
            or intent.get("intent")!="ONE_PROJECT_CHAT_BOOTSTRAP_SEND"):
        raise RuntimeError("OWNER_GPT2_PIN_OR_INTENT_HOLD")
    return pin["direct_url"]


def exact_routes(gpt1_url,gpt2_url):
    path="file:"+str(STATE/"tasks.sqlite")+"?mode=ro"
    with closing(sqlite3.connect(path,uri=True,timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        rows=db.execute(
            """SELECT agent_id,chatgpt_project_id,direct_url,revision
               FROM ae_chatgpt_routes
               WHERE owner_id=? AND project_id=? ORDER BY agent_id""",
            ("vl-ktk","ai-agent-engine")).fetchall()
    return rows==[
        ("gpt1",PROJECT_ID,gpt1_url,1),
        ("gpt2",PROJECT_ID,gpt2_url,1),
    ]


def route_not_yet_bound(gpt1_url):
    audit=helper("web18_gpt2_candidate_audit")
    rows=audit.inspect_route_rows()
    return rows==[("gpt1",PROJECT_ID,gpt1_url,1)]


def verify_ui(gpt1_url,gpt2_url):
    verifier=helper("web18_verify_owner_chat_url")
    route=helper("web18_live_tab_route")
    session=helper("web18_verify_browser_session")
    tabs=session.local_pages()
    first=[p for p in tabs if p.get("url")==gpt1_url]
    second=[p for p in tabs if p.get("url")==gpt2_url]
    project=[p for p in tabs if route.target_project_url(p.get("url"))]
    return (len(first)==1 and len(second)==1 and len(project)==1
            and verifier.ui_ready(session,first[0])
            and verifier.ui_ready(session,second[0])
            and verifier.ui_ready(session,project[0]))


def wait_services(manager,python,gpt1_url,gpt2_url):
    manager.http_health()
    manager.mcp_idle(python)
    if not exact_routes(gpt1_url,gpt2_url):
        raise RuntimeError("OWNER_GPT2_ROUTE_AFTER_SERVICE_HOLD")


def main():
    baseline()
    pre=helper("web18_owner_route_preflight")
    manager=helper("web18_authorized_project_bind")
    gpt1_project,gpt1_url=pre.pinned_ack()
    config=pre.owner_config()
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or "chatgpt.com" not in config.get("allowed_hosts",())
            or helper("web18_gpt2_candidate_audit").PREFIX not in
                config.get("allowed_url_prefixes",())):
        raise RuntimeError("OWNER_GPT2_SCOPE_HOLD")
    gpt2_url=pinned_new_chat(gpt1_url)
    if not route_not_yet_bound(gpt1_url):
        raise RuntimeError("GPT2_ROUTE_EXISTS_NO_REBIND")
    if not verify_ui(gpt1_url,gpt2_url):
        raise RuntimeError("GPT2_CHAT_NOT_VERIFIED_IN_CHROME")
    python=ROOT/"web18-mcp/current/venv/bin/python"
    if not python.is_file():
        raise RuntimeError("OWNER_ADDON_INTERPRETER_HOLD")
    manager.mcp_idle(python)

    baseline()
    manager.compare_main()
    if not route_not_yet_bound(gpt1_url) or not verify_ui(gpt1_url,gpt2_url):
        raise RuntimeError("OWNER_GPT2_RECHECK_HOLD")
    stopped=False
    try:
        manager.external(["/usr/bin/systemctl","stop",UNIT],timeout=45)
        stopped=True
        if manager.system_active(UNIT):
            raise RuntimeError("OWNER_BROWSER_WRITER_STILL_ACTIVE")
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin",
             "LANG":"C.UTF-8","HOME":str(STATE)}
        result=manager.external([
            "/usr/sbin/runuser","-u","ae-runtime","--",
            str(python),"-I","-c",BIND,
        ],timeout=95,env=env)
        if result.strip()!=b"GPT2_OWNER_ROUTE_BOUND_ONCE":
            raise RuntimeError("OWNER_GPT2_BIND_RECEIPT_HOLD")
        if not exact_routes(gpt1_url,gpt2_url):
            raise RuntimeError("OWNER_GPT2_READBACK_HOLD")
        manager.external(["/usr/bin/systemctl","start",UNIT],timeout=45)
        wait_services(manager,python,gpt1_url,gpt2_url)
        manager.external(["/usr/bin/systemctl","restart",UNIT],timeout=55)
        wait_services(manager,python,gpt1_url,gpt2_url)
        manager.external(["/usr/bin/systemctl","restart",TUNNEL],timeout=55)
        for _ in range(20):
            if manager.system_active(TUNNEL):break
            time.sleep(.5)
        if not manager.system_active(TUNNEL):
            raise RuntimeError("OWNER_GPT2_TUNNEL_HOLD")
        wait_services(manager,python,gpt1_url,gpt2_url)
        if (os.readlink(ROOT/"current")!="releases/"+CORE or
                os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
            raise RuntimeError("OWNER_VERSION_CHANGED_HOLD")
        print("WEB18_GPT2_ROUTE_ACTIVATED "+json.dumps({
            "status":"GPT1_AND_GPT2_ROUTES_PERSISTED_AFTER_RESTART",
            "gpt1_route_preserved":True,
            "gpt2_route_registered":True,
            "gpt2_route_revision":1,
            "registered_route_count":2,
            "same_taskinbox_writer":True,
            "mcp_idle":True,"tunnel_active":True,
            "core_unchanged":True,"addon_unchanged":True,
            "sqlite_rows_deleted":False,
            "browser_send":False,"browser_navigation":False,
            "model_output_read":False,"private_urls_exported":False,
            "addon_rollback":"58fb7bfd780040ed4448f668a3c45f48f46da2c4",
        },sort_keys=True,separators=(",",":")),flush=True)
    except BaseException:
        # Do NOT replace the database or delete a successfully bound route.
        # Restart addon and tunnel, but never call BIND again in this job.
        if stopped:
            manager.external(["/usr/bin/systemctl","start",UNIT],timeout=55)
            manager.http_health()
            manager.external(["/usr/bin/systemctl","restart",TUNNEL],
                             timeout=55)
        raise


if __name__=="__main__":
    main()
