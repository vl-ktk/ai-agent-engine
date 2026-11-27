"""Revoke the temporary owner mandate of the finished autonomous test chain.

Phase 1 (read-only): the mandate exists and parses, its chain is COMPLETE, no
other chain is active, no delivery of this chain is in flight and no browser
command of the named browser task is pending.
Phase 2 (revoke): the byte identical mandate file is unlinked and the browser
task that the mandate named is ended, so the runtime returns to its documented
IDLE state without a service restart.
Phase 3 (read-only): the core release, both MCP surfaces, the browser
transport, the logical agents, the routes and the delivery machinery are
proved again after the revocation.

The script never creates or renews an approval, never grants a permission,
never deletes task, route, credential or chat data and never stops a service.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import time

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.71a0"
ADDON = "3ded2e11cb386f363954e88e736761526db977c0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
APPROVAL = STATE / "chain-delivery-approval.json"
UNIT = "ae-web18-browser.service"
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"

CHILD = r'''
import asyncio, json, os, sqlite3, time
from contextlib import closing
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.host_delivery_binding import parse_mandate

STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
DB=STATE/"tasks.sqlite"
APPROVAL=STATE/"chain-delivery-approval.json"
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


def scalar(query, params=()):
    found=rows(query, params)
    return found[0][0] if found else None


async def main():
    owner_token=private_file(STATE/"owner-token").decode("ascii").strip()
    headers={"Authorization":"Bearer "+owner_token}
    report={}
    async with httpx.AsyncClient(headers=headers, timeout=120) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp", http_client=http)) as client:
            async def call(name,/,**arguments):
                result=await client.call_tool(name, arguments)
                if result.is_error:
                    raise RuntimeError("OWNER_TOOL_FAILED_"+name)
                text=next((x.text for x in result.content if x.type=="text"), None)
                return json.loads(text) if text else None
            names={t.name for t in (await client.list_tools()).tools}
            report["owner_tools"]=len(names)
            report["delivery_tools_present"]=all(name in names for name in (
                "task_chain_admit","task_chain_status",
                "browser_dispatch_capability_task"))

            # ---- Phase 1: verify before revoking ----
            if not APPROVAL.exists() or APPROVAL.is_symlink():
                raise RuntimeError("MANDATE_ABSENT")
            raw=private_file(APPROVAL)
            digest, doc, authorization=parse_mandate(raw)
            chain_id=authorization.chain_id
            browser_task_id=doc["browser_task_id"]
            report["chain_id"]=chain_id
            report["mandate_digest"]=digest.hex()
            report["mandate_expires_at"]=authorization.expires_at
            report["mandate_expired"]=authorization.expires_at<=time.time()
            state=await call("task_chain_status", chain_id=chain_id)
            report["chain_phase"]=state.get("phase")
            report["chain_completed_cycles"]=state.get("completed_cycles")
            if state.get("phase")!="COMPLETE":
                raise RuntimeError("MANDATE_CHAIN_NOT_COMPLETE")
            active=[]
            for (candidate,) in rows("SELECT chain_id FROM ae_task_chains WHERE "
                                      "owner_id=? AND project_id=? ORDER BY rowid DESC",
                                      (OWNER,PROJECT)):
                if candidate==chain_id:
                    continue
                try:
                    other=await call("task_chain_status", chain_id=candidate)
                except Exception:
                    continue
                if str(other.get("phase","")).startswith(("DISPATCH_","WAIT_","READY_")):
                    active.append(candidate)
            report["other_active_chains"]=len(active)
            if active:
                raise RuntimeError("OTHER_ACTIVE_CHAIN_HOLD")
            tasks=[row[0] for row in rows(
                "SELECT task_id FROM ae_task_assignments WHERE owner_id=? AND project_id=? "
                "AND request_id LIKE ?", (OWNER,PROJECT,chain_id+"-%"))]
            report["chain_assignments"]=len(tasks)
            if not tasks:
                raise RuntimeError("CHAIN_ASSIGNMENTS_MISSING")
            marks=",".join("?" for _ in tasks)
            pending=scalar("SELECT count(*) FROM ae_capability_dispatch WHERE owner_id=? "
                           "AND project_id=? AND status<>'SUBMITTED' AND task_id IN ("+marks+")",
                           (OWNER,PROJECT,*tasks))
            report["chain_pending_dispatches"]=pending
            grants=scalar("SELECT count(*) FROM ae_task_capabilities WHERE owner_id=? AND "
                          "project_id=? AND completed_at IS NULL AND revoked=0 AND expires_at>? "
                          "AND task_id IN ("+marks+")", (OWNER,PROJECT,time.time(),*tasks))
            report["chain_live_grants"]=grants
            unknown=scalar("SELECT count(*) FROM web18_commands WHERE task_id=? "
                           "AND outcome='unknown'", (browser_task_id,))
            report["chain_unknown_commands"]=unknown
            report["other_pending_dispatches"]=scalar(
                "SELECT count(*) FROM ae_capability_dispatch WHERE owner_id=? AND project_id=? "
                "AND status<>'SUBMITTED' AND task_id NOT IN ("+marks+")",
                (OWNER,PROJECT,*tasks))
            report["other_live_grants"]=scalar(
                "SELECT count(*) FROM ae_task_capabilities WHERE owner_id=? AND project_id=? "
                "AND completed_at IS NULL AND revoked=0 AND expires_at>? "
                "AND task_id NOT IN ("+marks+")", (OWNER,PROJECT,time.time(),*tasks))
            if pending or grants or unknown:
                raise RuntimeError("MANDATE_STILL_IN_USE")
            before=await call("browser_task_status")
            report["browser_task_before"]=before.get("status")
            report["browser_task_before_id"]=before.get("task_id")
            if before.get("task_id") not in (None, browser_task_id):
                raise RuntimeError("OTHER_BROWSER_TASK_HOLD")

            # ---- Phase 2: revoke ----
            if private_file(APPROVAL)!=raw:
                raise RuntimeError("MANDATE_CHANGED")
            os.unlink(APPROVAL)
            report["mandate_removed"]=not APPROVAL.exists()
            # The mandate named one browser task. Ending exactly that task
            # returns the runtime to its documented IDLE state. A foreign
            # task is never touched.
            if before.get("task_id")==browser_task_id:
                ended=await call("browser_task_end")
                report["browser_task_end"]=ended.get("status")
                report["browser_task_end_id"]=ended.get("task_id")
            else:
                report["browser_task_end"]="NOT_APPLICABLE"

            # ---- Phase 3: read-only proof inside the runtime ----
            report["mandate_absent_after"]=not APPROVAL.exists()
            after=await call("browser_task_status")
            report["browser_task_after"]=after.get("status")
            report["browser_task_after_id"]=after.get("task_id")
            if after.get("status")!="IDLE" or after.get("task_id") is not None:
                raise RuntimeError("BROWSER_TASK_NOT_IDLE")
            report["registered_agents"]=[row[0] for row in rows(
                "SELECT agent_id FROM ae_logical_agent_registry WHERE owner_id=? AND "
                "project_id=? ORDER BY agent_id", (OWNER,PROJECT))]
            report["route_rows"]=len(rows(
                "SELECT agent_id,revision FROM ae_chatgpt_routes WHERE owner_id=? AND "
                "project_id=? ORDER BY agent_id,revision", (OWNER,PROJECT)))
    print("AUTONOMOUS_DELIVERY_REVOKE_RECEIPT "+json.dumps(report, sort_keys=True))
asyncio.run(main())
'''


def helper(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def browser_transport():
    """The private browser must still answer on its loopback CDP port."""
    diagnosis = helper("web18_chromium_recovery_readonly")
    deadline = time.time() + 90
    while time.time() < deadline:
        status = diagnosis.cdp_status()
        if status.get("tcp_9222_reachable") and status.get("cdp_http_200"):
            return status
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
    if os.readlink(APP / "current") != "releases/" + ADDON:
        raise RuntimeError("ADDON_POINTER_HOLD")
    interpreter = APP / "current" / "venv/bin/python"
    version = subprocess.run([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; print(version('ai-agent-engine'))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    need(version == VERSION, "ADDON_VERSION_HOLD")
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=ActiveState", "--property=User"],
        capture_output=True, text=True, timeout=20, check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    need(fields.get("ActiveState") == "active", "BROWSER_SERVICE_HOLD")
    need(fields.get("User") == "ae-runtime", "BROWSER_SERVICE_USER_HOLD")
    # The reviewed service must still carry the mandate path, so a new
    # authorized chain can be provisioned after this revocation.
    unit_bytes = (Path("/etc/systemd/system") / UNIT).read_bytes().decode("utf-8")
    need("--chain-delivery-approval-file" in unit_bytes, "MANDATE_PATH_NOT_ENABLED")
    need(APPROVAL.exists(), "MANDATE_ABSENT")
    base = helper("web18_authorized_project_bind")
    tunnel = helper("stage2_12_connect_agent_tunnels")
    base.compare_main()
    transport = browser_transport()
    import pwd
    owner = pwd.getpwnam("ae-runtime")
    folder = STATE / ("revoke-" + request)
    folder.mkdir(mode=0o700)
    os.chown(folder, owner.pw_uid, owner.pw_gid)
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request}
    result = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", CHILD], env=env, capture_output=True, timeout=900)
    (Path(os.environ["AE_EVIDENCE"]) / "revoke-child-stderr").write_bytes(result.stderr)
    if result.returncode:
        codes = re.findall(rb"RuntimeError: ([A-Za-z_]{5,120})", result.stderr)
        print("AUTONOMOUS_DELIVERY_REVOKE HOLD_" +
              (codes[-1].decode() if codes else "CHILD_FAILED"), flush=True)
        raise SystemExit(1)
    line = next((x for x in result.stdout.decode().splitlines()
                 if x.startswith("AUTONOMOUS_DELIVERY_REVOKE_RECEIPT ")), None)
    need(line is not None, "LIVE_RECEIPT_MISSING")
    receipt = json.loads(line[len("AUTONOMOUS_DELIVERY_REVOKE_RECEIPT "):])
    (folder / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))

    # ---- Phase 3: the runtime after the revocation ----
    base.compare_main()
    need(os.readlink(ROOT / "current") == "releases/" + CORE, "CORE_CHANGED_HOLD")
    need(os.readlink(APP / "current") == "releases/" + ADDON, "ADDON_POINTER_HOLD")
    need(not APPROVAL.exists(), "MANDATE_STILL_PRESENT")
    after_transport = browser_transport()
    base.http_health()
    probe = helper("stage2_12_chat_rotation_activate").new_probe(
        helper("stage2_12_registered_chat_activate").new_probe(
        helper("stage2_12_isolated_task_activate").new_probe(
        helper("stage2_12_enable_task_connector").PROBE)))
    probe = helper("stage2_12_owner_dispatch_activate").new_probe(probe)
    probe = helper("stage2_12_correlated_return_activate").new_probe(probe)
    probe = helper("stage2_12_agent_proposal_activate").new_probe(probe)
    probe = helper("stage2_12_exchange_state_activate").new_probe(probe)
    probe = helper("stage2_12_exchange_recovery_activate").new_probe(probe)
    probe = helper("stage2_12_task_chain_activate").new_probe(probe)
    probe = helper("stage2_12_native_ui_probe_activate").probe_with_ui(probe)
    probe = helper("stage2_12_panel_lifecycle_activate").probe_with_lifecycle(probe)
    probe = helper("stage2_12_panel_readback_activate").probe_with_readback(probe)
    out = base.external(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", probe], timeout=200, env=env)
    need(out.strip() == b"WORKER_LOCAL_ISOLATION_PASS", "LOCAL_PROBE_HOLD")
    helper("stage2_12_native_ui_probe_activate").verify_registry(STATE / "tasks.sqlite")
    for port in (9382, 9383, 9384):
        tunnel.ready(port, attempts=20)
    services = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer",
                UNIT, "ae-web18-tunnel.service", "ae-web18-tunnel-gpt1.service",
                "ae-web18-tunnel-gpt2.service")
    need(all(base.system_active(unit_name) for unit_name in services),
         "SERVICE_HOLD")
    # The delivery machinery must stay ready for a new authorized chain: the
    # service still carries the mandate path and the installed contract can
    # still build and parse a mandate without touching the live runtime.
    need("--chain-delivery-approval-file" in
         (Path("/etc/systemd/system") / UNIT).read_bytes().decode("utf-8"),
         "MANDATE_PATH_LOST")
    contract = base.external([str(interpreter), "-I", "-c",
        "import time\n"
        "from ai_agent_engine.host_delivery_binding import (build_mandate, parse_mandate,\n"
        "    HostDeliveryBinding)\n"
        "from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization\n"
        "a=ChainDeliveryAuthorization('vl-ktk','ai-agent-engine','chain_'+'0'*32,\n"
        "    'a'*64,'gpt1','gpt2',1,1,time.time()+60)\n"
        "raw=build_mandate(authorization=a,browser_task_id='b',chatgpt_project_id='g')\n"
        "digest,doc,auth=parse_mandate(raw)\n"
        "assert auth.chain_id==a.chain_id and digest.hex()\n"
        "assert callable(HostDeliveryBinding)\n"
        "print('MANDATE_CONTRACT_OK')"], timeout=60)
    need(contract.strip() == b"MANDATE_CONTRACT_OK", "MANDATE_CONTRACT_HOLD")
    receipt.update({
        "status": "REVOKED_PASS",
        "version": VERSION,
        "addon": ADDON,
        "core": CORE,
        "mandate_path": str(APPROVAL),
        "mandate_present": APPROVAL.exists(),
        "browser_transport_before": bool(transport.get("cdp_http_200")),
        "browser_transport_after": bool(after_transport.get("cdp_http_200")),
        "mcp_owner_surface": "PASS",
        "mcp_task_surface": "PASS",
        "worker_isolation": "PASS",
        "tunnels_ready": [9382, 9383, 9384],
        "services_active": list(services),
        "delivery_machinery_ready": True,
        "service_restarted": False,
        "config_changed": False,
        "credentials_changed": False,
        "routes_changed": False,
        "tasks_deleted": 0,
    })
    print("AUTONOMOUS_DELIVERY_REVOKE " + json.dumps(receipt, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("AUTONOMOUS_DELIVERY_REVOKE HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
