"""Read-only diagnosis of the reusable owner-admitted chain delivery.

Reads the durable chain, assignment, dispatch, capability and command rows of
the recent owner-admitted chains and the live MCP status. Nothing is started,
sent, granted, changed or deleted here.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.77a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"

CHILD = r'''
import asyncio, json, os, sqlite3, time
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file

STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
DB=STATE/"tasks.sqlite"
ORIGIN="http://127.0.0.1:9381"
OWNER="vl-ktk"
PROJECT="ai-agent-engine"


def rows(query, params=()):
    with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
            raise RuntimeError("OWNER_DB_INTEGRITY_HOLD")
        return db.execute(query, params).fetchall()


async def main():
    owner_token=private_file(STATE/"owner-token").decode("ascii").strip()
    headers={"Authorization":"Bearer "+owner_token}
    report={"chains":[]}
    async with httpx.AsyncClient(headers=headers, timeout=120) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp", http_client=http)) as client:
            async def call(name,/,**arguments):
                result=await client.call_tool(name, arguments)
                if result.is_error:
                    return {"error":str(result.content[0].text)[:200]}
                text=next((x.text for x in result.content if x.type=="text"), None)
                return json.loads(text) if text else None
            status=await call("browser_task_status")
            report["browser_task"]={k:status.get(k) for k in
                ("status","task_id","task_state","unknown_operations","expires_at")}
            chains=rows("SELECT chain_id,spec_json FROM ae_task_chains WHERE owner_id=? "
                        "AND project_id=? ORDER BY rowid DESC LIMIT 4", (OWNER,PROJECT))
            for chain_id, spec_json in chains:
                spec=json.loads(spec_json)
                if not spec.get("objective","").startswith("Посчитать для набора"):
                    continue
                live=await call("task_chain_status", chain_id=chain_id)
                started=float(spec.get("expires_at",0))-float(spec.get("ttl_seconds",0))
                done=rows("SELECT max(completed_at) FROM ae_task_capabilities WHERE "
                          "owner_id=? AND project_id=? AND task_id IN (SELECT task_id FROM "
                          "ae_task_assignments WHERE owner_id=? AND project_id=? AND "
                          "request_id LIKE ?)", (OWNER,PROJECT,OWNER,PROJECT,chain_id+"-%"))
                duration=(done[0][0]-started) if done and done[0][0] else None
                assignments=rows("SELECT task_id,sender_id,recipient_id,request_id FROM "
                                  "ae_task_assignments WHERE owner_id=? AND project_id=? "
                                  "AND request_id LIKE ?", (OWNER,PROJECT,chain_id+"-%"))
                entries=[]
                for task_id,sender,recipient,request_id in assignments:
                    dispatch=rows("SELECT status,route_revision FROM ae_capability_dispatch "
                                   "WHERE owner_id=? AND project_id=? AND task_id=?",
                                   (OWNER,PROJECT,task_id))
                    capability=rows("SELECT result_kind,completed_at FROM ae_task_capabilities "
                                    "WHERE owner_id=? AND project_id=? AND task_id=?",
                                    (OWNER,PROJECT,task_id))
                    entries.append({"step":request_id.split("-")[-1],"task_id":task_id,
                        "from":sender,"to":recipient,
                        "dispatch":dispatch[0][0] if dispatch else None,
                        "result_kind":capability[0][0] if capability else None,
                        "completed":bool(capability and capability[0][1])})
                journal=rows("SELECT operation_id,command,outcome FROM web18_commands "
                             "WHERE command='_dispatch_capability_task' ORDER BY rowid DESC "
                             "LIMIT 12")
                report["chains"].append({
                    "chain_id":chain_id,"objective":spec.get("objective","")[:60],
                    "phase":live.get("phase") if isinstance(live,dict) else live,
                    "reason":live.get("reason") if isinstance(live,dict) else None,
                    "next_task_id":live.get("next_task_id") if isinstance(live,dict) else None,
                    "recipient":live.get("recipient_id") if isinstance(live,dict) else None,
                    "assignments":entries,"started_at":started,"duration":duration,
                    "journal":[{"op":row[0][:24],"outcome":row[2]} for row in journal]})
            report["offers"]=rows("SELECT chain_id,outcome FROM ae_chain_offer_receipts "
                                  "WHERE owner_id=? AND project_id=?",
                                  (OWNER,PROJECT))
    print("REUSABLE_DIAG "+json.dumps(report, sort_keys=True, ensure_ascii=False))
asyncio.run(main())
'''


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    interpreter = APP / "current" / "venv/bin/python"
    version = subprocess.run([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; print(version('ai-agent-engine'))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    if version != VERSION:
        raise RuntimeError("ADDON_VERSION_HOLD")
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=ActiveState"], capture_output=True, text=True, timeout=20,
        check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    if fields.get("ActiveState") != "active":
        raise RuntimeError("BROWSER_SERVICE_HOLD")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request}
    result = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", CHILD], env=env, capture_output=True, timeout=300)
    (Path(os.environ["AE_EVIDENCE"]) / "diagnose-child-stderr").write_bytes(
        result.stderr)
    if result.returncode:
        print("REUSABLE_DIAG CHILD_FAILED", flush=True)
        raise SystemExit(1)
    line = next((x for x in result.stdout.decode().splitlines()
                 if x.startswith("REUSABLE_DIAG ")), None)
    if line is None:
        raise RuntimeError("LIVE_RECEIPT_MISSING")
    print(line, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("REUSABLE_DIAG HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
