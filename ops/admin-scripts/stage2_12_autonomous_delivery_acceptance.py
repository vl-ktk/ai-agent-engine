"""Acceptance: one initial task, automatic GPT1/GPT2 delivery, no manual handover.

This runs on the VPS through the existing owner administrative channel. It
starts one owner browser task, opens the two registered project chats, admits
exactly one chain (one initial task) and writes the owner mandate that lets
the runtime's own delivery loop advance that chain without any further owner
call. It then waits until the runtime itself has dispatched the first
assignment and proves that the dispatch came from the chain coordinator.

It never reads a chat transcript, a credential or a grant token into the
public Actions log. Only bounded counters, identifiers and digests leave the
host; the full evidence stays in the private root evidence directory.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import time

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.71a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
APPROVAL = STATE / "chain-delivery-approval.json"
UNIT = "ae-web18-browser.service"
CHROMIUM = "ae-web18-chromium.service"
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"
CHATGPT_PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PLANNER = "gpt1"
EXECUTOR = "gpt2"

OBJECTIVE = (
    "Посчитать для набора чисел 3, 7, 12, 15, 23 три связанные величины: "
    "сумму, среднее арифметическое и сумму квадратов отклонений от среднего. "
    "Задача не считается выполненной, пока все три величины не получены "
    "и не проверены. Ответы должны содержать точные числа. "
    "Планирующий GPT1 формулирует задание, исполнитель GPT2 выполняет его, "
    "GPT1 проверяет результат и запрашивает следующий шаг до всех трёх величин."
)

CHILD = r'''
import asyncio, json, os, sqlite3, time
from contextlib import closing
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.host_delivery_binding import build_mandate
from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization

STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
DB=STATE/"tasks.sqlite"
APPROVAL=STATE/"chain-delivery-approval.json"
ORIGIN="http://127.0.0.1:9381"
OWNER="vl-ktk"
PROJECT="ai-agent-engine"
CHATGPT_PROJECT="g-p-6afb16c6a7e4819188b93bda33bccf59"
PLANNER="gpt1"
EXECUTOR="gpt2"


def rows(query, params=()):
    with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
            raise RuntimeError("OWNER_DB_INTEGRITY_HOLD")
        return db.execute(query, params).fetchall()


async def main():
    request=os.environ["AE_REQUEST_ID"]
    objective=os.environ["AE_CHAIN_OBJECTIVE"]
    owner_token=private_file(STATE/"owner-token").decode("ascii").strip()
    headers={"Authorization":"Bearer "+owner_token}
    async with httpx.AsyncClient(headers=headers, timeout=180) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp", http_client=http)) as client:
            async def call(name,/,**arguments):
                result=await client.call_tool(name, arguments)
                if result.is_error:
                    raise RuntimeError("OWNER_TOOL_FAILED_"+name)
                text=next((x.text for x in result.content if x.type=="text"), None)
                return json.loads(text) if text else None
            status=await call("browser_task_status")
            if status["status"]=="IDLE":
                await call("browser_task_start",
                    request_id="autonomous_"+request,
                    title="Autonomous GPT1/GPT2 chain delivery acceptance",
                    prompt=("Keep both registered project chats available and submit "
                            "every assigned task result through task_submit with the "
                            "exact task_id and capability from task_read."))
                status=await call("browser_task_status")
            if status["status"]!="RUNNING":
                raise RuntimeError("BROWSER_TASK_STATE_HOLD")
            task_id=status["task_id"]
            task_expiry=float(status["expires_at"])
            if not task_id or task_expiry-time.time()<2400:
                raise RuntimeError("BROWSER_TASK_TTL_HOLD")
            for index,agent in enumerate((PLANNER,EXECUTOR), start=1):
                await call("browser_open_registered_chat", agent_id=agent,
                           operation_id="autonomous_open_%s_%d"%(request[:8], index))
            chain=await call("task_chain_admit",
                request_id="autonomous_chain_"+request,
                planner_id=PLANNER, executor_id=EXECUTOR,
                objective=objective, max_cycles=3, ttl_seconds=3600)
            chain_id=chain["chain_id"]
            if chain.get("phase") not in ("DISPATCH_PLANNING","READY_PLANNING"):
                raise RuntimeError("CHAIN_ADMISSION_PHASE_HOLD")
            task_id_first=chain["next_task_id"]
            record=rows("SELECT spec_json,spec_sha256 FROM ae_task_chains "
                        "WHERE owner_id=? AND project_id=? AND chain_id=?",
                        (OWNER,PROJECT,chain_id))
            if not record:
                raise RuntimeError("CHAIN_RECORD_MISSING")
            spec_json,spec_sha256=record[0]
            spec=json.loads(spec_json)
            if spec["planner_id"]!=PLANNER or spec["executor_id"]!=EXECUTOR:
                raise RuntimeError("CHAIN_SCOPE_HOLD")
            revisions={}
            for agent,project,revision in rows(
                    "SELECT agent_id,chatgpt_project_id,revision FROM ae_chatgpt_routes "
                    "WHERE owner_id=? AND project_id=? AND agent_id IN (?,?)",
                    (OWNER,PROJECT,PLANNER,EXECUTOR)):
                if project!=CHATGPT_PROJECT:
                    raise RuntimeError("ROUTE_PROJECT_HOLD")
                if agent not in revisions or revision>revisions[agent]:
                    revisions[agent]=revision
            if set(revisions)!={PLANNER,EXECUTOR}:
                raise RuntimeError("ROUTE_MISSING")
            expiry=min(float(spec["expires_at"]), task_expiry)
            if expiry-time.time()<900:
                raise RuntimeError("MANDATE_TTL_HOLD")
            authorization=ChainDeliveryAuthorization(
                OWNER,PROJECT,chain_id,spec_sha256,PLANNER,EXECUTOR,
                revisions[PLANNER],revisions[EXECUTOR],expiry)
            raw=build_mandate(authorization=authorization, browser_task_id=task_id,
                              chatgpt_project_id=CHATGPT_PROJECT)
            temporary=STATE/(".chain-delivery-approval-"+request)
            fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary,APPROVAL)
            # The runtime's own delivery loop must now dispatch this assignment.
            deadline=time.time()+240
            dispatch=None
            while time.time()<deadline:
                found=rows("SELECT task_id,recipient_id,route_revision,status "
                           "FROM ae_capability_dispatch WHERE owner_id=? AND project_id=? "
                           "AND task_id=?", (OWNER,PROJECT,task_id_first))
                if found:
                    dispatch=found[0]
                    break
                live=await call("browser_task_status")
                if live["status"]!="RUNNING":
                    raise RuntimeError("BROWSER_TASK_STATE_HOLD")
                await asyncio.sleep(1.0)
            if dispatch is None:
                raise RuntimeError("AUTOMATIC_DISPATCH_TIMEOUT")
            # The coordinator's operation id is derived from the chain and task.
            # An owner-driven dispatch would carry an owner chosen identifier.
            # The command journal is keyed by the browser task, not the chain task.
            from hashlib import sha256
            expected="chain_"+sha256((chain_id+":"+task_id_first).encode()).hexdigest()
            # The command journal is written as unknown before the browser
            # effect and updated to its terminal outcome afterwards. Wait for
            # that terminal outcome instead of reading the pending marker.
            entry=None
            deadline=time.time()+120
            while time.time()<deadline:
                commands=rows("SELECT operation_id,command,outcome FROM web18_commands "
                              "WHERE task_id=? AND command='_dispatch_capability_task'",
                              (task_id,))
                entry=next((row for row in commands if row[0]==expected), None)
                if entry is not None and entry[2]!="unknown":
                    break
                await asyncio.sleep(2.0)
            if entry is None or entry[2]!="returned":
                raise RuntimeError("AUTOMATIC_DISPATCH_"+(entry[2] if entry else "MISSING"))
            print("AUTONOMOUS_DELIVERY_RECEIPT "+json.dumps({
                "status":"AUTOMATIC_DISPATCH_PASS",
                "chain_id":chain_id,
                "browser_task_id":task_id,
                "first_task_id":task_id_first,
                "first_recipient":dispatch[1],
                "route_revision":dispatch[2],
                "dispatch_status":dispatch[3],
                "automatic_operation_id":expected,
                "planner":PLANNER,"executor":EXECUTOR,"max_cycles":3,
                "mandate_path":str(APPROVAL),
                "mandate_expires_at":expiry,
                "chain_expires_at":float(spec["expires_at"]),
                "browser_task_expires_at":task_expiry,
                "route_revisions":revisions,
            }, sort_keys=True))
asyncio.run(main())
'''


def helper(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def ensure_browser_transport():
    """The private browser must answer on its loopback CDP port.

    The browser is the delivery transport, not a new capability: the same
    reviewed profile, port and owner identity are reused. The canonical
    project check is used, so the acceptance never invents its own notion
    of a healthy browser and never starts a second browser session.
    """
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
    if not addon.startswith("releases/"):
        raise RuntimeError("ADDON_POINTER_HOLD")
    interpreter = APP / "current" / "venv/bin/python"
    version = subprocess.run([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; print(version('ai-agent-engine'))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    if version != VERSION:
        raise RuntimeError("ADDON_VERSION_HOLD")
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=FragmentPath", "--property=ActiveState", "--property=User"],
        capture_output=True, text=True, timeout=20, check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    if fields.get("ActiveState") != "active":
        raise RuntimeError("BROWSER_SERVICE_HOLD")
    if fields.get("User") != "ae-runtime":
        raise RuntimeError("BROWSER_SERVICE_USER_HOLD")
    ensure_browser_transport()
    if APPROVAL.exists() or APPROVAL.is_symlink():
        raise RuntimeError("MANDATE_ALREADY_PRESENT")
    # The whole automatic run has to fit into one owner browser task grant.
    config = json.loads((STATE / "config.json").read_text(encoding="utf-8"))
    grant_seconds = config.get("grant_seconds")
    if type(grant_seconds) is not int or grant_seconds < 2700:
        raise RuntimeError("BROWSER_GRANT_TTL_HOLD")
    import pwd
    owner = pwd.getpwnam("ae-runtime")
    folder = STATE / ("acceptance-" + request)
    folder.mkdir(mode=0o700)
    os.chown(folder, owner.pw_uid, owner.pw_gid)
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request,
           "AE_CHAIN_OBJECTIVE": OBJECTIVE}
    result = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", CHILD], env=env, capture_output=True, timeout=900)
    (Path(os.environ["AE_EVIDENCE"]) / "autonomous-child-stderr").write_bytes(result.stderr)
    if result.returncode:
        codes = re.findall(rb"RuntimeError: ([A-Za-z_]{5,120})", result.stderr)
        print("AUTONOMOUS_DELIVERY_HOLD " +
              (codes[-1].decode() if codes else "CHILD_FAILED"), flush=True)
        raise SystemExit(1)
    line = next((x for x in result.stdout.decode().splitlines()
                 if x.startswith("AUTONOMOUS_DELIVERY_RECEIPT ")), None)
    if line is None:
        raise RuntimeError("LIVE_RECEIPT_MISSING")
    receipt = json.loads(line[len("AUTONOMOUS_DELIVERY_RECEIPT "):])
    (folder / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    print(line, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("AUTONOMOUS_DELIVERY HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
