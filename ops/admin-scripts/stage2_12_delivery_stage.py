"""Stage the reviewed event-delivery addon, without activating it.

The live addon, sole writer, three tunnels, configuration and credentials
remain untouched. Separate owner-approved activation must pin the staged SHA.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import socket
import time
import urllib.error

CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD="9a6eacda0bcb65edd55c1be2986fac05ca2162ad"
VERSION="0.3.70a0"
ROOT=Path("/opt/ai-agent-engine")
APP=ROOT/"web18-mcp"
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
RECEIPT=APP/"staged-delivery-release.json"


def helper(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+".py"))
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def checked_main(base, phase):
    # A temporary network failure must never count as a successful main check.
    # Retry only transient connection failures, not HTTP rejection or SHA drift.
    for attempt in range(1, 4):
        try:
            base.compare_main()
            print("DELIVERY_STAGE_CHECK "+phase+" MAIN_PASS", flush=True)
            return
        except urllib.error.HTTPError as exc:
            print("DELIVERY_STAGE_CHECK "+phase+" HTTP_"+str(exc.code), flush=True)
            raise
        except urllib.error.URLError as exc:
            reason = exc.reason
            transient = (isinstance(reason, (TimeoutError, ConnectionResetError,
                ConnectionRefusedError, ConnectionAbortedError)) or
                (isinstance(reason, socket.gaierror) and reason.errno == socket.EAI_AGAIN))
            print("DELIVERY_STAGE_CHECK "+phase+" NETWORK_"+type(reason).__name__
                  +" ATTEMPT_"+str(attempt), flush=True)
            if not transient or attempt == 3:
                raise
            time.sleep(attempt * 2)


def main():
    source=os.environ.get("AE_SOURCE_SHA","")
    need(os.geteuid()==0 and os.environ.get("AE_EXPECTED_CURRENT")==CORE
         and re.fullmatch("[0-9a-f]{40}",source)
         and re.fullmatch("[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID","")),
         "STAGE_REQUEST_HOLD")
    base=helper("web18_authorized_project_bind")
    auth=helper("stage2_12_activate_mailbox_auth")
    worker=helper("stage2_12_enable_task_connector")
    old_probe=helper("stage2_12_chat_rotation_activate").new_probe(
        helper("stage2_12_registered_chat_activate").new_probe(
            helper("stage2_12_isolated_task_activate").new_probe(worker.PROBE)))
    old_probe=helper("stage2_12_owner_dispatch_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_correlated_return_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_agent_proposal_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_exchange_state_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_exchange_recovery_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_task_chain_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_native_ui_probe_activate").probe_with_ui(old_probe)
    old_probe=helper("stage2_12_panel_lifecycle_activate").probe_with_lifecycle(old_probe)
    old_probe=helper("stage2_12_panel_readback_activate").probe_with_readback(old_probe)
    rollout=helper("web18_mail_runtime_rollout")
    tunnel=helper("stage2_12_connect_agent_tunnels")
    import pwd
    owner=pwd.getpwnam("ae-runtime")
    read=lambda p:tunnel.private_file(p,owner,read=True)
    services=(*worker.KEEP,worker.UNIT,*worker.TUNNELS)
    before={u:base.system_active(u) for u in services}
    need(all(before[u] for u in (*worker.KEEP[:3],worker.UNIT,*worker.TUNNELS)),
         "BASELINE_SERVICE_HOLD")
    raw=auth.unit_bytes(auth.UNIT_PATH)
    need([s for s in raw.decode().splitlines() if s.startswith("ExecStart=")]
         ==[auth.AUTH_EXEC+worker.FLAG],"WORKER_UNIT_HOLD")
    fields=base.external(["/usr/bin/systemctl","show",worker.UNIT,"--no-pager",
        "--property=FragmentPath","--property=DropInPaths"]).decode().splitlines()
    need(set(fields)=={"FragmentPath="+str(auth.UNIT_PATH),"DropInPaths="},
         "EFFECTIVE_UNIT_HOLD")
    configs={p:read(p) for p in (STATE/"config.json",STATE/"tunnel/config.yaml",
                  STATE/"tunnel-gpt1/config.yaml",worker.CONFIG)}
    need(worker.URL_NEW in configs[worker.CONFIG] and
         worker.HEADER_NEW in configs[worker.CONFIG],"WORKER_CONFIG_HOLD")
    routes=rollout.fingerprint()
    interpreter=APP/"releases"/OLD/"venv/bin/python"
    env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE)}
    def verify_live():
        need(os.readlink(ROOT/"current")=="releases/"+CORE
             and os.readlink(APP/"current")=="releases/"+OLD,"BASELINE_RELEASE_HOLD")
        need(auth.unit_bytes(auth.UNIT_PATH)==raw and
             all(read(p)==v for p,v in configs.items()) and
             rollout.fingerprint()==routes and
             all(base.system_active(u)==before[u] for u in services),
             "LIVE_STATE_CHANGED")
        base.http_health()
        out=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",
            str(interpreter),"-I","-c",old_probe],timeout=100,env=env)
        need(out.strip()==b"WORKER_LOCAL_ISOLATION_PASS","WORKER_LOCAL_HOLD")
        for port in (9382,9383,9384):
            tunnel.ready(port,attempts=5)
    checked_main(base, "PRECHECK")
    verify_live()
    print("DELIVERY_STAGE_CHECK LIVE_BASELINE_PASS", flush=True)
    need(not RECEIPT.exists() and not RECEIPT.is_symlink(),"STAGE_RECEIPT_EXISTS")
    checked_main(base, "BEFORE_INSTALL")
    staged=base.stage_new_release(source)
    print("DELIVERY_STAGE_CHECK WHEEL_INSTALLED", flush=True)
    out=base.external([str(staged),"-I","-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.task_capabilities import TaskCapabilityStore; "
        "from ai_agent_engine.task_connector_http import attach_task_connector; "
        "from ai_agent_engine.browser_runtime import OwnerBrowserRuntime; "
        "from ai_agent_engine.task_capability_dispatch import CapabilityDispatcher; "
        "from ai_agent_engine.task_capability_browser_port import LeasedCapabilityPort; "
        "from ai_agent_engine.task_correlated_return import reserve_correlated_return; "
        "from ai_agent_engine.task_agent_proposal import reserve_agent_proposal; "
        "from ai_agent_engine.task_exchange_state import inspect_owner_exchange, advance_owner_exchange; "
        "from ai_agent_engine.task_exchange_recovery import ExchangeRecovery; "
        "from ai_agent_engine.task_exchange_host import ExchangeHostRuntime; "
        "from ai_agent_engine.task_chain import TaskChain; "
        "from ai_agent_engine.configured_agent_registry import ConfiguredAgentRegistry; "
        "from ai_agent_engine.task_chain_delivery import AsyncChainDeliveryCoordinator, bind_scoped_browser_chain; "
        "from ai_agent_engine.host_delivery_binding import HostDeliveryBinding; "
        "assert callable(bind_scoped_browser_chain) and callable(HostDeliveryBinding.take); "
        "from ai_agent_engine.native_ui_activation_probe import register_activation_probe; "
        "from ai_agent_engine.native_ui_lifecycle_probe import register_lifecycle_probe, sample_clock; "
        "assert callable(register_lifecycle_probe) and sample_clock()[\'marker\']==\'AIE_PANEL_SAMPLE\'; "
        "from ai_agent_engine.panel_lifecycle_journal import PanelLifecycleJournal; "
        "assert PanelLifecycleJournal().status()[\'runs\']==[]; "
        "assert callable(register_activation_probe); "
        "assert callable(ConfiguredAgentRegistry.principals); "
        "assert callable(AsyncChainDeliveryCoordinator.run_ready_async); "
        "assert callable(TaskChain.admit) and callable(TaskChain.reconcile_internal) and callable(TaskChain.status); "
        "assert callable(ExchangeRecovery.reconcile_internal); "
        "assert callable(ExchangeHostRuntime.run); "
        "assert callable(inspect_owner_exchange) and callable(advance_owner_exchange); "
        "assert callable(reserve_agent_proposal); "
        "assert callable(reserve_correlated_return); "
        "assert callable(OwnerBrowserRuntime.dispatch_capability_task); "
        "print(version('ai-agent-engine'))"],timeout=40)
    need(out.strip().decode()==VERSION,"STAGED_VERSION_HOLD")
    checked_main(base, "AFTER_INSTALL")
    verify_live()
    print("DELIVERY_STAGE_CHECK LIVE_UNCHANGED", flush=True)
    # Root-only receipt binds the later activation to this reviewed wheel SHA.
    fd=os.open(RECEIPT,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump({"source":source,"version":VERSION,"old":OLD,"core":CORE},f,sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    print("DELIVERY_STAGE "+json.dumps({
        "status":"STAGED_PASS","version":VERSION,"source":source,
        "active_addon":OLD,"rollback":OLD,"activated":False,
        "worker_connector_enabled":True,"config_changed":False},sort_keys=True),
        flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        code=str(exc)
        print("DELIVERY_STAGE HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,120}",code)
              else type(exc).__name__),flush=True)
        raise SystemExit(1) from None
