"""Live acceptance of reusable owner-admitted chain delivery.

Three different ordinary orders are admitted through the stock owner MCP of
the running Netcup runtime. Every order is delivered by the runtime itself:
the agents exchange the assignments and the results over the existing
ordinary chats, without an approval file, a host file edit or an
administrative job between the orders. A fourth order proves that the system
is ready for the next instruction after the previous one finished.

The script starts nothing but the owner browser task that the transport needs
(the owner grant stays an owner decision) and never creates, extends or
revokes a capability, route, credential or chat.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import time

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.77a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
APPROVAL = STATE / "chain-delivery-approval.json"
UNIT = "ae-web18-browser.service"
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"
PLANNER = "gpt1"
EXECUTOR = "gpt2"
ORDER_DEADLINE = 100
ATTEMPTS = 3
SETTLE_SECONDS = 45
GLOBAL_BUDGET = 780
RETRYABLE = ("UNKNOWN_SEND","NOT_SENT","UNTRACKED_GRANT","UNTRACKED_RECEIPT")

ORDERS = (
    ("сумму чисел 3, 7, 12, 15, 23", 60),
    ("среднее арифметическое чисел 3, 7, 12, 15, 23", 12),
    ("сумму квадратов отклонений от среднего для чисел 3, 7, 12, 15, 23", 236),
    ("произведение чисел 3, 7 и 12", 252),
)


def objective(value):
    return (
        "Посчитать для набора чисел 3, 7, 12, 15, 23 " + value + ". "
        "Задача не считается выполненной, пока точное число не получено и "
        "не проверено. Ответ должен содержать точное число. "
        "Планирующий GPT1 формулирует задание, исполнитель GPT2 выполняет "
        "его, GPT1 проверяет результат и завершает задачу.")


CHILD = r'''
import asyncio, json, os, re, sqlite3, time
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file

STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
DB=STATE/"tasks.sqlite"
APPROVAL=STATE/"chain-delivery-approval.json"
ORIGIN="http://127.0.0.1:9381"
OWNER="vl-ktk"
PROJECT="ai-agent-engine"
PLANNER="gpt1"
EXECUTOR="gpt2"
ORDERS=json.loads(os.environ["AE_REUSABLE_ORDERS"])
DEADLINE_SECONDS=float(os.environ["AE_REUSABLE_DEADLINE"])
RUN=os.environ["AE_REQUEST_ID"][:8]
ATTEMPTS=int(os.environ["AE_REUSABLE_ATTEMPTS"])
SETTLE_SECONDS=float(os.environ["AE_REUSABLE_SETTLE"])
BUDGET=float(os.environ["AE_REUSABLE_BUDGET"])
RETRYABLE=("UNKNOWN_SEND","NOT_SENT","UNTRACKED_GRANT","UNTRACKED_RECEIPT")
STARTED=time.time()
REPORT={"orders":[],"attempts":[]}


def rows(query, params=()):
    with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
            raise RuntimeError("OWNER_DB_INTEGRITY_HOLD")
        return db.execute(query, params).fetchall()


def contains(value, expected):
    if isinstance(value,bool):
        return False
    if isinstance(value,(int,float)):
        return float(value)==float(expected)
    if isinstance(value,dict):
        return any(contains(item,expected) for item in value.values())
    if isinstance(value,list):
        return any(contains(item,expected) for item in value)
    if isinstance(value,str):
        return re.search(r"(?<![\d.])"+re.escape(str(expected))+r"(?![\d.])",
                         value) is not None
    return False


async def main():
    owner_token=private_file(STATE/"owner-token").decode("ascii").strip()
    headers={"Authorization":"Bearer "+owner_token}
    report=REPORT
    report["addon_release"]=os.environ.get("AE_REUSABLE_ADDON")
    report["version"]=os.environ.get("AE_REUSABLE_VERSION")
    async with httpx.AsyncClient(headers=headers, timeout=180) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp", http_client=http)) as client:
            async def call(name,/,**arguments):
                result=await client.call_tool(name, arguments)
                if result.is_error:
                    # Only the sanitized code of the refusal is published.
                    text=next((x.text for x in result.content
                               if x.type=="text"), "") or ""
                    match=re.search(r"\b([A-Z][A-Z0-9_]{3,60})\b", str(text))
                    raise RuntimeError("OWNER_TOOL_FAILED_"+name+"_"+
                                      (match.group(1) if match else "UNKNOWN"))
                text=next((x.text for x in result.content if x.type=="text"), None)
                return json.loads(text) if text else None
            names={t.name for t in (await client.list_tools()).tools}
            report["owner_tools"]=len(names)
            if "task_chain_admit" not in names:
                raise RuntimeError("CHAIN_ADMISSION_TOOL_MISSING")
            if APPROVAL.exists():
                raise RuntimeError("APPROVAL_FILE_PRESENT")
            report["approval_file_absent"]=True
            async def ensure_task():
                state=await call("browser_task_status")
                if state["status"]=="RUNNING":
                    return state
                # A stale owner session is released before a new task; the
                # grant itself is never created or extended by this script.
                await call("browser_task_end")
                await call("browser_task_start",
                    request_id="reusable_%s_owner_delivery"%RUN,
                    title="Reusable owner-admitted GPT1/GPT2 delivery",
                    prompt=("Keep both registered project chats available and submit "
                            "every assigned task result through task_submit with the "
                            "exact task_id and capability from task_read."))
                return await call("browser_task_status")
            status=await ensure_task()
            if status["status"]!="RUNNING":
                raise RuntimeError("BROWSER_TASK_STATE_HOLD")
            browser_task_id=status["task_id"]
            report["browser_task_id"]=browser_task_id
            report["browser_task_expires_at"]=status.get("expires_at")
            chain_ids=[]
            for index,(text,expected) in enumerate(ORDERS, start=1):
                completed=None
                for attempt in range(1, ATTEMPTS+1):
                    if time.time()-STARTED > BUDGET-120:
                        # The owner admin job has a hard external limit; a
                        # partial receipt is published instead of a silent cut.
                        report["budget_exhausted"]=True
                        break
                    request_id="reusable_%s_order_%02d_try_%d"%(RUN,index,attempt)
                    live_task=await ensure_task()
                    attempt_task_id=live_task.get("task_id")
                    # The ordinary chat may still be generating the previous
                    # answer. A refused send is definite and never retried on
                    # the same chain; the owner waits and issues it again.
                    await asyncio.sleep(SETTLE_SECONDS)
                    admitted=await call("task_chain_admit", request_id=request_id,
                        planner_id=PLANNER, executor_id=EXECUTOR, objective=text,
                        max_cycles=3, ttl_seconds=3600)
                    chain_id=admitted["chain_id"]
                    if admitted.get("delivery_admission")!="OFFERED":
                        raise RuntimeError("CHAIN_NOT_OFFERED")
                    chain_ids.append(chain_id)
                    deadline=time.time()+DEADLINE_SECONDS
                    phase=None
                    reason=None
                    while time.time()<deadline:
                        live=await call("task_chain_status", chain_id=chain_id)
                        phase=live.get("phase")
                        reason=live.get("reason")
                        if phase=="COMPLETE":
                            break
                        if phase=="HOLD":
                            # A hold during a live dispatch is transient: the
                            # chain completes on its own once the delivery is
                            # confirmed. Only a terminal hold reason ends the
                            # attempt, and such a chain is never retried.
                            if reason not in (None,)+RETRYABLE:
                                raise RuntimeError("CHAIN_HOLD_"+str(reason))
                        await asyncio.sleep(2.0)
                    if phase=="COMPLETE":
                        completed=(chain_id,request_id,attempt_task_id)
                        break
                    # An uncertain live delivery is never retried on the same
                    # chain; the owner issues the same order again.
                    report["attempts"].append({"order":index,"attempt":attempt,
                        "request_id":request_id,"chain_id":chain_id,
                        "phase":phase,"reason":reason})
                    print("REUSABLE_DELIVERY_ATTEMPT "+json.dumps(
                        report["attempts"][-1], sort_keys=True), flush=True)
                if completed is None:
                    raise RuntimeError("ORDER_NOT_COMPLETED_"+str(index))
                chain_id,request_id,attempt_task_id=completed
                assignments=rows("SELECT task_id,sender_id,recipient_id,request_id "
                                  "FROM ae_task_assignments WHERE owner_id=? AND project_id=? "
                                  "AND request_id LIKE ?", (OWNER,PROJECT,chain_id+"-%"))
                executions=[row[0] for row in assignments if row[3].endswith("execution")]
                if not executions:
                    raise RuntimeError("CHAIN_EXECUTION_MISSING")
                results=[]
                for task_id in executions:
                    found=rows("SELECT result_kind,result_body FROM ae_task_capabilities "
                               "WHERE owner_id=? AND project_id=? AND task_id=?",
                               (OWNER,PROJECT,task_id))
                    results.append(found[0][1] if found else None)
                matched=False
                for body in results:
                    if not body:
                        continue
                    try:
                        parsed=json.loads(body)
                    except ValueError:
                        parsed=body
                    if contains(parsed,expected):
                        matched=True
                        break
                if not matched:
                    raise RuntimeError("CHAIN_RESULT_MISMATCH")
                journal={row[0]:row for row in rows(
                    "SELECT operation_id,command,outcome FROM web18_commands WHERE task_id=? "
                    "AND command='_dispatch_capability_task'", (attempt_task_id,))}
                automatic=0
                for task_id,_,_,_ in assignments:
                    expected_id="chain_"+sha256((chain_id+":"+task_id).encode()).hexdigest()
                    entry=journal.get(expected_id)
                    if entry is not None and entry[2]=="returned":
                        automatic+=1
                if automatic!=len(assignments):
                    raise RuntimeError("CHAIN_DISPATCH_NOT_AUTOMATIC")
                report["orders"].append({
                    "request_id":request_id,"chain_id":chain_id,"phase":phase,
                    "assignments":len(assignments),"executions":len(executions),
                    "browser_task_id":attempt_task_id,
                    "automatic_dispatches":automatic,"expected_value":expected,
                    "result_matched":matched})
                # A repeated order never opens a second chain or a second send.
                before=len(rows("SELECT task_id FROM ae_capability_dispatch "
                                 "WHERE owner_id=? AND project_id=?",
                                 (OWNER,PROJECT)))
                replay=await call("task_chain_admit", request_id=request_id,
                    planner_id=PLANNER, executor_id=EXECUTOR, objective=text,
                    max_cycles=3, ttl_seconds=3600)
                if replay["chain_id"]!=chain_id:
                    raise RuntimeError("REPLAY_CHAIN_CHANGED")
                after=len(rows("SELECT task_id FROM ae_capability_dispatch "
                               "WHERE owner_id=? AND project_id=?",
                               (OWNER,PROJECT)))
                if after!=before:
                    raise RuntimeError("REPLAY_DUPLICATED_SEND")
                report["orders"][-1]["replay_chain_id"]=replay["chain_id"]
                report["orders"][-1]["replay_admission"]=replay.get("delivery_admission")
                report["orders"][-1]["replay_extra_dispatches"]=after-before
                # Every finished order is published immediately, so the
                # evidence survives an external limit of the admin job.
                print("REUSABLE_DELIVERY_ORDER "+json.dumps(
                    report["orders"][-1], sort_keys=True), flush=True)
            if len(set(chain_ids))!=len(chain_ids):
                raise RuntimeError("CHAIN_ID_REUSED")
            report["distinct_chain_ids"]=len(set(chain_ids))
            report["ready_for_next_order"]=True
            final=await call("browser_task_status")
            report["browser_task_after"]=final.get("status")
    print("REUSABLE_DELIVERY_RECEIPT "+json.dumps(report, sort_keys=True),
          flush=True)
try:
    asyncio.run(main())
except Exception as exc:
    # The finished orders are published even when a later order fails,
    # so the evidence of the earlier ones is never lost.
    print("REUSABLE_DELIVERY_PARTIAL "+json.dumps(REPORT, sort_keys=True),
          flush=True)
    print("REUSABLE_DELIVERY_HOLD_"+re.sub(r"[^A-Za-z0-9]","",
          type(exc).__name__).upper()[:60], flush=True)
    raise
'''


def helper(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def ensure_browser_transport():
    """The private browser must answer on its loopback CDP port."""
    diagnosis = helper("web18_chromium_recovery_readonly")
    deadline = time.time() + 90
    while time.time() < deadline:
        status = diagnosis.cdp_status()
        if status.get("tcp_9222_reachable") and status.get("cdp_http_200"):
            return
        time.sleep(3)
    raise RuntimeError("BROWSER_TRANSPORT_HOLD")


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    addon = os.readlink(APP / "current")
    if not re.fullmatch(r"releases/[0-9a-f]{40}", addon):
        raise RuntimeError("ADDON_POINTER_HOLD")
    interpreter = APP / "current" / "venv/bin/python"
    facts = subprocess.run([str(interpreter), "-I", "-c",
        "import importlib.util, json; "
        "from importlib.metadata import version; "
        "print(json.dumps({'version': version('ai-agent-engine'), "
        "'reusable': importlib.util.find_spec("
        "'ai_agent_engine.reusable_chain_delivery') is not None, "
        "'residual': importlib.util.find_spec("
        "'ai_agent_engine.chatgpt_web_residual_draft') is not None}))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    try:
        installed = json.loads(facts)
    except ValueError:
        raise RuntimeError("ADDON_VERSION_HOLD") from None
    if (installed.get("version") != VERSION
            or not installed.get("reusable")
            or not installed.get("residual")):
        raise RuntimeError("ADDON_VERSION_HOLD")
    addon_release = addon.split("/", 1)[1]
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=ActiveState", "--property=User"],
        capture_output=True, text=True, timeout=20, check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    if fields.get("ActiveState") != "active":
        raise RuntimeError("BROWSER_SERVICE_HOLD")
    if fields.get("User") != "ae-runtime":
        raise RuntimeError("BROWSER_SERVICE_USER_HOLD")
    unit_bytes = (Path("/etc/systemd/system") / UNIT).read_bytes().decode("utf-8")
    if "--reusable-chain-delivery" not in unit_bytes:
        raise RuntimeError("REUSABLE_DELIVERY_NOT_ENABLED")
    if "--chain-delivery-approval-file" in unit_bytes:
        raise RuntimeError("APPROVAL_PATH_STILL_ENABLED")
    if APPROVAL.exists():
        raise RuntimeError("APPROVAL_FILE_PRESENT")
    ensure_browser_transport()
    import pwd
    owner = pwd.getpwnam("ae-runtime")
    folder = STATE / ("reusable-" + request)
    folder.mkdir(mode=0o700)
    os.chown(folder, owner.pw_uid, owner.pw_gid)
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request,
           "AE_REUSABLE_ORDERS": json.dumps([[objective(value), expected]
                                             for value, expected in ORDERS]),
           "AE_REUSABLE_DEADLINE": str(ORDER_DEADLINE),
           "AE_REUSABLE_ATTEMPTS": str(ATTEMPTS),
           "AE_REUSABLE_SETTLE": str(SETTLE_SECONDS),
           "AE_REUSABLE_BUDGET": str(GLOBAL_BUDGET),
           "AE_REUSABLE_ADDON": addon_release,
           "AE_REUSABLE_VERSION": VERSION}
    evidence = Path(os.environ["AE_EVIDENCE"])
    stderr_path = evidence / "reusable-child-stderr"
    receipt_line = None
    # The owner admin job has an external limit, so every receipt line of the
    # child is published while it is produced instead of at the very end.
    with open(stderr_path, "wb") as stderr_file:
        process = subprocess.Popen(["/usr/sbin/runuser", "-u", "ae-runtime",
            "--", str(interpreter), "-I", "-c", CHILD], env=env,
            stdout=subprocess.PIPE, stderr=stderr_file, text=True)
        try:
            for raw in process.stdout:
                line = raw.rstrip("\n")
                if line.startswith("REUSABLE_DELIVERY"):
                    print(line, flush=True)
                    if line.startswith("REUSABLE_DELIVERY_RECEIPT "):
                        receipt_line = line
        finally:
            process.wait(timeout=900)
    if process.returncode:
        codes = re.findall(rb"RuntimeError: ([A-Za-z_]{5,120})",
                           stderr_path.read_bytes())
        if codes:
            print("REUSABLE_DELIVERY HOLD_" + codes[-1].decode(), flush=True)
        else:
            # Only the exception type is published; no private text or trace.
            kinds = re.findall(rb"([A-Za-z_.]*(?:Error|Exception)): ",
                               stderr_path.read_bytes())
            print("REUSABLE_DELIVERY HOLD_CHILD_FAILED_" +
                  (kinds[-1].decode().replace(".", "_") if kinds else "UNKNOWN"),
                  flush=True)
        raise SystemExit(1)
    if receipt_line is None:
        raise RuntimeError("LIVE_RECEIPT_MISSING")
    receipt = json.loads(receipt_line[len("REUSABLE_DELIVERY_RECEIPT "):])
    (folder / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    print(receipt_line, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("REUSABLE_DELIVERY HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
